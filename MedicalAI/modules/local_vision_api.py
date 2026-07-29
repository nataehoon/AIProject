from __future__ import annotations

import asyncio
import base64
import gc
import io
import json
import os
from pathlib import Path
from typing import Any

import numpy as np
import open_clip
import torch
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer
from transformers import (
    AutoModelForMaskGeneration,
    AutoModelForZeroShotObjectDetection,
    AutoProcessor,
)


CLASSIFICATION_MODEL_ID = (
    "hf-hub:microsoft/BiomedCLIP-PubMedBERT_256-vit_base_patch16_224"
)
DETECTION_MODEL_ID = "IDEA-Research/grounding-dino-tiny"
SEGMENTATION_MODEL_ID = "wanglab/medsam-vit-base"
EMBEDDING_MODEL_ID = os.getenv(
    "EMBEDDING_MODEL_ID",
    "BM-K/KoSimCSE-roberta-multitask",
)
EMBEDDING_DEVICE = os.getenv(
    "EMBEDDING_DEVICE",
    os.getenv("VISION_DEVICE", "cuda:0"),
)
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))

CANDIDATE_TEXTS = [
    "Normal shoulder MRI",
    "Rotator cuff tear",
    "Shoulder joint effusion",
    "Labral tear",
    "Bone marrow edema",
    "impingement syndrome",
    "Supraspinatus tear",
    "Inpraspinatus tear",
]


class EmbeddingRequest(BaseModel):
    texts: list[str]


class EmbeddingResponse(BaseModel):
    model: str
    dimension: int
    embeddings: list[list[float]]


class VisionModelManager:
    """Owns at most one GPU model and releases it after every request."""

    def __init__(self) -> None:
        device_name = os.getenv("VISION_DEVICE", "cuda:0")
        if device_name.startswith("cuda") and not torch.cuda.is_available():
            raise RuntimeError(
                "CUDA is unavailable. Check the NVIDIA driver and CUDA-enabled PyTorch."
            )

        self.device = torch.device(device_name)
        self.active_model: str | None = None

        self.classification_model: Any | None = None
        self.classification_processor: Any | None = None
        self.classification_text_features: torch.Tensor | None = None

        self.detection_model: Any | None = None
        self.detection_processor: Any | None = None

        self.segmentation_model: Any | None = None
        self.segmentation_processor: Any | None = None

    def _ensure_idle(self) -> None:
        if self.active_model is not None:
            raise RuntimeError(
                f"The {self.active_model} model is still loaded. "
                "Vision models must run one at a time."
            )

    def _clear_memory(self) -> None:
        gc.collect()
        if self.device.type == "cuda":
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()

    def _release_model(self, model: Any | None) -> None:
        if model is not None:
            model.to("cpu")
        del model
        self._clear_memory()

    def load_classification(self) -> None:
        self._ensure_idle()
        model, _, processor = open_clip.create_model_and_transforms(
            CLASSIFICATION_MODEL_ID
        )
        tokenizer = open_clip.get_tokenizer(CLASSIFICATION_MODEL_ID)

        model = model.to(self.device).eval()
        text_tokens = tokenizer(CANDIDATE_TEXTS).to(self.device)
        with torch.inference_mode():
            text_features = model.encode_text(text_tokens)
            text_features = text_features / text_features.norm(
                dim=-1, keepdim=True
            )

        self.classification_model = model
        self.classification_processor = processor
        self.classification_text_features = text_features
        self.active_model = "classification"
        self._log_loaded()

    def unload_classification(self) -> None:
        model = self.classification_model
        self.classification_model = None
        self.classification_processor = None
        self.classification_text_features = None
        self.active_model = None
        self._release_model(model)

    def classify(
        self, images: list[Image.Image]
    ) -> tuple[torch.Tensor, torch.Tensor]:
        if self.active_model != "classification":
            raise RuntimeError("The classification model is not loaded.")

        image_batch = torch.stack(
            [self.classification_processor(image) for image in images]
        ).to(self.device)

        with torch.inference_mode():
            image_features = self.classification_model.encode_image(image_batch)
            image_features = image_features / image_features.norm(
                dim=-1, keepdim=True
            )
            similarity = image_features @ self.classification_text_features.T
            probabilities = torch.softmax(similarity, dim=1)

        predicted_indices = probabilities.argmax(dim=1).cpu()
        probabilities = probabilities.cpu()
        del image_batch, image_features, similarity
        return predicted_indices, probabilities

    def load_detection(self) -> None:
        self._ensure_idle()
        processor = AutoProcessor.from_pretrained(DETECTION_MODEL_ID)
        model = AutoModelForZeroShotObjectDetection.from_pretrained(
            DETECTION_MODEL_ID
        )
        model = model.to(self.device).eval()

        self.detection_processor = processor
        self.detection_model = model
        self.active_model = "detection"
        self._log_loaded()

    def unload_detection(self) -> None:
        model = self.detection_model
        self.detection_model = None
        self.detection_processor = None
        self.active_model = None
        self._release_model(model)

    def detect(
        self,
        images: list[Image.Image],
        items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if self.active_model != "detection":
            raise RuntimeError("The detection model is not loaded.")

        inputs = self.detection_processor(
            images=images,
            text=[[str(item["label"])] for item in items],
            padding=True,
            truncation=True,
            return_tensors="pt",
        ).to(self.device)

        with torch.inference_mode():
            outputs = self.detection_model(**inputs)

        results = self.detection_processor.post_process_grounded_object_detection(
            outputs=outputs,
            input_ids=inputs.input_ids,
            threshold=0.25,
            text_threshold=0.25,
            target_sizes=[(image.height, image.width) for image in images],
        )

        response: list[dict[str, Any]] = []
        for item, result in zip(items, results):
            response_item = dict(item)
            response_item["result"] = []

            expected_label = _normalize_label(str(item["label"]))
            labels = result.get("text_labels")
            if labels is None:
                labels = result.get("labels", [])
            matching_indices = [
                index
                for index, label in enumerate(labels)
                if _normalize_label(str(label)) == expected_label
            ]

            if matching_indices:
                scores = result["scores"][matching_indices].detach().cpu()
                boxes = result["boxes"][matching_indices].detach().cpu()
                response_item["result"].append(
                    {
                        "score": float(scores.max().item()),
                        "bbox_xyxy": boxes.tolist(),
                    }
                )

            response.append(response_item)

        del inputs, outputs, results
        return response

    def load_segmentation(self) -> None:
        self._ensure_idle()
        processor = AutoProcessor.from_pretrained(SEGMENTATION_MODEL_ID)
        model = AutoModelForMaskGeneration.from_pretrained(
            SEGMENTATION_MODEL_ID
        )
        model = model.to(self.device).eval()

        self.segmentation_processor = processor
        self.segmentation_model = model
        self.active_model = "segmentation"
        self._log_loaded()

    def unload_segmentation(self) -> None:
        model = self.segmentation_model
        self.segmentation_model = None
        self.segmentation_processor = None
        self.active_model = None
        self._release_model(model)

    def segment(
        self,
        images: list[Image.Image],
        items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if self.active_model != "segmentation":
            raise RuntimeError("The segmentation model is not loaded.")

        inputs = self.segmentation_processor(
            images=images,
            input_boxes=[item["bbox_xyxy"] for item in items],
            return_tensors="pt",
        ).to(self.device)

        with torch.inference_mode():
            outputs = self.segmentation_model(
                **inputs,
                multimask_output=False,
            )

        masks = self.segmentation_processor.image_processor.post_process_masks(
            outputs.pred_masks.detach().cpu(),
            inputs["original_sizes"].detach().cpu(),
            inputs["reshaped_input_sizes"].detach().cpu(),
        )
        iou_scores = outputs.iou_scores.detach().cpu()

        response: list[dict[str, Any]] = []
        for item, mask_item, iou_item in zip(items, masks, iou_scores):
            mask_tensor = mask_item.squeeze(1)
            if mask_tensor.ndim == 3:
                mask_tensor = mask_tensor.any(dim=0)
            else:
                mask_tensor = mask_tensor.squeeze()

            response_item = dict(item)
            response_item.update(
                {
                    "iou_score": float(iou_item.max().item()),
                    "mask_format": "png_base64",
                    "mask": _mask_to_base64(mask_tensor.numpy()),
                }
            )
            response.append(response_item)

        del inputs, outputs, masks, iou_scores
        return response

    def unload_active_model(self) -> None:
        if self.active_model == "classification":
            self.unload_classification()
        elif self.active_model == "detection":
            self.unload_detection()
        elif self.active_model == "segmentation":
            self.unload_segmentation()
        else:
            self._clear_memory()

    def _log_loaded(self) -> None:
        if self.device.type == "cuda":
            device_label = torch.cuda.get_device_name(self.device)
        else:
            device_label = str(self.device)
        print(f"Loaded {self.active_model} on {self.device}: {device_label}")


class EmbeddingModelManager:
    """Loads the embedding model for one request and then releases it."""

    def __init__(self) -> None:
        if EMBEDDING_DEVICE.startswith("cuda") and not torch.cuda.is_available():
            raise RuntimeError(
                "CUDA is unavailable. Check the NVIDIA driver and CUDA-enabled PyTorch."
            )
        self.device = torch.device(EMBEDDING_DEVICE)

    def _clear_memory(self) -> None:
        gc.collect()
        if self.device.type == "cuda":
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()

    def encode(self, texts: list[str]) -> np.ndarray:
        model: SentenceTransformer | None = None
        try:
            model = SentenceTransformer(
                EMBEDDING_MODEL_ID,
                device=str(self.device),
            )
            embeddings = model.encode(
                texts,
                batch_size=EMBEDDING_BATCH_SIZE,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            return np.asarray(embeddings, dtype=np.float32)
        finally:
            if model is not None:
                model.to("cpu")
            del model
            self._clear_memory()


model_manager = VisionModelManager()
embedding_model_manager = EmbeddingModelManager()
model_lock = asyncio.Lock()

app = FastAPI(
    title="Local MRI Vision API",
    version="1.0.0",
)


def _parse_json_list(raw_value: str, field_name: str) -> list[dict[str, Any]]:
    try:
        parsed = json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"{field_name} must be valid JSON.",
        ) from exc

    if not isinstance(parsed, list) or not all(
        isinstance(item, dict) for item in parsed
    ):
        raise HTTPException(
            status_code=400,
            detail=f"{field_name} must be a JSON array of objects.",
        )
    return parsed


def _parse_filename(filename: str) -> tuple[str, str]:
    try:
        return tuple(Path(filename).stem.rsplit("_", 1))
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid image filename: {filename}",
        ) from exc


async def _read_image(upload: UploadFile) -> Image.Image:
    try:
        image_bytes = await upload.read()
        return Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Unable to read image: {upload.filename or '<unnamed>'}",
        ) from exc


def _normalize_label(label: str) -> str:
    return label.strip().rstrip(".").casefold()


def _normalize_boxes(value: Any) -> list[list[float]]:
    boxes = np.asarray(value, dtype=np.float32)
    if boxes.shape == (4,):
        boxes = boxes.reshape(1, 4)
    if boxes.ndim != 2 or boxes.shape[1] != 4 or boxes.shape[0] == 0:
        raise HTTPException(
            status_code=400,
            detail="bbox_xyxy must contain one or more [x1, y1, x2, y2] boxes.",
        )
    return boxes.tolist()


def _mask_to_base64(mask: np.ndarray) -> str:
    mask = np.asarray(mask)
    if mask.dtype == np.bool_ or mask.max(initial=0) <= 1:
        mask = mask.astype(np.uint8) * 255
    else:
        mask = mask.astype(np.uint8)

    mask_image = Image.fromarray(mask)
    buffer = io.BytesIO()
    mask_image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("utf-8")


@app.get("/health")
def health() -> dict[str, Any]:
    gpu_name = None
    if model_manager.device.type == "cuda":
        gpu_name = torch.cuda.get_device_name(model_manager.device)

    return {
        "status": "ok",
        "active_model": model_manager.active_model,
        "device": str(model_manager.device),
        "gpu": gpu_name,
        "torch": torch.__version__,
        "cuda": torch.version.cuda,
    }


@app.post("/v1/embeddings", response_model=EmbeddingResponse)
async def create_embeddings(payload: EmbeddingRequest) -> EmbeddingResponse:
    if not payload.texts:
        raise HTTPException(
            status_code=400,
            detail="texts must contain at least one string.",
        )
    if any(not text.strip() for text in payload.texts):
        raise HTTPException(
            status_code=400,
            detail="texts must not contain empty strings.",
        )

    async with model_lock:
        embeddings = embedding_model_manager.encode(payload.texts)

    return EmbeddingResponse(
        model=EMBEDDING_MODEL_ID,
        dimension=int(embeddings.shape[1]),
        embeddings=embeddings.tolist(),
    )


@app.post("/v1/classification")
async def get_classification(
    image_info: str = Form(...),
    images: list[UploadFile] = File(...),
) -> list[dict[str, Any]]:
    print("local!!!")
    parsed_image_info = _parse_json_list(image_info, "image_info")
    metadata_by_description: dict[str, dict[str, Any]] = {}
    for item in parsed_image_info:
        description = item.get("description")
        if description is not None:
            metadata_by_description.setdefault(str(description), item)

    image_items: list[dict[str, Any]] = []
    image_batch: list[Image.Image] = []
    for upload in images:
        description, slice_number = _parse_filename(upload.filename or "")
        if description not in metadata_by_description:
            continue
        image_items.append(
            {
                "description": description,
                "slice_number": slice_number,
            }
        )
        image_batch.append(await _read_image(upload))

    if not image_batch:
        raise HTTPException(
            status_code=400,
            detail="No image matched image_info.",
        )

    async with model_lock:
        try:
            model_manager.load_classification()
            predicted_indices, probabilities = model_manager.classify(image_batch)
        finally:
            model_manager.unload_classification()

    for item, label_index, scores in zip(
        image_items, predicted_indices, probabilities
    ):
        label_index_value = int(label_index.item())
        if label_index_value == 0:
            continue

        metadata = metadata_by_description[item["description"]]
        metadata.setdefault("classification", []).append(
            {
                "slice_number": item["slice_number"],
                "label": CANDIDATE_TEXTS[label_index_value],
                "score": f"{float(scores.max().item()) * 100:.2f}%",
                "all_scores": [
                    {
                        "label": label,
                        "score": f"{float(score.item()) * 100:.2f}%",
                    }
                    for label, score in zip(CANDIDATE_TEXTS, scores)
                ],
            }
        )

    return parsed_image_info


@app.post("/v1/detection")
async def get_detection(
    detection_info: str = Form(...),
    images: list[UploadFile] = File(...),
) -> list[dict[str, Any]]:
    parsed_detection_info = _parse_json_list(detection_info, "detection_info")
    metadata_by_key = {
        (str(item.get("description")), str(item.get("slice_number"))): item
        for item in parsed_detection_info
    }

    detection_items: list[dict[str, Any]] = []
    image_batch: list[Image.Image] = []
    for upload in images:
        description, slice_number = _parse_filename(upload.filename or "")
        metadata = metadata_by_key.get((description, slice_number))
        if metadata is None:
            continue
        label = metadata.get("label")
        if not label:
            continue

        detection_items.append(
            {
                "description": description,
                "slice_number": slice_number,
                "label": label,
            }
        )
        image_batch.append(await _read_image(upload))

    if not image_batch:
        raise HTTPException(
            status_code=400,
            detail="No image matched detection_info.",
        )

    async with model_lock:
        try:
            model_manager.load_detection()
            return model_manager.detect(image_batch, detection_items)
        finally:
            model_manager.unload_detection()


@app.post("/v1/segmentation")
async def get_segmentation(
    segmentation_info: str = Form(...),
    images: list[UploadFile] = File(...),
) -> list[dict[str, Any]]:
    parsed_segmentation_info = _parse_json_list(
        segmentation_info,
        "segmentation_info",
    )
    metadata_by_key = {
        (str(item.get("description")), str(item.get("slice_number"))): item
        for item in parsed_segmentation_info
    }

    segmentation_items: list[dict[str, Any]] = []
    image_batch: list[Image.Image] = []
    for upload in images:
        description, slice_number = _parse_filename(upload.filename or "")
        metadata = metadata_by_key.get((description, slice_number))
        if metadata is None:
            continue

        segmentation_items.append(
            {
                "description": description,
                "slice_number": slice_number,
                "label": metadata.get("label"),
                "bbox_xyxy": _normalize_boxes(metadata.get("bbox_xyxy")),
            }
        )
        image_batch.append(await _read_image(upload))

    if not image_batch:
        raise HTTPException(
            status_code=400,
            detail="No image matched segmentation_info.",
        )

    async with model_lock:
        try:
            model_manager.load_segmentation()
            return model_manager.segment(image_batch, segmentation_items)
        finally:
            model_manager.unload_segmentation()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("VISION_HOST", "127.0.0.1"),
        port=int(os.getenv("VISION_PORT", "8000")),
    )