from __future__ import annotations

import argparse
import json
import re
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Iterator
from uuid import UUID, uuid4

import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download


SOURCE_KEY = "pubmed_bioasq_2022"
DATASET_ID = "jmhb/pubmed_bioasq_2022"
PARQUET_PATH = "data/allMeSH_2022.parquet"


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return " ".join(filter(None, (_text(item) for item in value)))
    if isinstance(value, dict):
        return " ".join(filter(None, (_text(item) for item in value.values())))
    return " ".join(str(value).split())


def _strings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [text for item in value if (text := _text(item))]
    return [_text(value)] if _text(value) else []


@dataclass(frozen=True)
class DocumentSection:
    name: str
    text: str


@dataclass(frozen=True)
class NormalizedDocument:
    """모든 데이터셋 어댑터가 반환해야 하는 공통 형식."""

    source_key: str
    source_document_id: str
    document_type: str
    title: str
    sections: tuple[DocumentSection, ...]
    language: str = "en"
    published_year: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def searchable_text(self) -> str:
        body = "\n".join(section.text for section in self.sections)
        return f"{self.title}\n{body}"


@dataclass(frozen=True)
class TextChunk:
    document_id: UUID
    section_name: str
    chunk_index: int
    content: str
    token_count: int


@dataclass(frozen=True)
class IngestionConfig:
    source_key: str = SOURCE_KEY
    revision: str = "main"
    minimum_year: int = 2000
    max_source_records: int | None = 100_000
    max_documents: int | None = 100
    parquet_batch_size: int = 4096
    progress_every: int = 10_000
    strict_imaging_focus: bool = True


@dataclass
class IngestionStats:
    scanned_records: int = 0
    accepted_documents: int = 0
    skipped_documents: int = 0
    processed_documents: int = 0
    processed_chunks: int = 0
    failed_documents: int = 0


class DatasetAdapter(ABC):
    """데이터셋별 필드 차이를 NormalizedDocument로 변환."""

    @abstractmethod
    def iter_documents(self) -> Iterator[NormalizedDocument]:
        pass


class PubmedBioasqAdapter(DatasetAdapter):
    COLUMNS = (
        "pmid",
        "_id",
        "PMID",
        "title",
        "ArticleTitle",
        "abstractText",
        "abstract",
        "text",
        "journal",
        "year",
        "meshMajor",
        "meshMinor",
        "mesh_major",
        "mesh_minor",
        "language",
    )

    def __init__(self, revision: str, parquet_batch_size: int = 4096) -> None:
        self.revision = revision
        self.parquet_batch_size = parquet_batch_size

    def _download_parquet(self) -> str:
        print(
            "[데이터셋 준비] 로컬 캐시를 확인합니다. "
            "첫 실행은 약 13GB 다운로드로 오래 걸릴 수 있습니다."
        )
        return hf_hub_download(
            repo_id=DATASET_ID,
            filename=PARQUET_PATH,
            repo_type="dataset",
            revision=self.revision,
        )

    def iter_documents(self) -> Iterator[NormalizedDocument]:
        parquet_file = pq.ParquetFile(self._download_parquet(), memory_map=True)
        available = set(parquet_file.schema_arrow.names)
        columns = [column for column in self.COLUMNS if column in available]

        try:
            for batch in parquet_file.iter_batches(
                batch_size=self.parquet_batch_size,
                columns=columns,
                use_threads=True,
            ):
                for row in batch.to_pylist():
                    document = self._normalize(row)
                    if document:
                        yield document
        finally:
            parquet_file.close(force=True)

    def _normalize(self, row: dict[str, Any]) -> NormalizedDocument | None:
        title = _text(row.get("title") or row.get("ArticleTitle"))
        abstract = _text(
            row.get("abstractText") or row.get("abstract") or row.get("text")
        )
        if not title or not abstract:
            return None

        pmid = _text(row.get("pmid") or row.get("_id") or row.get("PMID"))
        try:
            year = int(row["year"]) if row.get("year") else None
        except (TypeError, ValueError):
            year = None

        return NormalizedDocument(
            source_key=SOURCE_KEY,
            source_document_id=pmid or title,
            document_type="paper",
            title=title,
            sections=(DocumentSection("abstract", abstract),),
            language=_text(row.get("language")) or "en",
            published_year=year,
            metadata={
                "pmid": pmid,
                "journal": _text(row.get("journal")),
                "mesh_major": _strings(
                    row.get("meshMajor") or row.get("mesh_major")
                ),
                "mesh_minor": _strings(
                    row.get("meshMinor") or row.get("mesh_minor")
                ),
            },
        )


class ShoulderMriFilter:
    SHOULDER_TERMS = (
        "shoulder",
        "rotator cuff",
        "supraspinatus",
        "infraspinatus",
        "subscapularis",
        "teres minor",
        "glenoid",
        "glenohumeral",
        "bankart",
        "slap lesion",
        "long head of the biceps",
        "acromioclavicular",
        "subacromial",
        "subdeltoid",
    )
    MRI_TERMS = (
        "magnetic resonance",
        "mri",
        "mr imaging",
        "mr arthrography",
        "magnetic resonance arthrography",
    )

    def __init__(
        self,
        minimum_year: int = 2000,
        strict_imaging_focus: bool = True,
    ) -> None:
        self.minimum_year = minimum_year
        self.strict_imaging_focus = strict_imaging_focus
        self.shoulder_pattern = self._pattern(self.SHOULDER_TERMS)
        self.mri_pattern = self._pattern(self.MRI_TERMS)

    @staticmethod
    def _pattern(terms: tuple[str, ...]) -> re.Pattern[str]:
        joined = "|".join(
            sorted((re.escape(term) for term in terms), key=len, reverse=True)
        )
        return re.compile(rf"(?<!\w)(?:{joined})(?!\w)", re.I)

    def accept(self, document: NormalizedDocument) -> bool:
        if document.published_year and document.published_year < self.minimum_year:
            return False
        if document.language.casefold() not in {"en", "eng", "english"}:
            return False

        mesh = " ".join(
            _strings(document.metadata.get("mesh_major"))
            + _strings(document.metadata.get("mesh_minor"))
        )
        full_text = f"{mesh}\n{document.searchable_text}"
        if not self.shoulder_pattern.search(full_text):
            return False

        mri_text = (
            f"{mesh}\n{document.title}"
            if self.strict_imaging_focus
            else full_text
        )
        return bool(self.mri_pattern.search(mri_text))


class SentenceTokenChunker:
    """공백 기준 토큰 윈도우 청킹. 실제 tokenizer는 시스템 연결 시 교체."""

    def __init__(self, max_tokens: int = 400, overlap_tokens: int = 50) -> None:
        if max_tokens < 1 or not 0 <= overlap_tokens < max_tokens:
            raise ValueError("max_tokens와 overlap_tokens 설정이 올바르지 않습니다.")
        self.max_tokens = max_tokens
        self.overlap_tokens = overlap_tokens

    def chunk(
        self,
        document_id: UUID,
        document: NormalizedDocument,
    ) -> list[TextChunk]:
        chunks: list[TextChunk] = []
        step = self.max_tokens - self.overlap_tokens

        for section in document.sections:
            words = section.text.split()
            for start in range(0, len(words), step):
                content_words = words[start : start + self.max_tokens]
                if not content_words:
                    break
                chunks.append(
                    TextChunk(
                        document_id=document_id,
                        section_name=section.name,
                        chunk_index=len(chunks),
                        content=" ".join(content_words),
                        token_count=len(content_words),
                    )
                )
                if start + self.max_tokens >= len(words):
                    break
        return chunks


DocumentHandler = Callable[
    [NormalizedDocument, tuple[TextChunk, ...]],
    None,
]


class PreviewHandler:
    def __init__(self, limit: int = 3) -> None:
        self.limit = limit
        self.count = 0

    def __call__(
        self,
        document: NormalizedDocument,
        chunks: tuple[TextChunk, ...],
    ) -> None:
        if self.count >= self.limit:
            return
        print("\n" + "=" * 80)
        print(f"PMID: {document.source_document_id}")
        print(f"Title: {document.title}")
        print(f"Year: {document.published_year}")
        print(f"MeSH: {document.metadata.get('mesh_major', [])}")
        print(f"Chunks: {len(chunks)}")
        if chunks:
            print(f"First chunk: {chunks[0].content[:500]}")
        self.count += 1


class RagCollectionPipeline:
    def __init__(
        self,
        adapter: DatasetAdapter,
        document_filter: ShoulderMriFilter,
        chunker: SentenceTokenChunker,
        handler: DocumentHandler,
        config: IngestionConfig,
    ) -> None:
        self.adapter = adapter
        self.document_filter = document_filter
        self.chunker = chunker
        self.handler = handler
        self.config = config

    def run(self) -> IngestionStats:
        stats = IngestionStats()
        documents = self.adapter.iter_documents()

        try:
            for document in documents:
                stats.scanned_records += 1

                if self.document_filter.accept(document):
                    stats.accepted_documents += 1
                    try:
                        chunks = tuple(self.chunker.chunk(uuid4(), document))
                        self.handler(document, chunks)
                        stats.processed_documents += 1
                        stats.processed_chunks += len(chunks)
                    except Exception:
                        stats.failed_documents += 1
                        raise
                else:
                    stats.skipped_documents += 1

                if (
                    self.config.progress_every > 0
                    and stats.scanned_records % self.config.progress_every == 0
                ):
                    print(
                        f"[스캔 진행] 검사={stats.scanned_records:,} "
                        f"선택={stats.accepted_documents:,}"
                    )

                source_limit = self.config.max_source_records
                document_limit = self.config.max_documents
                if source_limit is not None and stats.scanned_records >= source_limit:
                    break
                if (
                    document_limit is not None
                    and stats.accepted_documents >= document_limit
                ):
                    break
        finally:
            close = getattr(documents, "close", None)
            if close:
                close()

        print(f"\n[수집 완료] {asdict(stats)}")
        return stats


AdapterFactory = Callable[[IngestionConfig], DatasetAdapter]
ADAPTERS: dict[str, AdapterFactory] = {
    SOURCE_KEY: lambda config: PubmedBioasqAdapter(
        revision=config.revision,
        parquet_batch_size=config.parquet_batch_size,
    )
}


def collect_rag_data(
    config: IngestionConfig,
    handler: DocumentHandler | None = None,
) -> IngestionStats:
    """handler에 현재 시스템의 DB 저장 함수를 전달하면 바로 연결할 수 있다."""

    try:
        adapter = ADAPTERS[config.source_key](config)
    except KeyError as error:
        raise ValueError(f"지원하지 않는 데이터셋: {config.source_key}") from error

    return RagCollectionPipeline(
        adapter=adapter,
        document_filter=ShoulderMriFilter(
            minimum_year=config.minimum_year,
            strict_imaging_focus=config.strict_imaging_focus,
        ),
        chunker=SentenceTokenChunker(),
        handler=handler or PreviewHandler(),
        config=config,
    ).run()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Shoulder MRI RAG 데이터 수집기"
    )
    parser.add_argument("--source", default=SOURCE_KEY)
    parser.add_argument("--revision", default="main")
    parser.add_argument("--minimum-year", type=int, default=2000)
    parser.add_argument("--max-source-records", type=int, default=100_000)
    parser.add_argument("--max-documents", type=int, default=100)
    parser.add_argument("--parquet-batch-size", type=int, default=4096)
    parser.add_argument("--progress-every", type=int, default=10_000)
    parser.add_argument(
        "--broad-imaging-filter",
        action="store_true",
        help="초록에만 MRI가 있어도 허용",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    stats = collect_rag_data(
        IngestionConfig(
            source_key=args.source,
            revision=args.revision,
            minimum_year=args.minimum_year,
            max_source_records=args.max_source_records,
            max_documents=args.max_documents,
            parquet_batch_size=args.parquet_batch_size,
            progress_every=args.progress_every,
            strict_imaging_focus=not args.broad_imaging_filter,
        )
    )
    print(f"\n수집 결과: {json.dumps(asdict(stats), ensure_ascii=False)}")


if __name__ == "__main__":
    main()
