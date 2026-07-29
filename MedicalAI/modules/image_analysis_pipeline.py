import io
import numpy as np
import copy
import base64
from pydicom.dataset import Dataset
from PIL import Image
from typing import Any
from modules.ai_processor import classification_api, detection_api, segmentation_api

def _image_buffer_to_base64(image_buffer: io.BytesIO):
    image_buffer.seek(0)
    image_bytes = image_buffer.read()
    image_buffer.seek(0)

    return base64.b64encode(image_bytes).decode("utf-8")

def MRI_classification(series_map: dict[str, list[Dataset]]):
    image_info: list[dict[str, Any]] = []
    for index, (uid, datasets) in enumerate(series_map.items()):
        selected_series = datasets[0]
        if getattr(selected_series, "Modality", "") != "MR":
            continue

        image_buffers = []
        for series in datasets:
            pixel_array = series.pixel_array.astype(np.float32)
            normalized = (pixel_array - pixel_array.min()) / (pixel_array.max() - pixel_array.min() +1e-8)

            image_uint8 = (normalized * 255).astype(np.uint8)

            image = Image.fromarray(image_uint8)
            image = image.convert("RGB")

            image_buffer = io.BytesIO()
            image.save(image_buffer, "PNG")
            image_buffer.seek(0)
            image_buffers.append(image_buffer)

        image_info.append({
            "patientsex": getattr(selected_series, "PatientSex", ""),
            "patientage": getattr(selected_series, "PatientAge", ""),
            "patientsize": getattr(selected_series, "PatientSize", ""),
            "patientweight": getattr(selected_series, "PatientWeight", ""),
            "modality": getattr(selected_series, "Modality", ""),
            "bodypartexamined": str(getattr(selected_series, "BodyPartExamined", "")),
            "studydescription": str(getattr(selected_series, "StudyDescription", "")),
            "image_count": len(image_buffers),
            "description": str(getattr(selected_series, "SeriesDescription", "")),
            "image_buffers": image_buffers,
            "classification": [],
            "image_buffer": []
        })

    metadata_list = copy.deepcopy(image_info)

    classification_result = classification_api(image_info)
    classification_result = [x for x in classification_result if x["classification"]]

    image_data_info = []
    for results in classification_result:
        data = next(target for target in metadata_list if target.get("description") == results.get("description"))

        for result in results.get("classification"):
            raw_body_part = str(data.get("bodypartexamined") or data.get("studydescription"))
            body_part = raw_body_part.upper()
            if "SHOULDER" in body_part:
                body_part = "SHOULDER"
            elif "KNEE" in body_part:
                body_part = "KNEE"
            elif "CHEST" in body_part:
                body_part = "CHEST"
            elif "SPINE" in body_part:
                body_part = "SPINE"
            elif "WRIST" in body_part:
                body_part = "WRIST"
            elif "ELBOW" in body_part:
                body_part = "ELBOW"
            elif "ANKLE" in body_part:
                body_part = "ANKLE"

            image_data_info.append({
                "patientsex": results.get("patientsex"),
                "patientage": results.get("patientage"),
                "modality": results.get("modality"),
                "body_part": body_part,
                "description": results.get("description"),
                "slice_number": int(result.get("slice_number")),
                "classification": {
                    "label": result.get("label"),
                    "score": result.get("score"),
                    "all_scores": result.get("all_scores")
                },
                "detections": [],
                "segmentations": [],
                "image": {
                        "format": "png_base64",
                        "data": data.get("image_buffers")[int(result.get("slice_number"))]
                    }
            })

    return image_data_info

def MRI_detection(image_data_info: list[dict[str, Any]]):
    detect_info: list[dict[str, Any]] = []
    for series in image_data_info:
        detect_info.append({
            "label": series.get("classification").get("label"),
            "slice_number": int(series.get("slice_number")),
            "description": series.get("description"),
            "image_buffer": series.get("image").get("data")
        })

    detection_result = detection_api(detect_info)
    # print(f"detection_result: {detection_result}")

    for detection_item in detection_result:
        metadata = next((meta for meta in image_data_info if meta.get("description") == detection_item.get("description") and str(meta.get("slice_number")) == str(detection_item.get("slice_number"))), None)
        for data in detection_item.get("result"):
            metadata["detections"].append({
                "label": detection_item.get("label"),
                "score": data.get("score"),
                "bbox_xyxy": data.get("bbox_xyxy")
            })

    return image_data_info

def _summarize_segmentation_mask(mask_base64: str):
    mask_bytes = base64.b64decode(mask_base64)

    mask_image = Image.open(io.BytesIO(mask_bytes)).convert("L")

    mask = np.asarray(mask_image) > 127
    height, width = mask.shape

    ys, xs = np.where(mask)

    if len(xs) == 0:
        return {
            "mask_empty": True,
            "mask_area_pixels": 0,
            "mask_area_ratio": 0.0,
            "mask_bbox_xyxy_normalized": None,
            "mask_centroid_xy_normalized": None,
        }

    x1 = int(xs.min())
    y1 = int(ys.min())
    x2 = int(xs.max()) + 1
    y2 = int(ys.max()) + 1

    return {
        "mask_empty": False,
        "mask_area_pixels": int(mask.sum()),
        "mask_area_ratio": float(mask.mean()),
        "mask_bbox_xyxy_normalized": [
            x1 / width,
            y1 / height,
            x2 / width,
            y2 / height,
        ],
        "mask_centroid_xy_normalized": [
            float(xs.mean() / width),
            float(ys.mean() / height),
        ],
    }

def _build_vlm_segmentation_metadata(segmentation_result: list[dict]):
    vlm_metadata = []

    for result in segmentation_result:
        mask_stats = _summarize_segmentation_mask(result["mask"])

        raw_bbox = result.get("bbox_xyxy") or []
        detector_bbox = raw_bbox[0] if raw_bbox else None

        vlm_metadata.append({
            "description": result.get("description"),
            "slice_number": result.get("slice_number"),
            "label": result.get("label"),
            "bbox_xyxy_px": detector_bbox,
            "iou_score": result.get("iou_score"),
            **mask_stats
        })

def MRI_segmentation(image_data_info: list[dict[str, Any]]):
    segmentation_item = []
    for image_info in image_data_info:
        for data in image_info.get("detections"):
            segmentation_item.append({
                "description": image_info.get("description"),
                "slice_number": image_info.get("slice_number"),
                "label": data.get("label"),
                "bbox_xyxy": data.get("bbox_xyxy"),
                "image_buffer": image_info.get("image").get("data")
            })

    # print(f"segmentation: {segmentation_item}")
    segmentation_result = segmentation_api(segmentation_item)

    for segitem in segmentation_result:
        metadata = next((meta for meta in image_data_info if meta.get("description") == segitem.get("description") and str(meta.get("slice_number")) == str(segitem.get("slice_number"))), None)
        metadata["segmentations"].append({
            "label": segitem.get("label"),
            "bbox_xyxy": segitem.get("bbox_xyxy"),
            "iou_score": segitem.get("iou_score"),
            "mask": _summarize_segmentation_mask(segitem.get("mask"))
        })

    for image_data in image_data_info:
        image = image_data.get("image").get("data")
        image_data["image"]["data"] = _image_buffer_to_base64(image)
    
    return image_data_info