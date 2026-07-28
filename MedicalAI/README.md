# MedicalAI

<div align="center">

### DICOM MRI를 구조화된 근거와 함께 해석하는 멀티모달 의료 AI 파이프라인

**DICOM 전처리 · Vision AI Cascade · VLM 판독 · RAG 검증 · 의료 데이터 기반 Chat**

<br />

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.58-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.135-009688?style=flat-square&logo=fastapi&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-2.13-EE4C2C?style=flat-square&logo=pytorch&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL%20%2B%20pgvector-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![License](https://img.shields.io/badge/purpose-research%20prototype-6B7280?style=flat-square)

</div>

> MedicalAI는 DICOM MRI에서 이상 가능성이 있는 슬라이스를 선별하고 병변 후보를 탐지·분할한 뒤, VLM 판독 초안을 의료 Q&A와 논문 기반 RAG로 재검증하는 연구용 프로토타입입니다.

---

## 프로젝트 한눈에 보기

의료 영상 분석에서는 모든 슬라이스를 하나의 생성형 모델에 그대로 전달하는 방식만으로는 **추론 비용**, **병변 위치에 대한 설명력**, **생성 결과의 근거 부족**을 함께 해결하기 어렵습니다.

MedicalAI는 이 문제를 하나의 거대한 모델에 맡기지 않고 역할별 파이프라인으로 분리했습니다.

| 해결하려는 문제 | 설계 선택 | 기대 효과 |
| --- | --- | --- |
| 전체 MRI 볼륨의 높은 추론 비용 | BiomedCLIP으로 의미 있는 슬라이스 우선 선별 | 후속 모델의 입력 범위 축소 |
| 생성형 모델만으로 병변 위치를 특정하기 어려움 | Grounding DINO 탐지 → MedSAM 분할 | 좌표와 마스크를 보조 근거로 제공 |
| 제한된 GPU 메모리 | 요청 단계마다 모델을 하나만 적재하고 즉시 해제 | 단일 GPU에서도 3단계 비전 파이프라인 운용 |
| VLM 판독의 환각 가능성 | 판독문을 검색 질의로 재작성한 뒤 pgvector RAG 수행 | 의료 Q&A·논문과 비교 가능한 검증 문맥 확보 |
| 지식 데이터 갱신 중 서비스 검색 품질 변동 | staging / production 분리와 활성 버전 관리 | 수집 시점과 서비스 반영 시점 분리 |
| 모든 채팅 질문에 동일한 RAG 비용 발생 | Router LLM으로 검색 여부·소스·신체 부위 결정 | 질문 의도에 맞는 조건부 검색 |

### 구현 범위

- DICOM ZIP 업로드 및 `PixelData` 기반 시리즈 그룹화
- MR 슬라이스 정규화 및 PNG 변환
- BiomedCLIP 기반 zero-shot 슬라이스 분류
- Grounding DINO 기반 병변 후보 bounding box 탐지
- MedSAM 기반 관심 영역 segmentation mask 생성
- 원본 영상·마스크·구조화 메타데이터를 결합한 VLM 판독
- KoSimCSE 임베딩과 PostgreSQL `pgvector` 기반 의료 지식 검색
- RAG 문맥을 이용한 LLM 최종 보고서 검증
- 사용자별 분석 결과 저장 및 의료 데이터 기반 후속 채팅
- JWT·쿠키 기반 로그인과 Streamlit 멀티페이지 UI

---

## System Architecture

```mermaid
flowchart LR
    User["사용자"] --> UI["Streamlit UI"]

    subgraph APP["Application"]
        UI --> Auth["Member Service"]
        UI --> Medical["Medical Service"]
        UI --> Chat["Chat Service"]
        Medical --> DICOM["DICOM Processor"]
        Medical --> VisionClient["Vision API Client"]
        Medical --> AIClient["VLM / LLM Client"]
        Medical --> RAG["RAG Service"]
        Chat --> Router["Router LLM"]
        Chat --> RAG
        Chat --> AIClient
    end

    subgraph VISION["Local Vision Inference API · FastAPI"]
        VisionClient --> CLIP["BiomedCLIP<br/>Slice Classification"]
        CLIP --> DINO["Grounding DINO<br/>Object Detection"]
        DINO --> SAM["MedSAM<br/>Segmentation"]
    end

    subgraph KNOWLEDGE["Knowledge & Persistence"]
        RAG --> Embed["KoSimCSE<br/>768-d Embedding"]
        Embed <--> PG[("PostgreSQL<br/>pgvector")]
        Auth <--> PG
        Medical <--> PG
        Chat <--> PG
        HF["Hugging Face<br/>MedQuAD + Papers"] --> Stage["Staging Versions"]
        Stage --> Prod["Active Production Version"]
        Prod --> PG
    end

    SAM --> AIClient
    AIClient --> ModelAPI["OpenAI-compatible<br/>MedGemma API"]
```

### 계층별 책임

| Layer | 주요 모듈 | 책임 |
| --- | --- | --- |
| Presentation | `home.py`, `view/` | 로그인, 페이지 라우팅, 파일 업로드, 진행 상태, 채팅 스트리밍 |
| Application Service | `services/` | 분석 유스케이스 조정, RAG 검색, 채팅 라우팅, 인증 |
| Medical Image Processing | `modules/dicomdir_processor.py`, `modules/image_analysis_pipeline.py` | DICOM 로드, 시리즈 그룹화, 영상 정규화, 비전 단계 연결 |
| AI Gateway | `modules/ai_processor.py` | Vision API, Router LLM, VLM, LLM 요청 규격 통합 |
| Vision Inference | `modules/local_vision_api.py` | BiomedCLIP·Grounding DINO·MedSAM 추론 및 GPU 수명주기 관리 |
| Persistence | `modules/db_repository.py` | PostgreSQL connection pool, 쿼리, 트랜잭션 |
| Domain Model | `models/` | 사용자, 분석 결과, 버전, AI payload DTO |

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
    participant RAG as pgvector RAG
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
    RAG-->>Service: 관련 Q&A + 논문 Top-k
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

### 4. RAG 기반 보고서 검증

VLM 초안을 그대로 검색하지 않고 LLM이 임상적으로 중요한 소견만 남긴 검색 문장으로 먼저 재작성합니다. 검색 문장은 KoSimCSE로 정규화된 768차원 벡터가 되고, 활성 production 버전 안에서 코사인 유사도를 계산합니다.

```sql
1 - (embedding <=> query_vector) >= 0.75
ORDER BY embedding <=> query_vector
LIMIT 3
```

Q&A와 논문에서 각각 최대 3건을 가져오며, 검증 LLM에는 검색 문맥이 해부학적 부위나 병리와 맞지 않으면 폐기하도록 지시합니다. 즉, RAG를 판독 결과를 무조건 덮어쓰는 정답지가 아니라 **불일치와 과도한 추론을 점검하는 검증 레이어**로 사용합니다.

---

## 핵심 파이프라인 2 — Router 기반 의료 채팅

```mermaid
flowchart TD
    Q["사용자 질문 + 최근 문맥"] --> Router["Router LLM"]
    Router --> Decision{"Retrieval required?"}
    Decision -->|No| Direct["Direct answer"]
    Decision -->|Yes| Source{"Source routing"}
    Source --> QA["Medical Q&A"]
    Source --> Paper["Medical Papers"]
    Source --> Both["Q&A + Papers"]
    Router --> Part["Body-part routing"]
    Part --> Report["사용자별 저장 판독문"]
    QA --> Context["Prompt Context"]
    Paper --> Context
    Both --> Context
    Report --> Context
    Direct --> LLM["Medical LLM"]
    Context --> LLM
    LLM --> Stream["Streamlit streaming response"]
```

Router는 질문마다 다음 정보를 JSON으로 반환합니다.

| 필드 | 사용 목적 |
| --- | --- |
| `context_relation` | 이전 대화의 연속 질문인지 새 주제인지 구분 |
| `retrieval_required` | 외부 의료 지식 검색 필요 여부 |
| `sources` | `qa`, `paper` 또는 두 저장소 선택 |
| `body_part` | 사용자 판독 기록 중 관련 부위만 선택 |
| `reasoning_level` | 질문 복잡도 표현 |
| `route` | direct / Q&A / paper / hybrid 실행 경로 결정 |

검색이 필요한 경우에만 임베딩과 pgvector 조회를 수행하고, 특정 신체 부위가 식별되면 해당 사용자의 저장된 판독 결과를 함께 문맥에 추가합니다.

---

## RAG 데이터 아키텍처

```mermaid
flowchart LR
    MQ["MedQuAD"] --> Clean["Q&A 결합"]
    MP["Medical Papers"] --> Chunk["Abstract 1,000자 청킹"]
    Clean --> Embed["KoSimCSE Embedding"]
    Chunk --> Embed
    Embed --> Stage[("Staging<br/>날짜별 버전")]
    Stage --> FIFO["최근 3개 버전 유지"]
    FIFO --> Select["관리자 버전 선택"]
    Select --> Prod[("Production")]
    Prod --> Active["active = true"]
    Active --> Search["서비스 검색"]
```

학습·수집 데이터의 변경과 실제 검색 트래픽을 분리하기 위해 staging과 production을 나눴습니다.

- Hugging Face 원천 데이터는 날짜를 버전 키로 staging 테이블에 저장합니다.
- staging에는 최근 3개 버전만 유지합니다.
- 관리 화면에서 선택한 버전만 production으로 승격합니다.
- 검색 쿼리는 `prod_version_info.active = true`인 버전만 참조합니다.

### 주요 테이블

| 영역 | 테이블 | 역할 |
| --- | --- | --- |
| Account | `member`, `member_profile` | 로그인 계정과 사용자 프로필 |
| Medical Record | `mediinfo` | 사용자별 파일명, modality, 부위, 최종 보고서 |
| RAG Staging | `medical_qa_knowledge_staging`, `medical_paper_chunks_staging` | 날짜별 수집·임베딩 결과 |
| Version Control | `prod_version_info` | production 버전과 활성 상태 |
| RAG Production | `medical_qa_knowledge_prod`, `medical_paper_chunks_prod` | 온라인 검색 대상 |

ERD 원본은 [`database/medicalAI.vuerd`](database/medicalAI.vuerd)에서 확인할 수 있습니다.

---

## 기술 스택

| Category | Technology | 사용 지점 |
| --- | --- | --- |
| UI | Streamlit, Pandas | 멀티페이지 UI, 진행 상태, 분석 결과 표, 채팅 |
| API | FastAPI, Uvicorn, Requests | 로컬 비전 추론 서버와 AI API 통신 |
| Medical Imaging | pydicom, NumPy, Pillow | DICOM 로드, pixel normalization, PNG 변환 |
| Vision AI | BiomedCLIP, Grounding DINO, MedSAM | 분류, 탐지, 분할 |
| Generative AI | MedGemma, OpenAI-compatible streaming API | 라우팅, VLM 판독, 검색 질의 재작성, 최종 검증 |
| Embedding | `BM-K/KoSimCSE-roberta-multitask` | 768차원 한국어 문장 임베딩 |
| Data | PostgreSQL, pgvector, psycopg pool | 사용자 결과, RAG 벡터 검색, 버전 관리 |
| Data Source | Hugging Face Datasets | MedQuAD, Medical Papers 수집 |
| Auth | PyJWT, Cookie Manager | 1시간 JWT 로그인 세션 |

---

## 프로젝트 구조

```text
MedicalAI/
├── home.py                          # Streamlit 진입점 및 인증 기반 라우팅
├── config.py                        # 모델·API·RAG 설정
├── database/
│   └── medicalAI.vuerd              # PostgreSQL ERD
├── models/
│   ├── ai_payload.py                # AI 요청 DTO
│   ├── mediinfo.py                  # 분석 결과·RAG 버전 DTO
│   ├── member.py                    # 사용자·세션 DTO
│   └── chatDto.py                   # 채팅 DTO
├── modules/
│   ├── dicomdir_processor.py        # DICOM ZIP 탐색 및 시리즈 그룹화
│   ├── image_analysis_pipeline.py   # Classification → Detection → Segmentation
│   ├── local_vision_api.py          # FastAPI 기반 GPU 비전 추론 서버
│   ├── ai_processor.py              # Vision/VLM/LLM API gateway
│   ├── sentence_transformer.py      # KoSimCSE 임베딩
│   └── db_repository.py             # DB connection pool 및 트랜잭션
├── services/
│   ├── medical_service.py           # MRI 분석·검증·저장 오케스트레이션
│   ├── rag_service.py               # pgvector 유사도 검색
│   ├── chat_service.py              # Router 기반 조건부 RAG 채팅
│   └── member_service.py            # JWT 로그인
├── view/
│   ├── login.py
│   ├── lobby.py                     # RAG 동기화·버전 승격
│   ├── DICOM_Parsing.py             # 파일 분석
│   └── chat.py                      # 스트리밍 채팅
└── practice/                        # 모델·UI 검증용 실험 코드
```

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
```

VLM/LLM API 주소와 모델 설정은 현재 `config.py`에서 관리합니다. 실제 배포 시에는 엔드포인트도 환경 변수 또는 secret manager로 분리해야 합니다.

### 3. 데이터베이스

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

현재 자동 migration은 포함되어 있지 않습니다. [`database/medicalAI.vuerd`](database/medicalAI.vuerd)와 서비스 쿼리를 기준으로 스키마를 준비하고 임베딩 컬럼은 `vector(768)`로 구성해야 합니다.

### 4. 서버 실행

터미널 1 — Vision API:

```bash
uvicorn modules.local_vision_api:app --host 127.0.0.1 --port 8000
```

터미널 2 — Streamlit:

```bash
streamlit run home.py
```

### 5. 사용 순서

1. 테스트 사용자와 프로필을 DB에 준비하고 로그인합니다.
2. 대시보드에서 의료 Q&A와 논문 데이터를 동기화합니다.
3. staging 버전 하나를 production 활성 버전으로 승격합니다.
4. 파일 분석 화면에서 DICOM ZIP을 업로드합니다.
5. Vision AI, VLM, RAG, LLM 검증 결과가 `mediinfo`에 저장됩니다.
6. 채팅 화면에서 저장된 판독 결과를 바탕으로 후속 질문을 입력합니다.

---

## 구현 상태와 기술적 한계

이 저장소는 완성된 의료기기가 아니라 아키텍처와 모델 연결 가능성을 검증하는 프로토타입입니다.

| 영역 | 현재 상태 | 다음 개선 |
| --- | --- | --- |
| DICOM 분석 | `PixelData`가 있는 MR 중심 | DICOMDIR 경로 통합, CR/CT 등 modality 확장 |
| Vision Cascade | 분류→탐지→분할 연결 | 질환·부위별 label taxonomy와 정량 평가 |
| GPU 관리 | 단일 모델 순차 적재 | warm pool 또는 독립 model worker 성능 비교 |
| RAG | source별 Top-3, similarity 0.75 | metadata filter, reranker, 출처 표시 |
| 데이터 버전 | staging 최근 3개 + active production | migration, idempotent promotion, rollback |
| 의료 채팅 | Router와 사용자 판독문·RAG 연동 | 대화 영속화, 검사 선택, 요약 로직 보강 |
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
- 데이터 수집과 온라인 검색을 분리한 **RAG staging / production 버전 전략**
- 질문 특성에 따라 검색 비용과 문맥을 조절하는 **LLM Router 기반 조건부 RAG**
- UI, 서비스, AI gateway, 추론 서버, 데이터 계층을 나눈 **확장 가능한 모듈 구조**

---

## 의료 데이터 주의사항

> **본 프로젝트는 연구·학습 목적의 소프트웨어이며 의료진의 진단, 치료 또는 임상 의사결정을 대체하지 않습니다.**

환자 식별 정보가 포함될 수 있는 DICOM은 반드시 비식별화된 데이터만 사용해야 합니다. 외부 AI 서버로 영상을 전달하기 전에는 환자 동의, 기관 정책, 적용 법규와 데이터 처리 계약을 확인해야 하며, 모든 모델 결과는 자격을 갖춘 의료진의 검토가 필요합니다.
