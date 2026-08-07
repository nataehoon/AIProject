import pyarrow as pa
import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download
from fastapi import FastAPI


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
        revision="main",
    )

    print(f"file_path: {file_path}")

    return file_path


def _is_shoulder_mri_mesh(mesh_major) -> bool:
    """MeSH terms를 기준으로 어깨 MRI 논문인지 검사합니다."""

    mesh_terms = mesh_major or []

    mesh_text = " ".join(
        str(term)
        for term in mesh_terms
        if term
    ).casefold()

    has_shoulder = "shoulder" in mesh_text

    has_mri = any(
        keyword in mesh_text
        for keyword in (
            "mri",
            "magnetic resonance imaging",
            "magnetic resonance",
        )
    )

    return has_shoulder and has_mri


def _get_source_url(document_id: str):
    if not document_id:
        return ""

    return (
        f"https://pubmed.ncbi.nlm.nih.gov/"
        f"{document_id}/"
    )


def _create_doc_chunk(row: dict):
    document_id = str(row.get("pmid") or "")
    title = str(row.get("title") or "").strip()
    abstract = str(row.get("abstractText") or "").strip()

    content = (
        f"Title: {title}\n\n"
        f"Abstract: {abstract}"
    )

    return {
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
            "mesh_terms": row.get("meshMajor") or [],
            "source_url": _get_source_url(document_id),
        },
    }


@app.post("/v1/get_rag_data")
def get_rag_data():
    # PyArrow와 HF 다운로드는 동기 작업이므로
    # async def 대신 일반 def를 사용합니다.
    file_path = _download_dataset()

    print("Parquet 파일을 엽니다.")

    parquet_file = pq.ParquetFile(file_path, memory_map=True)

    print(parquet_file.schema_arrow)

    total_rows = parquet_file.metadata.num_rows

    print(f"전체 논문 수: {total_rows:,}")

    requested_columns = [
        "pmid",
        "title",
        "abstractText",
        "year",
        "meshMajor",
        "journal",
    ]

    available_columns = set(parquet_file.schema_arrow.names)

    columns = [column for column in requested_columns if column in available_columns]

    if "meshMajor" not in columns:
        raise RuntimeError("Parquet 파일에 meshMajor 컬럼이 없습니다.")

    chunks = []
    processed_rows = 0
    matched_rows = 0
    next_progress_log = 1_000_000

    for batch in parquet_file.iter_batches(batch_size=65_536, columns=columns, use_threads=True):
        mesh_column_index = (batch.schema.get_field_index("meshMajor"))

        mesh_values = batch.column(mesh_column_index).to_pylist()

        matched_indices = [index for index, mesh_major in enumerate(mesh_values) if _is_shoulder_mri_mesh(mesh_major)]

        if matched_indices:
            filtered_batch = batch.take(
                pa.array(
                    matched_indices,
                    type=pa.int64(),
                )
            )

            matched_rows_data = (filtered_batch.to_pylist())

            chunks.extend(_create_doc_chunk(row) for row in matched_rows_data)

            matched_rows += len(matched_rows_data)

        processed_rows += batch.num_rows

        if processed_rows >= next_progress_log:
            progress = (processed_rows / total_rows * 100 if total_rows else 0)

            print(
                f"진행: {processed_rows:,}/{total_rows:,} "
                f"({progress:.1f}%) · "
                f"매칭: {matched_rows:,}"
            )

            next_progress_log += 1_000_000

    print(
        f"논문 검색 완료 · "
        f"전체 {processed_rows:,}건 · "
        f"매칭 {matched_rows:,}건"
    )

    return chunks