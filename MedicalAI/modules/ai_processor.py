import matplotlib.pyplot as plt
import base64
import io
import requests
import json
import config
from models.ai_payload import AI_Payload
from typing import List, Dict, Any
import traceback

def run_router_llm(chatMessage: List[Dict[str, str]], stream: bool = True):
    llm_payload = AI_Payload(
        messages=chatMessage,
        temperature=config.DEFAULT_TEMPERATURE,
        think=config.ROUTER_THINK,
        stream=stream,
        num_predict=config.ROUTER_NUM_PREDICT,
        num_ctx=config.ROUTER_NUM_CTX,
        max_tokens=config.ROUTER_MAX_TOKEN
    ).model_dump()

    response = requests.post(config.ROUTER_LLM_API_URL, json=llm_payload, stream=stream, timeout=300)
    response.raise_for_status()

    result_text = ""
    for chunk in response.iter_content(decode_unicode=True):
        if chunk:
            try:
                result_text += chunk
            except Exception as e:
                print(f"[스트림 파싱 예외 발생]: {e}")

    result_text = result_text.strip()

    if result_text.startswith("```json"):
        result_text = result_text[7:]

    if result_text.startswith("```"):
        result_text = result_text[3:]

    if result_text.endswith("```"):
        result_text = result_text[:-3]

    return result_text

def run_llm_generator(chatMessage: List[Dict[str, str]], stream: bool = True):
    llm_payload = AI_Payload(
        messages=chatMessage,
        temperature=config.DEFAULT_TEMPERATURE,
        think=config.LLM_THINK,
        stream=stream,
        num_predict=config.LLM_NUM_PREDICT,
        num_ctx=config.LLM_NUM_CTX,
        max_tokens=config.LLM_MAX_TOKEN
    ).model_dump()

    response = requests.post(config.LLM_API_URL, json=llm_payload, stream=stream, timeout=300)
    response.raise_for_status()
    
    for index, chunk in enumerate(response.iter_content(decode_unicode=True)):
        if chunk:
            try:
                yield chunk
                    
            except Exception as e:
                print(f"[스트림 파싱 예외 발생]: {e}")

def run_vlm_generator(chatMessage: List[Dict[str, Any]], response_format: Dict[str, Any] | None = None, stream: bool = True):
    vlm_payload = AI_Payload(
            messages=chatMessage,
            temperature=config.DEFAULT_TEMPERATURE,
            think=config.VLM_THINK,
            stream=stream,
            num_predict=config.VLM_NUM_PREDICT,
            num_ctx=config.VLM_NUM_CTX,
            max_tokens=config.VLM_MAX_TOKEN
        ).model_dump()

    if response_format is not None:
        vlm_payload["format"] = response_format

    vlm_response = requests.post(config.VLM_API_URL, json=vlm_payload, stream=stream, timeout=300)
    vlm_response.raise_for_status()

    for chunk in vlm_response.iter_content(decode_unicode=True):
        if chunk:
            try:
                yield chunk
                
            except Exception as e:
                print(f"[스트림 파싱 예외 발생]: {e}")

# def _build_openai_vlm_input(
#     chat_messages: List[Dict[str, Any]],
# ) -> List[Dict[str, Any]]:
#     openai_input: List[Dict[str, Any]] = []
#     for message in chat_messages:
#         content: List[Dict[str, Any]] = []
#         message_text = message.get("content")
#         if message_text:
#             content.append({"type": "input_text", "text": str(message_text)})

#         for image in message.get("images") or []:
#             image_url = str(image)
#             if not image_url.startswith(("data:", "http://", "https://")):
#                 image_url = f"data:image/png;base64,{image_url}"
#             content.append({
#                 "type": "input_image",
#                 "image_url": image_url,
#                 "detail": "high",
#             })

#         openai_input.append({
#             "role": message.get("role", "user"),
#             "content": content,
#         })

#     return openai_input


# def run_openai_vlm_generator(
#     chat_messages: List[Dict[str, Any]],
#     response_format: Dict[str, Any] | None = None,
# ):
#     api_key = config.OPENAI_API_KEY.strip()
#     if not api_key:
#         raise RuntimeError("OPENAI_API_KEY is empty. Set it in config.py.")

#     payload: Dict[str, Any] = {
#         "model": config.OPENAI_VLM_MODEL,
#         "input": _build_openai_vlm_input(chat_messages),
#         "reasoning": {"effort": "none"},
#         "max_output_tokens": config.OPENAI_VLM_MAX_OUTPUT_TOKENS,
#         "stream": True,
#     }
#     if response_format is not None:
#         payload["text"] = {"format": response_format}

#     with requests.post(
#         config.OPENAI_VLM_API_URL,
#         headers={
#             "Authorization": f"Bearer {api_key}",
#             "Content-Type": "application/json",
#             "Accept": "text/event-stream",
#         },
#         json=payload,
#         stream=True,
#         timeout=600,
#     ) as response:
#         try:
#             response.raise_for_status()
#         except requests.HTTPError as exc:
#             raise RuntimeError(
#                 f"OpenAI VLM request failed ({response.status_code}): "
#                 f"{response.text[:1000]}"
#             ) from exc

#         for line in response.iter_lines(decode_unicode=True):
#             if isinstance(line, bytes):
#                 line = line.decode("utf-8")
#             if not line or not line.startswith("data:"):
#                 continue

#             event_data = line[5:].strip()
#             print(f"event_data: {event_data}")
#             if event_data == "[DONE]":
#                 break

#             event = json.loads(event_data)
#             event_type = event.get("type")
#             if event_type == "response.output_text.delta":
#                 delta = event.get("delta", "")
#                 if delta:
#                     yield delta
#             elif event_type == "response.failed":
#                 error = event.get("response", {}).get("error")
#                 raise RuntimeError(f"OpenAI VLM response failed: {error}")
#             elif event_type == "error":
#                 raise RuntimeError(
#                     f"OpenAI VLM streaming error: {event.get('message', event)}"
#                 )

def classification_api(image_info: list[dict[str, Any]]):
    files = []
    for metadata in image_info:
        
        image_list = metadata.get("image_buffers")
        del metadata["image_buffers"]
        for index, image in enumerate(image_list):
            files.append(("images", (f"{metadata.get("description")}_{index+1}.png", image, "image/png")))
    
    response = requests.post(config.CLASSIFICATION_API_URL, data={"image_info": json.dumps(image_info)}, files=files)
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
    response = requests.post(config.DETECTION_API_URL, data={"detection_info": json.dumps(detection_info)}, files=files)
    response.raise_for_status()

    return response.json()

def segmentation_api(segmentation_info: list[dict[str, Any]]):
    files = []
    for metadata in segmentation_info:
        image = metadata.get("image_buffer")
        image.seek(0)
        files.append(("images", (f"{metadata.get("description")}_{metadata.get("slice_number")}.png", image, "image/png")))
        del metadata["image_buffer"]

    response = requests.post(config.SEGMENTATION_API_URL, data={"segmentation_info": json.dumps(segmentation_info)}, files=files)
    response.raise_for_status()

    return response.json()

def embedding_api(texts: list[str]):
    try:
        response = requests.post(config.EMBEDDING_API_URL, json={"texts": texts})
        response.raise_for_status()

        return response.json()["embeddings"]
    except Exception as e:
        print(f"embedding error: {e}")
        traceback.print_exc()

def rag_data_api():
    try:
        response = requests.post(config.RAG_DATA_API_URL)
        response.raise_for_status()

        return response.json()
    except Exception as e:
        print(f"rag_data_api 에러: {e}")
        return None

    