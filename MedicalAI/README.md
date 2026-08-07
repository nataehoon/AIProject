# MedicalAI

<div align="center">

### DICOM MRI를 구조화된 근거와 함께 해석하는 멀티모달 의료 AI 파이프라인

**DICOM 전처리 · Vision AI Cascade · VLM 판독 · GraphRAG 검증 · 의료 데이터 기반 Chat**

<br />

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.58-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.135-009688?style=flat-square&logo=fastapi&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-2.13-EE4C2C?style=flat-square&logo=pytorch&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL%20%2B%20pgvector-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![License](https://img.shields.io/badge/purpose-research%20prototype-6B7280?style=flat-square)

</div>

> MedicalAI는 DICOM MRI에서 이상 가능성이 있는 슬라이스를 선별하고 병변 후보를 탐지·분할한 뒤, VLM 판독 초안을 PubMed 논문 기반 GraphRAG로 재검증하는 연구용 프로토타입입니다.

## 목차

- [프로젝트 한눈에 보기](#프로젝트-한눈에-보기)
- [System Architecture](#system-architecture)
- [핵심 파이프라인 1 — MRI 분석](#핵심-파이프라인-1--mri-분석)
- [핵심 파이프라인 2 — Router 기반 의료 채팅](#핵심-파이프라인-2--router-기반-의료-채팅)
- [GraphRAG 데이터 아키텍처](#graphrag-데이터-아키텍처)
- [기술 스택](#기술-스택)
- [프로젝트 구조](#프로젝트-구조)
- [Practice 실습](#practice-실습)
- [실행 방법](#실행-방법)
- [구현 상태와 기술적 한계](#구현-상태와-기술적-한계)
- [의료 데이터 주의사항](#의료-데이터-주의사항)

---

## 프로젝트 한눈에 보기

의료 영상 분석에서는 모든 슬라이스를 하나의 생성형 모델에 그대로 전달하는 방식만으로는 **추론 비용**, **병변 위치에 대한 설명력**, **생성 결과의 근거 부족**을 함께 해결하기 어렵습니다.

MedicalAI는 이 문제를 하나의 거대한 모델에 맡기지 않고 역할별 파이프라인으로 분리했습니다.

| 해결하려는 문제 | 설계 선택 | 기대 효과 |
| --- | --- | --- |
| 전체 MRI 볼륨의 높은 추론 비용 | BiomedCLIP으로 의미 있는 슬라이스 우선 선별 | 후속 모델의 입력 범위 축소 |
| 생성형 모델만으로 병변 위치를 특정하기 어려움 | Grounding DINO 탐지 → MedSAM 분할 | 좌표와 마스크를 보조 근거로 제공 |
| 제한된 GPU 메모리 | 요청 단계마다 모델을 하나만 적재하고 즉시 해제 | 단일 GPU에서도 3단계 비전 파이프라인 운용 |
| VLM 판독의 환각 가능성 | 판독문을 검색 질의로 재작성한 뒤 PubMed GraphRAG 수행 | 논문·의료 엔티티·관계와 비교 가능한 검증 문맥 확보 |
| 방대한 논문에서 관련 자료를 선별하기 어려움 | BioASQ/PubMed의 MeSH 용어로 어깨 MRI 문서 필터링 | 분석 범위에 맞는 지식 그래프 입력 구성 |
| LLM 그래프 추출 결과의 오류 가능성 | 문서별 job 상태와 추출·수정 시도 횟수 관리 | 실패 추적과 재검증·재처리 기반 마련 |
| 모든 채팅 질문에 동일한 RAG 비용 발생 | Router LLM으로 간단 문답·의료 질문과 관련 신체 부위 구분 | 의료 질문에만 문맥 요약·DB 조회·GraphRAG 수행 |

### 구현 범위

- DICOM ZIP 업로드 및 `PixelData` 기반 시리즈 그룹화
- MR 슬라이스 정규화 및 PNG 변환
- BiomedCLIP 기반 zero-shot 슬라이스 분류
- Grounding DINO 기반 병변 후보 bounding box 탐지
- MedSAM 기반 관심 영역 segmentation mask 생성
- FastAPI 기반 분류·탐지·분할·문장 임베딩 로컬 GPU API
- 원본 영상·마스크·구조화 메타데이터를 결합한 VLM 판독
- PubMed/BioASQ 논문의 MeSH 기반 어깨 MRI 문서 수집
- LLM 기반 의료 엔티티·관계 추출과 문서별 GraphRAG 작업 상태 관리
- KoSimCSE 임베딩과 PostgreSQL `pgvector` 기반 그래프·문서 검색
- GraphRAG 문맥을 이용한 LLM 최종 보고서 검증
- 사용자별 분석 결과 저장 및 의료 데이터 기반 후속 채팅
- JWT·쿠키 기반 로그인과 Streamlit 멀티페이지 UI
- RAG 수집·그래프화 진행률, 단계별 로그, 품질 지표를 표시하는 운영 대시보드

---

## System Architecture

```mermaid
flowchart LR
    User["사용자"] --> UI["Streamlit UI"]

    subgraph APP["Application"]
        UI --> Auth["Member Service"]
        UI --> Medical["Medical Service"]
        UI --> Chat["Chat Service"]
        UI --> RAGOps["RAG Control Center"]
        Medical --> DICOM["DICOM Processor"]
        Medical --> VisionClient["Vision API Client"]
        Medical --> AIClient["VLM / LLM Client"]
        Medical --> RAG["GraphRAG Service"]
        Chat --> Router["Router LLM"]
        Chat -->|"medical questions only"| RAG
        Chat --> AIClient
        RAGOps --> RAGPipeline["GraphRAG Build Pipeline"]
    end

    subgraph APIS["FastAPI Services"]
        VisionClient --> LocalGPU["Local GPU API · :8000"]
        RAG --> LocalGPU
        LocalGPU --> CLIP["BiomedCLIP"]
        LocalGPU --> DINO["Grounding DINO"]
        LocalGPU --> SAM["MedSAM"]
        LocalGPU --> Embed["KoSimCSE Embedding"]
        RAGPipeline --> DataAPI["RAG Data API · :8001"]
    end

    subgraph KNOWLEDGE["GraphRAG & Persistence"]
        HF["Hugging Face<br/>PubMed BioASQ"] --> DataAPI
        DataAPI --> Filter["Shoulder + MRI<br/>MeSH Filter"]
        Filter --> Docs["Paper Chunks"]
        RAGPipeline --> LLMGraph["LLM Entity / Relation Extraction"]
        Docs --> LLMGraph
        LLMGraph --> GraphDB[("PostgreSQL + pgvector<br/>Documents · Jobs · Entities · Relations")]
        RAG --> GraphDB
        Auth <--> GraphDB
        Medical <--> GraphDB
        Chat <--> GraphDB
    end

    SAM --> AIClient
    AIClient --> ModelAPI["OpenAI-compatible<br/>MedGemma API"]
```

### 계층별 책임

| Layer | 주요 모듈 | 책임 |
| --- | --- | --- |
| Presentation | `home.py`, `view/` | 로그인, 페이지 라우팅, 파일 업로드, RAG 진행 상태, 채팅 스트리밍 |
| Application Service | `services/` | MRI 분석, GraphRAG 구축·검색, 채팅 라우팅, 인증 |
| Medical Image Processing | `modules/dicomdir_processor.py`, `modules/image_analysis_pipeline.py` | DICOM 로드, 시리즈 그룹화, 영상 정규화, 비전 단계 연결 |
| AI Gateway | `modules/ai_processor.py` | Vision API, Router LLM, VLM, LLM 요청 규격 통합 |
| Local AI Inference | `api/local_gpu_api.py` | BiomedCLIP·Grounding DINO·MedSAM·KoSimCSE 추론 및 GPU 수명주기 관리 |
| RAG Data Collection | `api/get_rag_data_api.py` | PubMed/BioASQ 다운로드, MeSH 필터링, 문서 청크 생성 |
| GraphRAG | `services/medical_service.py`, `services/rag_service.py` | 그래프 추출·검증·저장, 엔티티 우선 문서 검색, 검증 문맥 구성 |
| Persistence | `modules/db_repository.py` | PostgreSQL connection pool, 쿼리, 트랜잭션 |
| Domain Model | `models/` | 사용자, 분석 결과, AI payload DTO |

이 구조에서 Streamlit 화면은 모델을 직접 제어하지 않습니다. `MedicalService`가 분석 흐름을 조정하고, 이미지 처리와 외부 AI 호출, 검색, 저장을 각각 독립 모듈에 위임합니다.

---

## 핵심 파이프라인 1 — MRI 분석

```mermaid
sequenceDiagram
    autonumber
    actor User as 사용자
    participant UI as Streamlit
    participant Service as MedicalService
    participant DICOM as DICOM Processor
    participant Vision as Vision API
    participant VLM as VLM
    participant RAG as GraphRAG
    participant LLM as Validation LLM
    participant DB as PostgreSQL

    User->>UI: DICOM ZIP 업로드
    UI->>Service: 분석 요청
    Service->>DICOM: DICOM 탐색 및 시리즈 그룹화
    DICOM-->>Service: 정규화된 MR 슬라이스 + 메타데이터
    Service->>Vision: 전체 슬라이스 분류
    Vision-->>Service: 이상 가능 슬라이스 + label + score
    Service->>Vision: label 기반 병변 후보 탐지
    Vision-->>Service: bounding boxes
    Service->>Vision: box 기반 분할
    Vision-->>Service: segmentation masks + IoU
    Service->>VLM: 원본 영상 + 마스크 + AI 메타데이터
    VLM-->>Service: 판독 초안
    Service->>RAG: 초안 기반 검색 질의
    RAG-->>Service: 관련 논문 + 엔티티·관계 Top-k
    Service->>LLM: 초안 + 검색 문맥 검증
    LLM-->>Service: 최종 의료 보고서
    Service->>DB: 사용자별 결과 저장
    Service-->>UI: 단계별 상태 반환
```

### 1. DICOM을 모델 입력 단위로 구조화

`dicom_analyze_process()`는 ZIP 내부 파일을 순회하면서 실제 `PixelData`가 있는 DICOM만 수집합니다. 이후 `SeriesInstanceUID`를 기준으로 슬라이스를 그룹화해 서로 다른 시리즈가 섞이지 않도록 합니다.

각 MR 슬라이스는 min-max normalization 후 RGB PNG로 변환되며, 다음 메타데이터와 함께 파이프라인을 통과합니다.

```text
modality → body_part → series_description → slice_number
         → classification → detections → segmentations → image
```

### 2. 역할이 분리된 Vision AI Cascade

```mermaid
flowchart LR
    MRI["MR Series"] --> C["① BiomedCLIP"]
    C -->|"이상 가능 슬라이스 선별"| D["② Grounding DINO"]
    D -->|"label-guided bbox"| S["③ MedSAM"]
    S -->|"mask + IoU"| V["④ VLM"]
    MRI -->|"원본 슬라이스"| V
    C -->|"class / score"| V
    D -->|"bbox / score"| V
    V --> Draft["Radiology Draft"]
```

- **Classification — BiomedCLIP**
  MRI 슬라이스와 의료 문장 후보를 동일 임베딩 공간에서 비교합니다. `Normal shoulder MRI`로 분류된 슬라이스는 후속 탐지 대상에서 제외하고, 이상 가능성이 있는 슬라이스만 전달합니다.

- **Detection — Grounding DINO**
  분류 결과의 label을 text prompt로 사용해 해당 구조 또는 병변 후보의 `bbox_xyxy`를 생성합니다.

- **Segmentation — MedSAM**
  탐지 box를 prompt로 받아 pixel-level mask와 IoU score를 생성합니다.

- **Interpretation — VLM**
  원본 MRI, segmentation mask, 분류 점수, 탐지 좌표를 함께 받아 최종 판독 초안을 작성합니다. 앞선 모델의 결과는 확정 진단이 아니라 VLM이 원본 영상과 대조해야 하는 **보조 근거**로 명시합니다.

### 3. 제한된 GPU를 위한 모델 수명주기

세 비전 모델을 동시에 GPU에 올리지 않습니다. FastAPI의 `VisionModelManager`가 아래 수명주기를 강제합니다.

```text
request lock
  → target model load
  → inference_mode 추론
  → response 생성
  → CPU 이동 및 참조 해제
  → CUDA cache 정리
  → next stage
```

`asyncio.Lock`으로 동시 요청의 모델 교체 충돌을 방지하고, `active_model` 상태로 둘 이상의 모델이 동시에 적재되는 실수를 차단합니다. 처리량보다 **예측 가능한 VRAM 사용량**을 우선한 프로토타입 설계입니다.

### 4. GraphRAG 기반 보고서 검증

VLM 초안을 그대로 검색하지 않고 LLM이 임상적으로 중요한 소견만 남긴 검색 문장으로 먼저 재작성합니다. 환자 메타데이터를 결합한 검색 문장은 KoSimCSE 벡터가 되고, `pgvector`의 코사인 거리로 관련 엔티티와 논문을 찾습니다.

```sql
1 - (embedding <=> query_vector) >= 0.25
ORDER BY embedding <=> query_vector
LIMIT 10  -- entity candidates
```

엔티티 검색 결과의 `job_id`로 연결된 논문을 최대 5건 조회하고, 각 논문의 의료 엔티티와 방향성 관계를 함께 검증 문맥으로 구성합니다. GraphRAG는 판독 결과를 무조건 덮어쓰는 정답지가 아니라 **용어 오류, 논리적 불일치, 과도한 추론을 점검하는 검증 레이어**로 사용합니다.

---

## 핵심 파이프라인 2 — Router 기반 의료 채팅

```mermaid
flowchart TD
    Q["사용자 질문 + 최근 문맥"] --> Chat["Chat Service"]
    Chat --> Router["Router LLM"]
    Router --> Decision{"의료 정보 필요?"}
    Decision -->|"No · 간단 문답"| Direct["Direct Prompt"]
    Direct --> LLM["Medical LLM"]
    Decision -->|"Yes · 의료 질문"| Summary["최근 문맥 요약"]
    Decision -->|"Yes · 의료 질문"| Part["신체 부위 식별"]
    Part --> DB["부위별 사용자 의료 데이터 조회"]
    Summary --> Case["질문 + 문맥 요약 + 사용자 의료 데이터"]
    DB --> Case
    Case --> GraphRAG["GraphRAG 근거 검색"]
    GraphRAG --> Evidence["관련 논문 + 엔티티 + 관계"]
    Evidence --> Prompt["종합 프롬프트 구성"]
    Prompt --> LLM
    LLM --> Stream["Streamlit streaming response"]
```

Router는 질문마다 다음 정보를 JSON으로 반환합니다.

| 필드 | 사용 목적 |
| --- | --- |
| `context_relation` | 최근 문맥과 이어지는 질문인지 새 주제인지 구분 |
| `retrieval_required` | 간단 문답인지 의료 근거가 필요한 질문인지 구분 |
| `body_part` | DB에서 조회할 사용자 의료 데이터의 신체 부위 식별 |
| `reasoning_level` | 질문 복잡도 표현 |
| `route` | direct / medical(GraphRAG) 실행 경로 결정 |

간단 문답은 별도의 문맥 요약이나 검색 없이 사용자 질문을 바로 Medical LLM에 전달해 응답합니다.

의료 정보가 필요한 질문은 최근 대화 문맥을 한 번 요약해 컨텍스트를 관리하고, Router가 식별한 신체 부위에 해당하는 사용자 의료 데이터를 DB에서 조회합니다. 질문·문맥 요약·사용자 의료 데이터를 기반으로 GraphRAG에서 관련 논문과 의료 엔티티·관계를 검색한 뒤, 모든 정보를 종합 프롬프트에 담아 Medical LLM에 전달합니다. 현재 지식 소스는 PubMed 논문 기반 GraphRAG로 단일화되어 있습니다.

---

## GraphRAG 데이터 아키텍처

```mermaid
flowchart LR
    HF["PubMed BioASQ 2022"] --> Filter["Shoulder + MRI<br/>MeSH Filter"]
    Filter --> Chunk["Title + Abstract Chunk"]
    Chunk --> DocEmbed["KoSimCSE Document Embedding"]
    DocEmbed --> Docs[("graph_documents")]
    Docs --> Job[("graph_document_jobs")]
    Job --> Extract["LLM Entity / Relation Extraction"]
    Extract --> Validate["Schema Validation + Retry State"]
    Validate --> EntityEmbed["Entity Embedding"]
    EntityEmbed --> Graph[("graph_entities<br/>graph_relationships")]
    Graph --> Search["Entity-first GraphRAG Search"]
```

`api/get_rag_data_api.py`는 `jmhb/pubmed_bioasq_2022` Parquet 데이터를 배치로 읽고, MeSH 용어에 shoulder와 MRI가 모두 포함된 논문을 선별합니다. `MedicalService.run_rag_pipeline()`은 문서를 저장한 뒤 LLM으로 허용된 의료 엔티티와 관계를 추출·검증합니다.

- 문서와 문서 임베딩은 `graph_documents`에 저장합니다.
- `graph_document_jobs`는 추출 상태, 추출 횟수, 수정 횟수, 마지막 오류를 기록합니다.
- 유효한 엔티티와 방향성 관계만 그래프 테이블에 저장하고 검색 문맥으로 사용합니다.
- Streamlit RAG Control Center는 파이프라인 진행률, 단계별 경과 시간, 로그와 데이터 건수를 표시합니다.

### 주요 테이블

| 영역 | 테이블 | 역할 |
| --- | --- | --- |
| Account | `member`, `member_profile` | 로그인 계정과 사용자 프로필 |
| Medical Record | `mediinfo` | 사용자별 파일명, modality, 부위, 최종 보고서 |
| Graph Documents | `graph_documents` | PubMed 문서, 메타데이터, 문서 임베딩 |
| Extraction Jobs | `graph_document_jobs` | 문서별 그래프 추출 상태와 재시도 정보 |
| Graph Entities | `graph_entities` | 의료 엔티티, 유형, 설명, 엔티티 임베딩 |
| Graph Relations | `graph_relationships` | 엔티티 사이의 방향성 의료 관계 |

ERD 원본은 [`database/medicalAI.vuerd`](database/medicalAI.vuerd)에서 확인할 수 있습니다.

---

## 기술 스택

| Category | Technology | 사용 지점 |
| --- | --- | --- |
| UI | Streamlit, Pandas | 멀티페이지 UI, RAG 운영 대시보드, 분석 결과 표, 채팅 |
| API | FastAPI, Uvicorn, Requests | 로컬 GPU 추론 API, RAG 데이터 수집 API, AI API 통신 |
| Medical Imaging | pydicom, NumPy, Pillow | DICOM 로드, pixel normalization, PNG 변환 |
| Vision AI | BiomedCLIP, Grounding DINO, MedSAM | 분류, 탐지, 분할 |
| Generative AI | MedGemma, OpenAI-compatible streaming API | 라우팅, VLM 판독, 그래프 추출, 검색 질의 재작성, 최종 검증 |
| Embedding | `BM-K/KoSimCSE-roberta-multitask` | 문서·엔티티·검색 질의 벡터화 |
| Data | PostgreSQL, pgvector, psycopg pool | 사용자 결과, GraphRAG 벡터 검색, 작업 상태 관리 |
| Data Source | Hugging Face Hub, PyArrow | PubMed BioASQ Parquet 스트리밍·필터링 |
| Auth | PyJWT, Cookie Manager | 1시간 JWT 로그인 세션 |

---

## 프로젝트 구조

```text
MedicalAI/
├── home.py                          # Streamlit 진입점 및 인증 기반 라우팅
├── config.py                        # 모델·API·RAG 설정
├── api/
│   ├── local_gpu_api.py             # 비전 모델·KoSimCSE 로컬 추론 API (:8000)
│   └── get_rag_data_api.py          # PubMed/BioASQ RAG 데이터 API (:8001)
├── database/
│   └── medicalAI.vuerd              # PostgreSQL ERD
├── models/
│   ├── ai_payload.py                # AI 요청 DTO
│   ├── mediinfo.py                  # 분석 결과 DTO
│   ├── member.py                    # 사용자·세션 DTO
│   └── chatDto.py                   # 채팅 DTO
├── modules/
│   ├── dicomdir_processor.py        # DICOM ZIP 탐색 및 시리즈 그룹화
│   ├── image_analysis_pipeline.py   # Classification → Detection → Segmentation
│   ├── ai_processor.py              # Vision/VLM/LLM/RAG API gateway
│   └── db_repository.py             # DB connection pool 및 트랜잭션
├── services/
│   ├── medical_service.py           # MRI 분석·GraphRAG 구축·검증 오케스트레이션
│   ├── rag_service.py               # 엔티티 우선 GraphRAG 검색
│   ├── chat_service.py              # Router 기반 조건부 RAG 채팅
│   └── member_service.py            # JWT 로그인
├── view/
│   ├── login.py
│   ├── lobby.py                     # RAG 파이프라인 운영 대시보드
│   ├── ui_theme.py                  # 공통 Streamlit 테마
│   ├── DICOM_Parsing.py             # 파일 분석
│   └── chat.py                      # 스트리밍 채팅
└── practice/
    ├── gaussian.py                  # Gaussian Blur·Canny 실습
    ├── sample_image/                # 원본·노이즈·블러·엣지 결과 이미지
    └── ...                          # DICOM·Vision·RAG·Router·UI 실험 코드
```

---

## Practice 실습

`practice/`에는 운영 코드에 반영하기 전에 데이터 처리, 모델 연결, 검색 흐름과 UI 동작을 작은 단위로 확인한 실험 코드가 모여 있습니다.

| 실습 영역 | 관련 파일 | 확인한 내용 |
| --- | --- | --- |
| OpenCV 영상 처리 | `gaussian.py`, `sample_image/` | 노이즈 영상에 Gaussian Blur를 적용하고 Canny 임계값에 따른 엣지 검출 결과 비교 |
| DICOM 전처리·백본 | `backbone_practice.py`, `CNN.py`, `ViT.py` | ZIP/DICOM 로드, 시리즈 그룹화·정렬, 픽셀 정규화, CNN·ViT 입력 텐서와 특징 추출 확인 |
| Vision Cascade | `detectaion_practice.py` | Classification → Detection → Segmentation API 요청과 메타데이터 전달 검증 |
| MRI·VLM 연동 | `MRI_Parsing.py`, `run_mri_parsing.py`, `run_mri_parsing_plt.py` | DICOM 파싱, 이미지 변환, 멀티프레임 VLM 요청, Streamlit 분석 화면 흐름 확인 |
| RAG 데이터 처리 | `get_RAG_data.py`, `get_data.py`, `get_data_huggingface.py` | 의료 데이터 다운로드, 어깨 MRI 필터링, 청킹·임베딩, 그래프 추출 프롬프트 실험 |
| Router·인프라 | `router_test.py`, `sentence_transformer.py`, `db_connection_test.py`, `gpu_using_status.py` | 질문 라우팅, 임베딩 출력, DB 조회, CUDA 메모리 사용량 확인 |
| Streamlit UI | `ui_test.py`, `new_lobby.py` | dialog, query parameter, 격리 HTML 컴포넌트와 RAG 관리 화면 시안 검증 |

OpenCV 결과 이미지는 `practice/sample_image/`에 저장되며, 원본·노이즈 이미지와 블러·민감/엄격 임계값의 엣지 결과를 함께 비교할 수 있습니다.

---

## 실행 방법

### 사전 요구 사항

- Python 3.10 이상
- PostgreSQL + [`pgvector`](https://github.com/pgvector/pgvector)
- CUDA 환경 권장
- VLM/LLM을 제공하는 OpenAI-compatible API
- Hugging Face 모델과 데이터셋을 내려받을 수 있는 네트워크

### 1. 설치

```bash
git clone https://github.com/nataehoon/AIProject.git
cd AIProject

python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 2. 환경 변수

루트에 `.env`를 생성합니다.

```dotenv
CONNECTION_STRING=postgresql://<user>:<password>@<host>:<port>/<database>
JWT_SECRET_KEY=<long-random-secret>

# Optional
VISION_API_BASE_URL=http://127.0.0.1:8000
VISION_DEVICE=cuda:0
EMBEDDING_DEVICE=cuda:0
RAG_DATA_API_URL=http://127.0.0.1:8001/v1/get_rag_data
```

VLM/LLM API 주소와 모델 설정은 현재 `config.py`에서 관리합니다. 실제 배포 시에는 엔드포인트도 환경 변수 또는 secret manager로 분리해야 합니다.

### 3. 데이터베이스

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

현재 자동 migration은 포함되어 있지 않습니다. [`database/medicalAI.vuerd`](database/medicalAI.vuerd)와 서비스 쿼리를 기준으로 스키마를 준비하고 임베딩 컬럼은 `vector(768)`로 구성해야 합니다.

### 4. 서버 실행

터미널 1 — Local GPU API:

```bash
uvicorn api.local_gpu_api:app --host 127.0.0.1 --port 8000
```

터미널 2 — RAG Data API:

```bash
uvicorn api.get_rag_data_api:app --host 127.0.0.1 --port 8001
```

터미널 3 — Streamlit:

```bash
streamlit run home.py
```

### 5. 사용 순서

1. 테스트 사용자와 프로필을 DB에 준비하고 로그인합니다.
2. RAG Control Center에서 PubMed 논문을 수집하거나 미처리 문서의 그래프화를 재시도합니다.
3. 진행률과 단계별 로그에서 문서·엔티티·관계 저장 결과를 확인합니다.
4. 파일 분석 화면에서 DICOM ZIP을 업로드합니다.
5. Vision AI, VLM, GraphRAG, LLM 검증 결과가 `mediinfo`에 저장됩니다.
6. 채팅 화면에서 저장된 판독 결과를 바탕으로 후속 질문을 입력합니다.

---

## 구현 상태와 기술적 한계

이 저장소는 완성된 의료기기가 아니라 아키텍처와 모델 연결 가능성을 검증하는 프로토타입입니다.

| 영역 | 현재 상태 | 다음 개선 |
| --- | --- | --- |
| DICOM 분석 | `PixelData`가 있는 MR 중심 | DICOMDIR 경로 통합, CR/CT 등 modality 확장 |
| Vision Cascade | 분류→탐지→분할 연결 | 질환·부위별 label taxonomy와 정량 평가 |
| GPU 관리 | 단일 모델 순차 적재 | warm pool 또는 독립 model worker 성능 비교 |
| GraphRAG 검색 | 엔티티 Top-10 → 연결 논문 Top-5, similarity 0.25 | metadata filter, reranker, 출처 표시, 검색 품질 평가 |
| 그래프 구축 | 문서별 상태·추출/수정 횟수 기록 | 배치 처리 보강, 재검증 경로 완성, 멱등성·복구 전략 |
| 의료 채팅 | 간단 문답 직행 + 의료 질문의 문맥 요약·부위별 DB 조회·GraphRAG 연동 | 대화 영속화, 검사 선택, 장기 문맥 요약 전략 보강 |
| 인증 | JWT + 쿠키 | 비밀번호 해시, 권한 분리, 토큰 폐기 |
| 품질 보증 | 수동 기능 검증 | unit/integration/E2E test와 모델 평가 지표 |

### 프로덕션 전 필수 보완

- DICOM 비식별화, 악성 ZIP 방어, 업로드 크기 제한
- 비밀번호의 Argon2/bcrypt 단방향 해시
- AI·DB endpoint의 환경 변수화와 비밀 정보 관리
- 전송·저장 암호화, 최소 권한, 감사 로그
- 모델별 민감도·특이도·IoU 및 최종 보고서 품질 평가
- 의료진 검토가 포함된 human-in-the-loop workflow

---

## 이 프로젝트에서 보여주는 것

- 생성형 AI 하나에 의존하지 않고 **분류·탐지·분할·생성·검색을 책임별로 조합한 설계**
- 제한된 GPU 자원에서 여러 의료 비전 모델을 운영하기 위한 **명시적 모델 수명주기 관리**
- 문서·작업·엔티티·관계를 분리하고 실패를 추적하는 **상태 기반 GraphRAG 구축 전략**
- 질문 특성에 따라 검색 비용과 문맥을 조절하는 **LLM Router 기반 조건부 RAG**
- UI, 서비스, AI gateway, 추론 서버, 데이터 계층을 나눈 **확장 가능한 모듈 구조**

---

## 의료 데이터 주의사항

> **본 프로젝트는 연구·학습 목적의 소프트웨어이며 의료진의 진단, 치료 또는 임상 의사결정을 대체하지 않습니다.**

환자 식별 정보가 포함될 수 있는 DICOM은 반드시 비식별화된 데이터만 사용해야 합니다. 외부 AI 서버로 영상을 전달하기 전에는 환자 동의, 기관 정책, 적용 법규와 데이터 처리 계약을 확인해야 하며, 모든 모델 결과는 자격을 갖춘 의료진의 검토가 필요합니다.
