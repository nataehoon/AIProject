from huggingface_hub import hf_hub_download
import pyarrow.parquet as pq
import requests

EMBEDDING_API_URL = "http://127.0.0.1:8000/v1/embeddings"

DATASET_ID = "jmhb/pubmed_bioasq_2022"
PARQUET_PATH = "data/allMeSH_2022.parquet"

def download_dataset():
    print("Hugging Face 데이터셋 파일을 확인합니다.")

    file_path = hf_hub_download(
        repo_id=DATASET_ID,
        filename=PARQUET_PATH,
        repo_type="dataset",
        revision="main"
    )

    return file_path

def is_shoulder_mri_paper(row: dict):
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

def get_source_url(document_id: str):
    if not document_id:
        return ""

    return f"https://pubmed.ncbi.nlm.nih.gov/{document_id}/"

def embedding_api(texts: list[str]):

    response = requests.post(EMBEDDING_API_URL, json={"texts": texts})
    response.raise_for_status()

    return response.json()["embeddings"]

def create_chunks(row: dict, chunk_size: int = 500, chunk_overlap = 100):
    chunks = []

    step = chunk_size - chunk_overlap

    document_id = str(row.get("pmid") or "")
    title = (row.get("title") or "").strip()
    abstract = (row.get("abstractText") or "").strip()
    content = f"Title: {title}\n\nAbstract: {abstract}"

    embedding_data = []
    for index, start in enumerate(range(0, len(content), step)):
        end = start + chunk_size
        chunk = content[start:end].strip()
        embedding_data.append(chunk)
        if chunk:
            chunks.append({
                "chunk_id": f"{document_id}_{index}",
                "document_id": document_id,
                "chunk_index": index,
                "content": chunk,
                "metadata": {
                    "pmid": document_id,
                    "title": title,
                    "abstract": abstract,
                    "journal": (row.get("journal") or "").strip(),
                    "year": row.get("year"),
                    "mesh_terms": row.get("meshMajor") or [],
                    "source_url": get_source_url(document_id)
                }
            })

    embedding_list = embedding_api(embedding_data)
    for chunk, embedd in zip(chunks, embedding_list):
        chunk["embedding"] = embedd

    for chunk in chunks:
        print("=" * 80)
        print(f"청크 ID: {chunk['chunk_id']}")
        print(f"본문: {chunk['content']}")
        print(f"임베딩 차원: {len(chunk['embedding'])}")
        print(f"임베딩 일부: {chunk['embedding'][:5]}")
    
    return chunks

def read_dataset():
    file_path = download_dataset()

    parquet_file = pq.ParquetFile(file_path, memory_map=True)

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

    for batch in parquet_file.iter_batches(batch_size=1, columns=columns,):
        rows = batch.to_pylist()

        for row in rows:
            if not is_shoulder_mri_paper(row):
                continue

            chunks = create_chunks(row, 500, 100)

            return


if __name__ == "__main__":
    read_dataset()