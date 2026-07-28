# EDMS

<div align="center">

### 로컬 문서를 구조화된 지식으로 전환하는 온프레미스 RAG 기반 EDMS

**Document OCR · Background Processing · Vector Indexing · RAG Chat · Real-time Progress**

<br />

![.NET](https://img.shields.io/badge/.NET-8.0-512BD4?style=flat-square&logo=dotnet&logoColor=white)
![Blazor](https://img.shields.io/badge/Blazor-Interactive%20Server-512BD4?style=flat-square&logo=blazor&logoColor=white)
![Semantic Kernel](https://img.shields.io/badge/Semantic%20Kernel-1.69-5E5CE6?style=flat-square&logo=microsoft&logoColor=white)
![MySQL](https://img.shields.io/badge/MySQL-8.0-4479A1?style=flat-square&logo=mysql&logoColor=white)
![Qdrant](https://img.shields.io/badge/Qdrant-Vector%20DB-DC244C?style=flat-square)
![Purpose](https://img.shields.io/badge/purpose-portfolio%20prototype-6B7280?style=flat-square)

</div>

> EDMS는 PDF·이미지 문서를 로컬 Vision LLM으로 구조화하고, 원문과 벡터를 함께 저장한 뒤 파일명과 페이지 근거를 제시하며 답변하는 지능형 문서 관리 프로토타입입니다.

---

## 프로젝트 한눈에 보기

사내 문서 검색에서는 **스캔 문서의 비정형성**, **긴 AI 처리 시간**, **키워드 검색의 한계**, **생성 답변의 근거 부족**을 함께 해결해야 합니다.

사내 문서처럼 외부 AI 서비스로 전송하기 어려운 자료를 로컬 환경에서 수집·검색·질의응답할 수 있도록 구성하는 것도 중요한 목표였습니다.

EDMS는 이 문제를 하나의 모델이나 저장소에 맡기지 않고, OCR·비동기 처리·관계형 저장·벡터 검색·답변 생성을 역할별 파이프라인으로 분리했습니다.

| 해결하려는 문제 | 설계 선택 | 기대 효과 |
| --- | --- | --- |
| 스캔 PDF와 이미지의 비정형 데이터 | Vision LLM 기반 페이지별 OCR | 표와 본문을 검색 가능한 Markdown 텍스트로 구조화 |
| 대용량 문서 처리로 인한 긴 HTTP 요청 | 인메모리 작업 큐와 Hosted Service | 업로드 응답과 장기 실행 AI 작업 분리 |
| 페이지가 많은 문서의 OCR 지연 | `SemaphoreSlim` 기반 최대 4페이지 병렬 처리 | GPU 부하를 제한하면서 문서 처리 시간 단축 |
| 키워드만으로 찾기 어려운 유사 문맥 | 800자 청킹·100자 overlap·Qdrant 검색 | 문장 표현이 달라도 의미적으로 관련된 근거 탐색 |
| 생성형 답변의 환각과 출처 부족 | Top-10 검색 문맥과 출처 강제 RAG 프롬프트 | 파일명과 페이지를 포함한 검증 가능한 답변 |
| 긴 처리 과정의 사용자 가시성 부족 | SignalR 진행률과 HTTP 답변 스트리밍 | OCR·저장 상태와 생성 답변을 실시간 표시 |
| 원문·관계·벡터의 서로 다른 저장 요구 | MySQL·Qdrant·File System 역할 분리 | 데이터 특성에 맞는 polyglot persistence |

### 구현 범위

- PDF, JPG, JPEG, PNG 업로드와 파일 탐색
- PDF 페이지별 PNG 변환과 일반/고사양 Vision 모델 선택
- 페이지 OCR 원문, 문서 요약, 태그 자동 생성
- 문장 경계를 고려한 청킹과 임베딩 일괄 생성
- Qdrant Cosine similarity 기반 Top-10 의미 검색
- 검색 근거·파일명·페이지를 포함한 RAG 답변
- HTTP response streaming 기반 실시간 채팅
- SignalR 기반 변환·OCR·저장 진행률 표시
- PDF.js 썸네일, Telerik PDF Viewer 미리보기, 원문 다운로드
- MySQL 기반 문서·페이지·채팅방·메시지 영속화
- JSON 데이터를 XLSX로 생성하는 Semantic Kernel 플러그인 기반 코드

---

## System Architecture

```mermaid
flowchart LR
    subgraph Client["Presentation Layer"]
        UI["Blazor Interactive Server"]
        Admin["문서 관리 / 업로드"]
        Chat["RAG 채팅"]
        Library["문서 라이브러리"]
    end

    subgraph Application["Application Layer"]
        API["ASP.NET Core Controllers"]
        Queue["BackgroundQueue"]
        Worker["QueuedBackgroundService"]
        SignalR["FileProgressingHub"]
        SK["Semantic Kernel"]
    end

    subgraph AI["Local AI Layer"]
        General["General LLM<br/>gpt-oss:20b"]
        Vision["Vision LLM<br/>qwen3-vl 8b / 32b"]
        Embed["Embedding Model<br/>qwen3-embedding:0.6b"]
    end

    subgraph Data["Data Layer"]
        MySQL[("MySQL<br/>문서·페이지·채팅")]
        Qdrant[("Qdrant<br/>문서 청크 벡터")]
        Files[("File System<br/>원본 파일")]
    end

    UI --> Admin
    UI --> Chat
    UI --> Library
    Admin --> API
    Chat --> API
    Library --> API

    API --> Queue
    Queue --> Worker
    Worker --> SK
    SK --> General
    SK --> Vision
    SK --> Embed

    API --> MySQL
    API --> Qdrant
    Worker --> MySQL
    Worker --> Files
    SK --> Qdrant
    Worker --> SignalR
    SignalR --> Admin
```

### 계층별 책임

| 계층 | 주요 구성 요소 | 책임 |
| --- | --- | --- |
| Presentation | `Pages/*.razor`, `App.razor` | 채팅, 라이브러리, 관리자 화면과 사용자 상호작용 |
| API | `Controller/*Controller.cs`, `LLMConnector.cs` | 업로드·조회·채팅 API 제공 및 요청 검증 |
| Application | `BackGroundServices/*`, `Service/*` | 비동기 문서 처리 오케스트레이션과 업무 로직 |
| AI Integration | `SemanticKernelService`, `OllamaVLService` | 용도별 모델 등록, OCR·요약·임베딩·답변 생성 |
| Persistence | `MyDbContext`, `DapperConnector` | EF Core 기반 쓰기/스키마 관리와 Dapper 기반 조회 |
| Realtime | `FileProgressingHub` | 업로드 처리 상태를 SignalR 클라이언트에 전파 |
| Client Integration | `pdfPreview.js` | PDF.js를 이용한 썸네일 렌더링과 페이지 이동 |

---

## 핵심 설계

### 1. 요청 처리와 장기 실행 작업 분리

OCR과 임베딩은 파일 크기와 모델 상태에 따라 오래 걸릴 수 있습니다. 업로드 API가 모든 작업을 동기적으로 기다리지 않도록 `BackgroundQueue`에 작업을 넣고 즉시 응답한 뒤, `QueuedBackgroundService`가 별도 DI Scope에서 처리합니다.

```text
HTTP Upload
   └─ BackgroundTask 생성
       └─ ConcurrentQueue 적재
           └─ HostedService가 작업을 순차적으로 dequeue
               └─ Scoped BackgroundProcessorService 실행
```

- `ConcurrentQueue`로 다중 요청 환경에서 안전하게 enqueue/dequeue
- `Type + TaskId` 조합으로 대기 중인 중복 작업 방지
- Hosted Service가 큐를 지속적으로 확인하고, 종료 시 남은 작업 처리를 시도
- 문서 한 건의 페이지 OCR은 `SemaphoreSlim(4, 4)`로 동시성을 4개로 제한

이 구조는 웹 요청의 응답성과 AI 작업 처리량을 분리하면서도, 단일 애플리케이션 안에서 이해하기 쉬운 비동기 파이프라인을 구성하려는 선택입니다.

### 2. 관계형 데이터와 벡터 데이터의 역할 분리

문서의 메타데이터·페이지 원문·대화 이력은 관계와 정합성이 중요하므로 MySQL에 저장하고, 의미 기반 검색이 필요한 문서 청크는 Qdrant에 저장합니다.

| 저장소 | 저장 데이터 | 선택 이유 |
| --- | --- | --- |
| MySQL | 문서 메타데이터, 페이지 OCR 원문, 채팅방, 메시지 | 관계, 인덱스, Cascade delete, 영속적 이력 관리 |
| Qdrant | 임베딩 벡터와 문서/페이지/청크 payload | Cosine 기반 유사도 검색과 Top-K 조회 |
| File System | 업로드한 원본 PDF·이미지 | 원문 미리보기와 다운로드 |
| Memory | 작업 큐, 진행 상태, 활성 채팅 문맥 | 빠른 상태 공유와 스트리밍 세션 유지 |

데이터 접근도 용도에 따라 나누었습니다.

- **EF Core**: 엔티티 매핑, 마이그레이션, 문서와 페이지의 일괄 저장
- **Dapper**: 문서 목록·태그·채팅 이력의 단순 조회 및 삽입

### 3. 모델별 책임 분리

하나의 모델에 모든 역할을 맡기지 않고 Semantic Kernel의 `serviceId`를 이용해 작업별 모델을 분리했습니다.

| Service ID | 모델 | 역할 |
| --- | --- | --- |
| `GeneralChat` | `gpt-oss:20b` | RAG 답변, 문서 요약·태그, 채팅방 제목 |
| `LowImageChat` | `qwen3-vl:8b` | 일반 OCR |
| `HighImageChat` | `qwen3-vl:32b-ocr2` | 고품질 OCR |
| `Embadding` | `qwen3-embedding:0.6b` | 문서 청크와 질문 임베딩 |
| `CoderChat` | `qwen3-coder:30b` | 코드 작업용 서비스로 등록 |

관리자 화면의 고사양 VLM 토글로 OCR 모델을 선택할 수 있습니다. 모델 서버는 Ollama의 OpenAI 호환 엔드포인트를 사용하므로 애플리케이션과 추론 환경을 분리할 수 있습니다.

---

## 핵심 파이프라인 1 — 문서 수집 및 색인

```mermaid
sequenceDiagram
    autonumber
    actor User as 관리자
    participant UI as Admin.razor
    participant Upload as FileUploadController
    participant Queue as BackgroundQueue
    participant Worker as BackgroundProcessor
    participant OCR as Vision LLM
    participant DB as MySQL
    participant Embed as Embedding Model
    participant Vector as Qdrant
    participant Hub as SignalR Hub

    User->>UI: PDF 또는 이미지 업로드
    UI->>Upload: multipart/form-data
    Upload->>Queue: 파일 bytes + 메타데이터 enqueue
    Upload-->>UI: 접수 결과 즉시 반환
    Queue->>Worker: 작업 dequeue

    alt PDF
        Worker->>Worker: 페이지별 PNG 변환
        Worker-->>Hub: 변환 진행률 전송
    else 이미지
        Worker->>Worker: 단일 페이지로 구성
    end

    par 최대 4페이지 병렬 처리
        Worker->>OCR: 페이지 이미지 OCR 요청
        OCR-->>Worker: Markdown 텍스트
    and 실시간 상태 갱신
        Worker-->>Hub: OCR 진행률 전송
        Hub-->>UI: ProgressInfo 이벤트
    end

    Worker->>Worker: 페이지별 800자 청킹<br/>100자 overlap
    Worker->>OCR: 전체 문서 요약·태그 생성
    Worker->>DB: 문서 메타 + 페이지 원문 저장
    Worker->>Embed: 청크 일괄 임베딩
    Embed-->>Worker: 벡터 목록
    Worker->>Vector: 벡터 + payload upsert
    Worker->>Worker: 원본 파일 저장
    Worker-->>Hub: 저장 완료
    Hub-->>UI: 최종 상태 반영
```

### 처리 단계 상세

1. `FileUploadController`가 파일을 메모리로 읽고 확장자를 PDF, 이미지, Excel로 분류합니다.
2. 파일 bytes, 저장 경로, OCR 품질 옵션, 업로드 UI 식별자를 `BackgroundTask`에 담습니다.
3. PDF는 페이지마다 PNG로 변환합니다.
   - `ScaleFactor = 2.0`
   - `Quality = 80`
4. 각 페이지를 Base64로 인코딩하고 `/api/OCR`에 전달합니다.
5. OCR 결과는 페이지 원문 엔티티로 만들고, 문장 경계를 우선해 최대 800자 단위로 분할합니다.
6. 인접 청크 간 문맥 단절을 줄이기 위해 100자를 중첩합니다.
7. 모든 페이지의 텍스트를 합쳐 문서 요약과 태그를 생성합니다.
8. MySQL에 문서와 페이지를 저장한 뒤 청크를 일괄 임베딩합니다.
9. Qdrant `DocFileInfo` 컬렉션이 없으면 임베딩 차원에 맞춰 자동 생성합니다.
10. 각 벡터에 `UID`, `Title`, `PageNum`, `ChunkIndex`, `ChunkText`를 payload로 저장합니다.
11. 원본 파일을 `wwwroot/uploads`에 보관하고 완료 상태를 전송합니다.

---

## 핵심 파이프라인 2 — RAG 질의응답

```mermaid
sequenceDiagram
    autonumber
    actor User as 사용자
    participant UI as Chat.razor
    participant API as LLMConnector
    participant Embed as Embedding Model
    participant Vector as Qdrant
    participant LLM as General LLM
    participant DB as MySQL

    User->>UI: 질문 입력
    UI->>API: POST /api/Chat
    API->>Embed: 질문 임베딩
    Embed-->>API: query vector
    API->>Vector: Top 10 검색<br/>score >= 0.5
    Vector-->>API: 관련 청크 + payload

    alt 검색 결과 없음
        API-->>UI: 관련 문서 없음 안내
    else 검색 결과 있음
        API->>API: 파일명·페이지·유사도·본문으로 context 구성
        API->>LLM: 대화 이력 + context + 질문
        loop 응답 생성 중
            LLM-->>API: text chunk
            API-->>UI: HTTP stream flush
        end
        UI->>DB: 사용자 질문과 최종 답변 저장
    end
```

### 검색 및 답변 정책

- Qdrant 컬렉션: `DocFileInfo`
- 검색 거리: Cosine
- 검색 개수: 최대 10개
- 최소 유사도: `0.5`
- 생성 온도: `0`
- 컨텍스트 크기: `16,384`
- 답변 프롬프트 정책:
  - 검색된 여러 문서를 종합
  - 파일명과 페이지 번호 명시
  - 직접적인 근거가 없으면 그 사실을 안내
  - 높은 유사도의 문서를 우선 활용

채팅방별 `ChatHistory`를 메모리에 유지하여 연속 질문의 문맥을 보존하고, 최종 사용자/AI 메시지는 MySQL에 저장합니다.

---

## 데이터 아키텍처

```mermaid
erDiagram
    DOC_FILE_INFO ||--o{ DOC_FILE_PAGE : contains
    CHAT_ROOM ||--o{ CHATTING : contains

    DOC_FILE_INFO {
        string IDX PK
        string UID UK
        string FileName
        string Title
        text MainText
        int FileSize
        string Registrant
        text FilePath
        text Tags
        datetime CreateAt
        datetime UpdateAt
    }

    DOC_FILE_PAGE {
        string IDX PK
        string UID UK
        int PageNum
        text Content
        string Link_Doc FK
        datetime CreateAt
        datetime UpdateAt
    }

    CHAT_ROOM {
        string IDX PK
        string UID UK
        string UserId
        text Title
    }

    CHATTING {
        string IDX PK
        string UID
        bool IsUser
        text Content
        datetime CreateAt
        string Link_RoomId FK
    }
```

- 문서 삭제 시 연결된 페이지는 Cascade 삭제됩니다.
- 채팅방 삭제 시 연결된 메시지는 Cascade 삭제됩니다.
- 한글과 다국어 문서를 위해 `utf8mb4_general_ci` collation을 사용합니다.
- 문서 제목, 사용자 ID, 각 외래 키에는 조회용 인덱스가 있습니다.

### Qdrant payload

```json
{
  "UID": "페이지 고유 식별자",
  "Title": "원본 파일명",
  "PageNum": 3,
  "ChunkIndex": 1,
  "ChunkText": "OCR 후 분할된 문서 내용"
}
```

Qdrant 검색 결과만으로도 답변 근거와 출처를 구성할 수 있도록 필요한 메타데이터를 벡터 payload에 함께 저장합니다.

---

## 화면 구성

| 경로 | 화면 | 설명 |
| --- | --- | --- |
| `/` | 로그인 | 데모 진입 화면 |
| `/main` | 메인 Shell | 사이드바에서 채팅·라이브러리·관리자 화면 전환 |
| `/chat` | AI Assistant | 채팅방별 문서 기반 질의응답과 스트리밍 출력 |
| `/library` | 문서 라이브러리 | 문서 요약·태그 검색, PDF 썸네일·미리보기·다운로드 |
| `/admin` | 문서 관리 | 파일 탐색, 업로드, OCR 모델 선택, 처리 상태 확인 |

PDF 라이브러리는 두 가지 렌더링 방식을 사용합니다.

- **PDF.js**: 목록 카드의 가벼운 페이지 썸네일과 이전/다음 페이지 이동
- **Telerik PDF Viewer**: 검색, 확대/축소, 다운로드를 포함한 전체 문서 미리보기

---

## API

모든 Controller는 `[Route("api/[action]")]` 규칙을 사용합니다.

### 문서 및 파일

| Method | Endpoint | 역할 |
| --- | --- | --- |
| `POST` | `/api/FileUpload` | 파일을 접수하고 백그라운드 작업 생성 |
| `POST` | `/api/FileSave` | 처리가 끝난 원본 파일 저장 |
| `POST` | `/api/GetFileList` | 지정 경로의 파일 트리 조회 |
| `POST` | `/api/GetDocList` | 등록된 문서 목록 조회 |
| `POST` | `/api/GetTagList` | 기존 문서 태그 조회 |

### AI

| Method | Endpoint | 역할 |
| --- | --- | --- |
| `POST` | `/api/OCR` | 페이지 이미지에서 Markdown 텍스트 추출 |
| `POST` | `/api/Summary` | 문서 요약과 태그를 JSON으로 생성 |
| `POST` | `/api/Embedding` | 청크 임베딩 후 Qdrant에 upsert |
| `POST` | `/api/Chat` | RAG 검색 후 답변 스트리밍 |
| `POST` | `/api/GetChatRoomName` | 첫 질문을 바탕으로 채팅방 제목 생성 |

### 채팅 영속화

| Method | Endpoint | 역할 |
| --- | --- | --- |
| `POST` | `/api/GetChatRoomList` | 사용자별 채팅방 조회 |
| `POST` | `/api/GetChattingList` | 채팅방 메시지 조회 |
| `POST` | `/api/CreateChatRoom` | 채팅방 생성 |
| `POST` | `/api/CreateChatting` | 사용자/AI 메시지 저장 |

### SignalR

| Hub / Event | 역할 |
| --- | --- |
| `/fileProcessingHub` | 파일 처리 진행률 연결 |
| `JoinGroup` | `progressInfo` 그룹 참여 및 현재 상태 수신 |
| `ProgressInfo` | 파일별 변환·OCR·저장 상태 전달 |
| `OutGroup` | 진행률 그룹에서 나가기 |

---

## 기술 스택

| Category | Technology | 사용 지점 |
| --- | --- | --- |
| UI | Blazor Interactive Server, Telerik UI for Blazor 12.3.0, Bootstrap | 채팅·라이브러리·관리자 UI와 서버 렌더링 |
| API / Realtime | ASP.NET Core, SignalR, HTTP response streaming | REST API, 파일 처리 진행률, 답변 스트리밍 |
| Application | Hosted Service, `ConcurrentQueue`, `SemaphoreSlim` | 장기 실행 작업 분리와 OCR 병렬도 제어 |
| AI Orchestration | Semantic Kernel 1.69.0, Ollama OpenAI-compatible API | 모델별 서비스 라우팅과 프롬프트 실행 |
| Generative AI | `gpt-oss:20b`, `qwen3-vl:8b`, `qwen3-vl:32b-ocr2` | RAG 답변, 요약·태그, 일반·고품질 OCR |
| Embedding / Search | `qwen3-embedding:0.6b`, Qdrant.Client 1.16.1 | 문서 청크·질문 임베딩과 Cosine 검색 |
| Relational Data | MySQL, Pomelo EF Core 8.0.23, Dapper 2.1.66 | 문서·페이지·채팅 관계와 이력 저장 |
| Document Processing | Telerik Document Processing, Skia, PDF.js, ClosedXML | PDF 이미지화·미리보기·Excel 생성 |
| Rendering / Content | Markdig, JavaScript interop | Markdown 답변 렌더링과 파일·PDF 브라우저 연동 |

---

## 프로젝트 구조

```text
EDMS/
├── Components/
│   ├── BackGroundServices/
│   │   ├── BackgroundQueue.cs             # 인메모리 작업 큐
│   │   ├── QueuedBackgroundService.cs     # 큐 소비 Hosted Service
│   │   └── BackgroundProcessorService.cs  # OCR·요약·저장·임베딩 오케스트레이션
│   ├── Controller/
│   │   ├── FileUploadController.cs        # 업로드 접수와 원본 저장
│   │   ├── FileManageController.cs        # 파일 트리 조회
│   │   ├── DocFileController.cs           # 문서·태그 조회
│   │   ├── ChatController.cs              # 채팅 이력 CRUD
│   │   └── LLMConnector.cs                # OCR·요약·임베딩·RAG API
│   ├── Database/
│   │   ├── MyDbContext.cs                 # EF Core 모델과 관계 설정
│   │   └── DapperConnector.cs             # MySQL connection factory
│   ├── Extensions/
│   │   ├── SemanticKernelService.cs       # AI 모델과 플러그인 등록
│   │   └── OllamaVLService.cs             # Ollama native API adapter
│   ├── Hubs/
│   │   └── FileProgressingHub.cs          # 실시간 진행률 Hub
│   ├── Models/
│   │   ├── DTO/                           # API·파이프라인 전송 모델
│   │   └── Entity/                        # 문서·페이지·채팅 엔티티
│   ├── Pages/
│   │   ├── Admin.razor                    # 문서 업로드·처리 상태
│   │   ├── Chat.razor                     # 스트리밍 RAG 채팅
│   │   ├── Library.razor                  # 문서 검색·미리보기
│   │   └── Main.razor                     # 메인 화면과 내비게이션
│   ├── Plugins/
│   │   └── ExcelPlugin.cs                 # JSON → XLSX 생성 도구
│   └── Service/                           # 문서·채팅 데이터 서비스
├── Migrations/                            # MySQL 초기 스키마
├── wwwroot/
│   ├── js/pdfPreview.js                   # PDF.js interop
│   ├── images/                            # UI 리소스
│   └── uploads/                           # 실행 중 생성되는 원본 저장 경로
├── Program.cs                             # DI와 HTTP pipeline 구성
├── appsettings.json                       # 비밀값을 제외한 설정 스키마
└── EDMS.csproj
```

---

## 실행 방법

### 사전 요구 사항

- .NET 8 SDK
- MySQL 8 호환 서버
- Qdrant
- Ollama와 코드에 설정된 모델 태그
- Telerik UI for Blazor / Document Processing 패키지에 접근 가능한 NuGet 자격 증명 및 라이선스

현재 애플리케이션은 `gpt-oss:20b`, `qwen3-vl:8b`, `qwen3-vl:32b-ocr2`, `qwen3-embedding:0.6b` 태그를 기대합니다. Ollama registry 또는 사내 Modelfile로 같은 태그를 준비하거나, 보유한 모델명에 맞춰 `SemanticKernelService.cs`의 `modelId`를 변경합니다. `qwen3-coder:30b`는 서비스로 등록되어 있지만 현재 핵심 문서 처리 흐름에서는 호출하지 않습니다.

### 1. 설치

```bash
git clone https://github.com/nataehoon/AIProject.git
cd AIProject/EDMS/EDMS
dotnet restore
```

### 2. 환경 변수 설정

저장소의 `appsettings.json`에는 비밀값이 들어 있지 않습니다. 로컬 환경에 맞춰 아래 값을 환경 변수나 User Secrets로 주입합니다.

#### PowerShell

```powershell
$env:ConnectionStrings__DefaultConnection = "Server=localhost;Port=3306;Database=edms;User=edms;Password=YOUR_PASSWORD;"
$env:Qdrant__Host = "localhost"
$env:Qdrant__GrpcPort = "6334"
$env:Ollama__OpenAIEndpoint = "http://localhost:11434/v1"
$env:Ollama__NativeEndpoint = "http://localhost:11434/"
```

#### 구성 항목

| Key | 설명 | 로컬 예시 |
| --- | --- | --- |
| `ConnectionStrings:DefaultConnection` | MySQL 연결 문자열 | `Server=localhost;...` |
| `Qdrant:Host` | Qdrant 호스트 | `localhost` |
| `Qdrant:GrpcPort` | Qdrant gRPC 포트 | `6334` |
| `Ollama:OpenAIEndpoint` | OpenAI 호환 API base URL | `http://localhost:11434/v1` |
| `Ollama:NativeEndpoint` | Ollama native API base URL | `http://localhost:11434/` |

### 3. 데이터베이스 초기화

현재 로컬 tool manifest에는 EF CLI가 등록되어 있지 않습니다. `dotnet-ef`가 없다면 .NET 8 호환 버전을 설치한 뒤 마이그레이션을 적용합니다.

```bash
dotnet tool install --global dotnet-ef --version 8.*
dotnet ef database update
```

### 4. 애플리케이션 실행

```bash
dotnet restore
dotnet run
```

실행 후 콘솔에 표시된 HTTPS 주소로 접속합니다. 첫 화면의 로그인 버튼은 현재 포트폴리오 데모 진입용이며 `/main`으로 이동합니다.

### 5. 사용 순서

1. 로그인 화면에서 데모 메인 화면으로 이동합니다.
2. 관리자 화면에서 저장 경로와 일반/고사양 OCR 모델을 선택합니다.
3. PDF 또는 이미지 파일을 업로드하고 SignalR 진행 상태를 확인합니다.
4. 문서 라이브러리에서 생성된 요약·태그·PDF 미리보기를 확인합니다.
5. AI Assistant에서 문서 내용에 관해 질문하고 파일명·페이지 출처가 포함된 답변을 확인합니다.
6. 생성된 채팅방과 이전 메시지를 대화 이력에서 다시 조회합니다.

---

## 설계 트레이드오프

### 인메모리 큐

외부 메시지 브로커 없이 구조를 단순하게 유지하고 빠르게 비동기 처리를 구현할 수 있습니다. 다만 프로세스가 재시작되면 대기 작업이 사라지고 여러 인스턴스가 큐를 공유할 수 없습니다. 운영 확장 시에는 RabbitMQ, Kafka, Redis Streams 같은 durable queue로 교체하는 것이 적합합니다.

### 애플리케이션 내부 API 재호출

백그라운드 처리기가 OCR·요약·임베딩 Controller를 HTTP로 호출하므로 각 AI 기능을 독립적인 API처럼 확인하기 쉽습니다. 반면 같은 프로세스 안에서 네트워크 직렬화 비용이 발생합니다. 규모가 커지면 AI application service를 분리하고 Controller와 Worker가 동일 서비스를 호출하도록 리팩터링할 수 있습니다.

### MySQL과 Qdrant의 순차 저장

관계형 원문을 먼저 저장하고 벡터를 나중에 적재하므로 흐름이 명확합니다. 현재는 두 저장소를 아우르는 보상 트랜잭션이 없어 임베딩 실패 시 MySQL에만 문서가 남을 수 있습니다. 운영 환경에서는 색인 상태 컬럼, 재시도 큐, idempotency key를 추가해 eventual consistency를 관리할 수 있습니다.

### 로컬 LLM

문서가 외부 SaaS로 나가지 않고 모델 교체가 자유롭다는 장점이 있습니다. 대신 GPU 메모리, 모델 warm-up, 처리 시간, 동시 요청 수를 직접 관리해야 합니다. 코드에서는 긴 AI 작업을 위해 전용 `HttpClient` timeout을 두고 OCR 병렬도를 제한했습니다.

---

## 구현 상태와 기술적 한계

이 저장소는 로컬 문서 처리와 RAG 아키텍처의 연결 가능성을 검증한 포트폴리오 프로토타입입니다.

| 영역 | 현재 상태 | 다음 개선 |
| --- | --- | --- |
| 문서 OCR | PDF·JPG·JPEG·PNG의 페이지별 OCR과 요약·태그 생성 | DOC/DOCX·XLS/XLSX의 본문 추출 및 색인 파이프라인 완성 |
| 비동기 처리 | 인메모리 큐, Hosted Service, 페이지 4개 병렬 처리 | durable queue, 재시도 정책, 다중 인스턴스 worker |
| RAG 검색 | Qdrant Top-10, Cosine score threshold 0.5 | metadata filter, hybrid search, reranker, 검색 품질 평가 |
| 답변 생성 | 파일명·페이지 출처를 포함한 HTTP 스트리밍 | 근거 하이라이트, citation UI, 세션 요약 |
| 데이터 저장 | MySQL 원문·관계 + Qdrant 벡터 + File System 원본 | 색인 상태와 보상 트랜잭션으로 eventual consistency 관리 |
| 실시간 상태 | SignalR 그룹 기반 파일별 진행률 | 영속 진행 상태, 재접속 복원, 작업 취소 |
| 채팅 문맥 | 메모리 `ChatHistory`와 MySQL 메시지 이력 | 외부 세션 저장소와 scale-out 지원 |
| Excel | JSON → XLSX Semantic Kernel 플러그인 기반 코드 | 업로드한 Excel의 셀 추출·청킹·검색 연동 |
| 인증 | 데모 로그인과 고정 `admin` 사용자 | ASP.NET Core Identity/OIDC, 역할·문서별 접근 제어 |
| 품질 보증 | 수동 기능 검증 중심 | unit/integration/E2E test, 구조화 로깅, health check, metrics |

> 관리자 업로드 UI에는 DOC·XLS 확장자도 표시되지만, 현재 서버에서 OCR·색인·원본 저장까지 완료되는 핵심 경로는 PDF와 이미지 중심입니다.

### 프로덕션 전 필수 보완

- 업로드 경로의 허용 루트 검증과 경로 정규화
- 파일 시그니처 검사, 악성 파일 스캔, 사용자별 접근 제어
- 개발용 `SensitiveDataLogging`, 상세 오류, 300MB 요청 제한의 환경별 분리
- 인메모리 채팅 문맥과 작업 큐의 외부 저장소 이전
- Qdrant 적재 실패 재시도와 MySQL/Qdrant 간 색인 상태 관리
- AI·DB endpoint와 비밀 정보의 secret manager 분리
- 단위·통합·E2E 테스트 및 모델·검색 품질 지표 추가

---

## 이 프로젝트에서 보여주는 것

- Blazor Server부터 API, 백그라운드 서비스, 데이터 계층까지 이어지는 **end-to-end .NET 설계**
- OCR → 청킹 → 임베딩 → 검색 → 생성으로 이어지는 **RAG 파이프라인 구현**
- MySQL, Qdrant, File System의 책임을 분리한 **polyglot persistence**
- 처리량과 GPU 부하를 고려한 **제한된 병렬 처리와 비동기 작업 분리**
- HTTP streaming과 SignalR을 활용한 **실시간 사용자 경험**
- 로컬 모델을 역할별로 라우팅하는 **Semantic Kernel 기반 AI orchestration**
- 현재 한계와 운영 전환 항목을 구분하는 **실무적인 기술 의사결정**

---

<div align="center">
  <strong>EDMS</strong><br/>
  문서를 저장하는 시스템에서, 문서의 내용을 이해하고 근거를 찾아주는 시스템으로.
</div>
