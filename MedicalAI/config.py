import os
VLM_API_URL = "https://overrate-comprised-outfield.ngrok-free.dev/v1/transformers/image/completions"
VLM_NUM_PREDICT = 8192
VLM_NUM_CTX = 32768
VLM_MAX_TOKEN = 1024
VLM_THINK = False

LLM_API_URL = "https://overrate-comprised-outfield.ngrok-free.dev/v1/transformers/image/completions"
LLM_NUM_PREDICT = 8192
LLM_NUM_CTX = 8192
LLM_MAX_TOKEN = 2048
LLM_THINK = True

ROUTER_LLM_API_URL = "https://overrate-comprised-outfield.ngrok-free.dev/v1/transformers/image/completions"
ROUTER_NUM_PREDICT = 1024
ROUTER_NUM_CTX = 2048
ROUTER_MAX_TOKEN = 2048
ROUTER_THINK = False

DEFAULT_TEMPERATURE = 0.0

DEFAULT_EMBEDDING_MODEL = "BM-K/KoSimCSE-roberta-multitask"
QA_DATASET_MODEL = "lavita/MedQuAD"
PAPER_DATASET_MODEL = "ahmedabdelwahed/Medical_papers_title_and_abstract_NLP_dataset"

RAG_SIMILARITY = "0.25"

VISION_API_BASE_URL = os.getenv("VISION_API_BASE_URL", "http://127.0.0.1:8000")
CLASSIFICATION_API_URL = os.getenv(
    "CLASSIFICATION_API_URL",
    f"{VISION_API_BASE_URL}/v1/classification",
)
DETECTION_API_URL = os.getenv(
    "DETECTION_API_URL",
    f"{VISION_API_BASE_URL}/v1/detection",
)
SEGMENTATION_API_URL = os.getenv(
    "SEGMENTATION_API_URL",
    f"{VISION_API_BASE_URL}/v1/segmentation",
)
EMBEDDING_API_URL = os.getenv("EMBEDDING_API_URL", f"http://127.0.0.1:8000/v1/embeddings")
RAG_DATA_API_URL = os.getenv("RAG_DATA_API_URL", f"http://127.0.0.1:8001/v1/get_rag_data")