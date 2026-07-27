import zipfile
import io
import pydicom
import numpy as np
import copy
import requests
import json
import base64
from pydicom.dataset import Dataset
from collections import defaultdict
from PIL import Image
from typing import Any

DICOM_FILE_PATH = "../../rawData/MRI.zip"
CLASSIFICATION_API_URL = "https://overrate-comprised-outfield.ngrok-free.dev/v1/classification"
DETECTION_API_URL = "https://overrate-comprised-outfield.ngrok-free.dev/v1/detection"
SEGMENTATION_API_URL = "https://overrate-comprised-outfield.ngrok-free.dev/v1/segmentation"

def classification_api(image_info: list[dict[str, Any]]):
    files = []
    for metadata in image_info:
        
        image_list = metadata.get("image_buffers")
        del metadata["image_buffers"]
        for index, image in enumerate(image_list):
            files.append(("images", (f"{metadata.get("description")}_{index+1}.png", image, "image/png")))
    
    response = requests.post(CLASSIFICATION_API_URL, data={"image_info": json.dumps(image_info)}, files=files)
    response.raise_for_status()
    
    return response.json()

def detection_api(detection_info: list[dict[str, Any]]):
    files = []
    for metadata in detection_info:
        image = metadata.get("image_buffer")
        image.seek(0)
        files.append(("images", (f"{metadata.get("description")}_{metadata.get("slice_number")}.png", image, "image/png)")))
        del metadata["image_buffer"]

    # print(f"detection_info: {detection_info}")
    response = requests.post(DETECTION_API_URL, data={"detection_info": json.dumps(detection_info)}, files=files)
    response.raise_for_status()

    return response.json()

def segmentation_api(segmentation_info: list[dict[str, Any]]):
    files = []
    for metadata in segmentation_info:
        image = metadata.get("image_buffer")
        image.seek(0)
        files.append(("images", (f"{metadata.get("description")}_{metadata.get("slice_number")}.png", image, "image/png")))
        del metadata["image_buffer"]

    response = requests.post(SEGMENTATION_API_URL, data={"segmentation_info": json.dumps(segmentation_info)}, files=files)
    response.raise_for_status()

    return response.json()

def image_buffer_to_base64(image_buffer: io.BytesIO):
    image_buffer.seek(0)
    image_bytes = image_buffer.read()
    image_buffer.seek(0)

    return base64.b64encode(image_bytes).decode("utf-8")

datasets: list[Dataset] = []
with zipfile.ZipFile(DICOM_FILE_PATH, "r") as archive:
    for file_info in archive.infolist():
        if file_info.is_dir():
            continue

        try:
            raw_bytes = archive.read(file_info.filename)
            ds = pydicom.dcmread(io.BytesIO(raw_bytes), force=False)

            if "PixelData" not in ds:
                continue

            datasets.append(ds)

        except (pydicom.errors.InvalidDicomError, EOFError, ValueError):
            continue

if not datasets:
    raise ValueError("ZIP 파일에서 PixelData를 가진 DICOM을 찾지 못했습니다.")

series_map: dict[str, list[Dataset]] = defaultdict(list)
for ds in datasets:
    series_uid = str(getattr(ds, "SeriesInstanceUID", "UNKNOWN_SERIES"))
    series_map[series_uid].append(ds)

image_info: list[dict[str, Any]] = []
for index, (uid, datasets) in enumerate(series_map.items()):
    selected_series = datasets[0]
    if getattr(selected_series, "Modality", "") != "MR":
        continue

    image_buffers = []
    for series in datasets:
        pixel_array = series.pixel_array.astype(np.float32)
        normalized = (pixel_array - pixel_array.min()) / (pixel_array.max() - pixel_array.min() + 1e-8)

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
        "modality": getattr(selected_series, "Modality",""),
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
# print(f"classification_result: {classification_result}")

image_data_info = []
for results in classification_result:
    data = next(target for target in metadata_list if target.get("description") == results.get("description"))
    print(f"data: {data}")
    for result in results.get("classification"):
        raw_body_part = str(data.get("bodypartexamined") or data.get("studydescription"))
        print(raw_body_part)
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

# print(f"classification_result: {classification_result}")
print(f"image_data_info: {image_data_info}")
print("classification_result")

######################## Detection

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

# print(f"image_data_info: {image_data_info}")
print("detection_result")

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
# print(f"segmentation_result: {segmentation_result}")
print("segmentation_result")

for segitem in segmentation_result:
    metadata = next((meta for meta in image_data_info if meta.get("description") == segitem.get("description") and str(meta.get("slice_number")) == str(segitem.get("slice_number"))), None)
    metadata["segmentations"].append({
        "label": segitem.get("label"),
        "bbox_xyxy": segitem.get("bbox_xyxy"),
        "iou_score": segitem.get("iou_score"),
        "mask_format": segitem.get("mask_format"),
        "mask": segitem.get("mask")
    })

# print(f"image_data_info: {image_data_info}")
for image_data in image_data_info:
    image = image_data.get("image").get("data")
    image_data["image"]["data"] = image_buffer_to_base64(image)

# print(f"image_data_info: {image_data_info}")

