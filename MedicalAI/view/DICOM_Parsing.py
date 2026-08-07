from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import escape
import logging
from time import monotonic

import streamlit as st

from services.medical_service import MedicalService
from view.ui_theme import (
    apply_dashboard_theme,
    render_page_header,
    render_section_heading,
    render_summary_card,
)


LOGGER = logging.getLogger(__name__)

st.set_page_config(
    page_title="DICOM Analysis Workspace",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)

apply_dashboard_theme(
    """
    .upload-panel-title {
        color:#15243a;
        font-size:.9rem;
        font-weight:700;
        letter-spacing:-.02em;
    }
    .upload-panel-copy {
        margin:.3rem 0 .65rem;
        color:#6b788c;
        font-size:.7rem;
        line-height:1.55;
    }
    [data-testid="stFileUploaderDropzone"] {
        min-height:72px!important;
        padding:.55rem .7rem!important;
    }
    [data-testid="stFileUploaderDropzoneInstructions"] {
        padding:0!important;
    }
    [data-testid="stFileUploaderDropzoneInstructions"] small {
        display:none!important;
    }
    .st-key-dicom_upload_card,
    [data-testid="stVerticalBlockBorderWrapper"]:has(.st-key-dicom_upload_card) {
        border-color:#e5eaf0!important;
        background:#ffffff!important;
        box-shadow:0 2px 10px rgba(21,36,58,.035);
    }
    .analysis-status-card {
        min-height:318px;
        padding:1.05rem 1.1rem;
        border:1px solid #e5eaf0;
        border-radius:16px;
        background:#ffffff;
        box-shadow:0 8px 24px rgba(31,42,68,.05);
    }
    .analysis-card-header {
        display:flex;
        align-items:flex-start;
        justify-content:space-between;
        gap:.75rem;
        margin-bottom:.35rem;
    }
    .analysis-card-title {
        color:#15243a;
        font-size:.9rem;
        font-weight:700;
        letter-spacing:-.02em;
    }
    .analysis-card-caption {
        min-height:1.1rem;
        margin-top:.25rem;
        color:#6b788c;
        font-size:.74rem;
        line-height:1.5;
    }
    .analysis-card-meta {
        display:flex;
        justify-content:space-between;
        gap:.75rem;
        margin:.65rem 0 .4rem;
        color:#7c899c;
        font-size:.62rem;
        font-weight:650;
    }
    .analysis-badge {
        flex:none;
        padding:.28rem .5rem;
        border-radius:999px;
        font-size:.58rem;
        font-weight:800;
        letter-spacing:.06em;
    }
    .analysis-badge.ready { color:#667085; background:#f2f4f7; }
    .analysis-badge.running { color:#2457a6; background:#eaf2ff; }
    .analysis-badge.completed { color:#087f5b; background:#e8f7f0; }
    .analysis-badge.failed { color:#c92a2a; background:#fff0f0; }
    .analysis-pulse {
        display:inline-block;
        width:.4rem;
        height:.4rem;
        margin-right:.32rem;
        border-radius:50%;
        background:#4776e6;
        box-shadow:0 0 0 0 rgba(71,118,230,.4);
        animation:analysis-pulse 1.5s infinite;
    }
    @keyframes analysis-pulse {
        70% { box-shadow:0 0 0 6px rgba(71,118,230,0); }
        100% { box-shadow:0 0 0 0 rgba(71,118,230,0); }
    }
    .analysis-progress {
        height:5px;
        margin-bottom:.65rem;
        overflow:hidden;
        border-radius:999px;
        background:#eef1f5;
    }
    .analysis-progress-bar {
        height:100%;
        border-radius:999px;
        background:linear-gradient(90deg,#4776e6,#55a6f5);
        transition:width .3s ease;
    }
    .analysis-progress-bar.completed { background:#20a779; }
    .analysis-progress-bar.failed { background:#e05252; }
    .workflow-row {
        grid-template-columns:2rem minmax(0,1fr) auto;
        min-height:52px;
    }
    .workflow-detail {
        font-size:.74rem;
        line-height:1.45;
    }
    .workflow-index.waiting { color:#8a96a8; background:#f2f4f7; }
    .workflow-index.running {
        color:#ffffff;
        background:#4776e6;
        box-shadow:0 0 0 4px #eaf2ff;
    }
    .workflow-index.done { color:#ffffff; background:#20a779; }
    .workflow-index.failed { color:#ffffff; background:#e05252; }
    .workflow-row.is-waiting { opacity:.62; }
    .workflow-state {
        padding-left:.5rem;
        color:#8a96a8;
        font-size:.6rem;
        font-weight:800;
        letter-spacing:.02em;
        white-space:nowrap;
    }
    .workflow-state.running { color:#4776e6; }
    .workflow-state.done { color:#20a779; }
    .workflow-state.failed { color:#e05252; }
    @media (max-width:900px) {
        .analysis-status-card { min-height:0; }
        .workflow-state { font-size:.56rem; }
    }
    """
)

ANALYSIS_STEPS = (
    ("파일 검증", "DICOM 구조와 기본 메타데이터를 확인합니다."),
    ("영상 분석", "AI 모델이 영상과 병변 후보를 분석합니다."),
    ("RAG 검증", "관련 의료 지식과 판독 초안을 교차 검증합니다."),
    ("결과 저장", "최종 판독 결과를 사용자 기록에 저장합니다."),
)


@st.cache_resource
def _get_dicom_executor() -> ThreadPoolExecutor:
    """분석 중에도 상태 fragment가 갱신되도록 작업을 별도 스레드에서 실행한다."""
    return ThreadPoolExecutor(max_workers=1, thread_name_prefix="dicom-analysis")


def _new_analysis_state() -> dict:
    return {
        "state": "idle",
        "file_name": None,
        "current_step": 0,
        "progress": 0,
        "status_message": "DICOM 파일을 업로드하면 분석이 시작됩니다.",
        "started_at": None,
        "pipeline_started_monotonic": None,
        "worker_finished_monotonic": None,
        "step_timings": {},
        "error": None,
    }


def _get_analysis_state() -> dict:
    if "dicom_analysis_ui" not in st.session_state:
        st.session_state.dicom_analysis_ui = _new_analysis_state()
    return st.session_state.dicom_analysis_ui


def _resolve_analysis_step(status_message: str, current_step: int) -> int:
    if "저장" in status_message:
        return 4
    if "재검증" in status_message or "LLM" in status_message:
        return 3
    if "이미지" in status_message:
        return 2
    if "DICOM" in status_message:
        return 1
    return current_step


def _finish_step_timer(state: dict, step: int, ended_at: float | None = None) -> None:
    timing = state.setdefault("step_timings", {}).get(step)
    if timing is None or timing.get("finished_at") is not None:
        return
    finished_at = ended_at if ended_at is not None else monotonic()
    timing["finished_at"] = finished_at
    timing["elapsed"] = max(0.0, finished_at - timing["started_at"])


def _get_step_elapsed(state: dict, step: int) -> float | None:
    timing = state.get("step_timings", {}).get(step)
    if timing is None:
        return None
    if timing.get("finished_at") is not None:
        return float(timing.get("elapsed", 0.0))
    return max(0.0, monotonic() - timing["started_at"])


def _format_elapsed(seconds: float | None) -> str:
    if seconds is None:
        return "--:--"
    total_seconds = max(0, int(seconds))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _get_total_elapsed(state: dict) -> float | None:
    started_at = state.get("pipeline_started_monotonic")
    if started_at is None:
        return None
    endpoint = state.get("worker_finished_monotonic") or monotonic()
    return max(0.0, endpoint - started_at)


def _apply_analysis_event(state: dict, event) -> None:
    if isinstance(event, dict):
        status_message = str(event.get("status") or event.get("message") or "처리 중...")
    else:
        status_message = str(event or "처리 중...")

    current_step = state.get("current_step", 1)
    next_step = _resolve_analysis_step(status_message, current_step)
    if next_step != current_step:
        _finish_step_timer(state, current_step)

    state.setdefault("step_timings", {}).setdefault(
        next_step,
        {"started_at": monotonic(), "finished_at": None, "elapsed": 0.0},
    )
    state["current_step"] = next_step
    state["progress"] = {1: 20, 2: 45, 3: 75, 4: 90}[next_step]
    state["status_message"] = status_message


def _run_dicom_analysis_job(state: dict, uploaded_file, user_id: str) -> None:
    try:
        for event in MedicalService.dicom_file_detaile_analyze(uploaded_file, user_id):
            _apply_analysis_event(state, event)
    finally:
        state["worker_finished_monotonic"] = monotonic()


def _sync_dicom_analysis_future() -> None:
    state = _get_analysis_state()
    future = st.session_state.get("dicom_analysis_future")
    if state.get("state") != "running" or future is None or not future.done():
        return

    final_step = max(state.get("current_step", 1), 1)
    _finish_step_timer(state, final_step, state.get("worker_finished_monotonic"))
    try:
        future.result()
    except Exception as error:
        state["state"] = "failed"
        state["error"] = str(error) or error.__class__.__name__
        state["status_message"] = "분석 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."
        LOGGER.error(
            "DICOM analysis failed for %s",
            state.get("file_name"),
            exc_info=(type(error), error, error.__traceback__),
        )
    else:
        state["state"] = "completed"
        state["current_step"] = len(ANALYSIS_STEPS)
        state["progress"] = 100
        state["status_message"] = "DICOM 분석이 완료되었습니다."
        state["error"] = None
    finally:
        st.session_state.pop("dicom_analysis_future", None)


def _start_dicom_analysis(uploaded_file, user_id: str) -> None:
    started_monotonic = monotonic()
    state = {
        "state": "running",
        "file_name": uploaded_file.name,
        "current_step": 1,
        "progress": 20,
        "status_message": "DICOM 분석을 시작합니다...",
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "pipeline_started_monotonic": started_monotonic,
        "worker_finished_monotonic": None,
        "step_timings": {
            1: {
                "started_at": started_monotonic,
                "finished_at": None,
                "elapsed": 0.0,
            }
        },
        "error": None,
    }
    st.session_state.dicom_analysis_ui = state
    st.session_state.dicom_analysis_future = _get_dicom_executor().submit(
        _run_dicom_analysis_job,
        state,
        uploaded_file,
        user_id,
    )


def _render_analysis_workflow(state: dict) -> None:
    run_state = state.get("state", "idle")
    current_step = state.get("current_step", 0)
    progress = state.get("progress", 0)
    total_elapsed = _get_total_elapsed(state)

    if run_state == "running":
        badge_text = '<span class="analysis-pulse"></span>ANALYZING'
        caption = state.get("status_message") or "DICOM 데이터를 분석하고 있습니다."
        meta_left = f"진행률 {progress}%"
        meta_right = f"전체 {_format_elapsed(total_elapsed)}"
    elif run_state == "completed":
        badge_text = "COMPLETED"
        caption = "모든 분석 단계가 정상적으로 완료되었습니다."
        meta_left = "진행률 100%"
        meta_right = f"총 소요시간 {_format_elapsed(total_elapsed)}"
    elif run_state == "failed":
        badge_text = "FAILED"
        caption = "분석 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."
        meta_left = f"진행률 {progress}%"
        meta_right = f"실패까지 {_format_elapsed(total_elapsed)}"
    else:
        badge_text = "READY"
        caption = "DICOM 파일을 업로드하면 분석이 시작됩니다."
        meta_left = "진행률 0%"
        meta_right = "전체 --:--"

    visual_state = "ready" if run_state == "idle" else run_state
    workflow_html = (
        '<div class="analysis-status-card">'
        '<div class="analysis-card-header">'
        '<div><div class="analysis-card-title">Analysis workflow</div>'
        f'<div class="analysis-card-caption">{escape(caption)}</div></div>'
        f'<div class="analysis-badge {visual_state}">{badge_text}</div>'
        '</div>'
        f'<div class="analysis-card-meta"><span>{meta_left}</span><span>{meta_right}</span></div>'
        '<div class="analysis-progress">'
        f'<div class="analysis-progress-bar {visual_state}" style="width:{progress}%"></div>'
        '</div><div class="workflow-list">'
    )

    for index, (title, detail) in enumerate(ANALYSIS_STEPS, start=1):
        elapsed_label = _format_elapsed(_get_step_elapsed(state, index))
        if run_state == "completed" or index < current_step:
            step_state, symbol, state_label = "done", "✓", f"완료 · {elapsed_label}"
        elif run_state == "running" and index == current_step:
            step_state, symbol, state_label = "running", str(index), f"처리 중 · {elapsed_label}"
        elif run_state == "failed" and index == max(current_step, 1):
            step_state, symbol, state_label = "failed", "!", f"실패 · {elapsed_label}"
        elif run_state == "failed":
            step_state, symbol, state_label = "waiting", str(index), "중단 · --:--"
        else:
            step_state, symbol, state_label = "waiting", str(index), "대기 · --:--"

        workflow_html += (
            f'<div class="workflow-row is-{step_state}">'
            f'<div class="workflow-index {step_state}">{symbol}</div>'
            f'<div><div class="workflow-title">{title}</div>'
            f'<div class="workflow-detail">{detail}</div></div>'
            f'<div class="workflow-state {step_state}">{state_label}</div></div>'
        )

    workflow_html += "</div></div>"
    st.markdown(workflow_html, unsafe_allow_html=True)


@st.fragment(run_every="1s")
def _render_live_analysis_workflow() -> None:
    _sync_dicom_analysis_future()
    _render_analysis_workflow(_get_analysis_state())


user_profile = st.session_state.get("user_profile")
if user_profile is None or getattr(user_profile, "id", None) is None:
    st.warning("로그인 세션을 확인할 수 없습니다. 다시 로그인해 주세요.")
    st.stop()


@st.dialog("중복 파일 안내")
def _already_uploaded_file() -> None:
    st.warning("이미 분석 기록에 등록된 파일입니다.")
    st.caption("동일한 파일을 다시 분석하려면 기존 기록 정책을 먼저 확인해 주세요.")
    _, confirm_col = st.columns([3, 1])
    with confirm_col:
        if st.button("확인", type="primary", use_container_width=True):
            st.session_state.pop("dicom_file_uploader", None)
            st.rerun()


if "my_medi_info" not in st.session_state:
    st.session_state.my_medi_info = MedicalService.get_my_mediinfo(user_profile.id)
my_medi_info = st.session_state.my_medi_info or []

render_page_header(
    "Clinical Imaging",
    "DICOM Analysis Workspace",
    "DICOM 영상을 업로드하고 AI 판독 파이프라인의 진행 상태와 기존 분석 결과를 관리합니다.",
    "AI ENGINE READY",
)

record_count = len(my_medi_info)
modalities = sorted(
    {
        modality.strip()
        for record in my_medi_info
        for modality in (record.modality or "").split(",")
        if modality.strip()
    }
)
body_parts = sorted({record.body_part for record in my_medi_info if record.body_part})
latest_file = my_medi_info[-1].file_name if my_medi_info else "-"

render_section_heading(
    "분석 기록",
    "사용자 계정에 저장된 DICOM 판독 결과입니다.",
    f"{record_count} records",
)

summary_cols = st.columns(4, gap="medium")
with summary_cols[0]:
    render_summary_card("전체 분석", f"{record_count:,}", "저장된 판독 기록 수", "▤")
with summary_cols[1]:
    render_summary_card(
        "모달리티",
        f"{len(modalities):,}",
        " · ".join(modalities) if modalities else "분석 기록 없음",
        "◇",
    )
with summary_cols[2]:
    render_summary_card(
        "분석 부위",
        f"{len(body_parts):,}",
        " · ".join(body_parts[:3]) if body_parts else "분석 기록 없음",
        "⌘",
    )
with summary_cols[3]:
    render_summary_card("최근 파일", latest_file, "최근 저장된 분석 파일", "↗")

# TODO: 분석 기록 데이터프레임은 상세 화면 설계 후 다시 활성화한다.
# if my_medi_info:
#     rows = [
#         {
#             "부위": record.body_part,
#             "방식": record.modality,
#             "파일 이름": record.file_name,
#             "분석 본문": record.analyzed_text,
#         }
#         for record in my_medi_info
#     ]
#     result_frame = pd.DataFrame(rows)
#     st.dataframe(result_frame, hide_index=True, use_container_width=True, height=420)

if not my_medi_info:
    with st.container(border=True):
        st.markdown(
            '<div class="empty-state">'
            '<div class="empty-state-icon">◫</div>'
            '<div class="empty-state-title">아직 분석 기록이 없습니다.</div>'
            '<div class="empty-state-copy">아래에서 첫 DICOM 파일을 업로드해 분석을 시작하세요.</div>'
            '</div>',
            unsafe_allow_html=True,
        )

render_section_heading(
    "새 검사 분석",
    "ZIP 형식의 DICOM 파일 1개를 업로드하면 영상 판독 파이프라인이 시작됩니다.",
    "DICOM ZIP ONLY",
)

upload_col, workflow_col = st.columns([0.78, 1.22], gap="large")
with upload_col:
    with st.container(border=True, key="dicom_upload_card"):
        st.markdown(
            '<div class="upload-panel-title">DICOM 파일 업로드</div>'
            '<div class="upload-panel-copy">한 번에 ZIP 파일 1개만 선택할 수 있습니다.</div>',
            unsafe_allow_html=True,
        )
        uploaded_file = st.file_uploader(
            "DICOM (.zip) 파일",
            type=["zip"],
            accept_multiple_files=False,
            key="dicom_file_uploader",
            label_visibility="collapsed",
        )

analysis_state = _get_analysis_state()
if uploaded_file is None:
    if analysis_state.get("state") != "running" and analysis_state.get("file_name"):
        st.session_state.dicom_analysis_ui = _new_analysis_state()
else:
    duplicate_file = any(
        uploaded_file.name == record.file_name for record in my_medi_info
    )
    if duplicate_file:
        _already_uploaded_file()
    elif (
        analysis_state.get("state") == "idle"
        or analysis_state.get("file_name") != uploaded_file.name
    ):
        _start_dicom_analysis(uploaded_file, user_profile.id)

with workflow_col:
    _render_live_analysis_workflow()
