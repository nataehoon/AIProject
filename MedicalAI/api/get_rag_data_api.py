import requests
import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download
from fastapi import FastAPI

EMBEDDING_API_URL = "http://127.0.0.1:8000/v1/embeddings"

DATASET_ID = "jmhb/pubmed_bioasq_2022"
PARQUET_PATH = "data/allMeSH_2022.parquet"

app = FastAPI(
    title="RAG Data API",
    version="1.0.0",
)

def _download_dataset():
    print("Hugging Face 데이터셋 파일을 확인합니다.")

    file_path = hf_hub_download(
        repo_id=DATASET_ID,
        filename=PARQUET_PATH,
        repo_type="dataset",
        revision="main"
    )

    print(f"file_path: {file_path}")

    return file_path

def _is_shoulder_mri_paper(row: dict):
    """어깨 MRI와 관련된 데이터만 추출"""

    title = row.get("title", "")
    abstract = row.get("abstractText", "")
    mesh_major = row.get("meshMajor", [])

    title = title.lower()
    abstract = abstract.lower()
    mesh_text = " ".join(mesh_major).lower()

    shoulder_keyword = [
        "shoulder",
    ]

    mri_keyword = [
        "mri",
        "magnetic resonance imaging",
        "magnetic resonance",
    ]

    has_shoulder = any(keyword in mesh_text for keyword in shoulder_keyword)
    has_mri = any(keyword in mesh_text for keyword in mri_keyword)

    return has_shoulder and has_mri

def _get_source_url(document_id: str):
    if not document_id:
        return ""

    return f"https://pubmed.ncbi.nlm.nih.gov/{document_id}/"

def _create_doc_chunk(row: dict):
    document_id = str(row.get("pmid") or "")
    title = (row.get("title") or "").strip()
    abstract = (row.get("abstractText") or "").strip()
    content = f"Title: {title}\n\nAbstract: {abstract}"

    return{
        "chunk_id": f"{document_id}_0",
        "document_id": document_id,
        "chunk_index": 0,
        "content": content,
        "metadata": {
            "pmid": document_id,
            "title": title,
            "abstract": abstract,
            "journal": row.get("journal"),
            "year": row.get("year"),
            "mesh_terms": row.get("meshMajor"),
            "source_url": _get_source_url(document_id)
        }
    }

@app.post("/v1/get_rag_data")
async def get_rag_data():
    file_path = _download_dataset()
    
    print("허깅페이스에서 논문 데이터를 다운로드 합니다.")
    parquet_file = pq.ParquetFile(file_path, memory_map=True)
    print(f"parquet_file.schema_arrow.names: {parquet_file.schema_arrow.names}")

    requested_columns = [
                    "pmid",
                    "title",
                    "abstractText",
                    "year",
                    "meshMajor",
                    "journal",
                    "language"
                ]
    
    columns = [column for column in requested_columns if column in set(parquet_file.schema_arrow.names)]

    chunks = []
    for batch in parquet_file.iter_batches(batch_size=1, columns=columns,):
        rows = batch.to_pylist()

        for row in rows:
            if not _is_shoulder_mri_paper(row):
                continue
            
            chunk = _create_doc_chunk(row)
            chunks.append(chunk)

            break

        if(chunks):
            break

    return chunks