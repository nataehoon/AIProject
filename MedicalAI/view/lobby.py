"""RAG 데이터 운영 대시보드 UI.

백엔드 구현 전 목업 단계다. ``TODO(get_data.py)``에 필요한 함수 계약을
정의해 두었으며, 현재 표시되는 수치와 상태는 UI 검토용 예시 데이터다.
"""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from time import monotonic

import streamlit as st
from services.medical_service import MedicalService


st.set_page_config(
    page_title="RAG Control Center",
    page_icon="🧬",
    layout="wide",
    initial_sidebar_state="expanded",
)


# TODO(get_data.py): get_db_statistics() -> dict
# 반환 필드: paper_count, entity_count, relation_count, active_version
#
# TODO(get_data.py): get_pipeline_status() -> dict
# 반환 필드: state(idle/running/success/failed), progress, current_step,
# processed, total, started_at, steps[{id, state, message}]
#
# TODO(get_data.py): get_rag_error_metrics() -> dict
# 반환 필드: error_rate, total_tests, wrong_answers, change_from_previous

MOCK_STATS = {
    "paper_count": 12_842,
    "entity_count": 38_921,
    "relation_count": 74_305,
    "active_version": "v2026.08.04",
}
MOCK_PIPELINE = {
    "progress": 68,
    "processed": 8_742,
    "total": 12_842,
    "started_at": "2026-08-04 11:24:18",
}
MOCK_ERROR = {
    "error_rate": 7.4,
    "total_tests": 500,
    "wrong_answers": 37,
    "change_from_previous": -1.8,
}


st.markdown(
    """
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Noto+Sans+KR:wght@400;500;600;700&display=swap');
        :root {
            --ink:#15243a; --muted:#6b788c; --line:#e5eaf0;
            --surface:#fff; --canvas:#f5f7fa; --blue:#2962ff;
            --green:#17a673; --amber:#f59e0b; --red:#e55252;
        }
        html, body, [class*="css"] { font-family:"Inter","Noto Sans KR",sans-serif; }
        .stApp {
            background:radial-gradient(circle at 92% 0%,rgba(41,98,255,.06),transparent 26rem),var(--canvas);
        }
        [data-testid="stMainBlockContainer"] { max-width:1560px; padding-top:2.1rem; padding-bottom:2rem; }
        [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] { gap:.8rem; }
        [data-testid="stHeader"] { background:rgba(245,247,250,.82); }
        .page-title { margin:0; color:var(--ink); font-size:.73rem; font-weight:700; letter-spacing:-.02em; line-height:1.3; }
        .page-subtitle { max-width:48rem; margin:.72rem 0 0; color:var(--muted)!important; font-size:.94rem; line-height:1.65; }
        .status-badge { display:inline-flex; align-items:center; gap:.5rem; float:right; margin-top:.35rem; padding:.5rem .72rem; border:1px solid #caeee1; border-radius:999px; background:#effbf7; color:#127052; font-size:.72rem; font-weight:700; }
        .status-dot { width:.48rem; height:.48rem; border-radius:50%; background:var(--green); box-shadow:0 0 0 4px rgba(23,166,115,.13); }
        .section-label { margin:1.25rem 0 .6rem; color:var(--muted); font-size:.72rem; font-weight:700; letter-spacing:.1em; text-transform:uppercase; }
        .metric-card { min-height:128px; padding:1.02rem 1.08rem; border:1px solid var(--line); border-radius:15px; background:rgba(255,255,255,.94); box-shadow:0 2px 10px rgba(21,36,58,.035); }
        .metric-topline { display:flex; align-items:center; justify-content:space-between; gap:.6rem; }
        .metric-label { color:var(--muted); font-size:.78rem; font-weight:600; }
        .metric-icon { display:grid; width:1.85rem; height:1.85rem; place-items:center; border-radius:9px; background:#eef3ff; color:var(--blue); font-size:.92rem; }
        .metric-value { margin-top:.65rem; color:var(--ink); font-size:1.5rem; font-weight:700; letter-spacing:-.035em; }
        .metric-footnote { margin-top:.26rem; color:#8591a3; font-size:.68rem; }
        .panel-header { display:flex; align-items:flex-start; justify-content:space-between; gap:.9rem; margin-bottom:.9rem; }
        .panel-title { color:var(--ink); font-size:1rem; font-weight:700; letter-spacing:-.02em; }
        .panel-caption { margin-top:.25rem; color:var(--muted); font-size:.72rem; }
        .live-badge { display:inline-flex; align-items:center; gap:.4rem; padding:.36rem .58rem; border-radius:999px; background:#fff8e8; color:#a96600; font-size:.64rem; font-weight:700; white-space:nowrap; }
        .live-pulse { width:.43rem; height:.43rem; border-radius:50%; background:var(--amber); animation:pulse 1.6s infinite; }
        @keyframes pulse { 0%,100% { opacity:1; box-shadow:0 0 0 0 rgba(245,158,11,.25); } 50% { opacity:.7; box-shadow:0 0 0 6px rgba(245,158,11,0); } }
        .pipeline-summary { display:flex; align-items:center; justify-content:space-between; gap:.9rem; margin-bottom:.45rem; font-size:.76rem; }
        .pipeline-summary strong { color:var(--ink); }
        .pipeline-summary span { color:var(--muted); }
        .pipeline-row { display:grid; grid-template-columns:1.9rem minmax(0,1fr) auto; align-items:center; gap:.72rem; min-height:54px; border-bottom:1px solid #edf0f4; }
        .pipeline-row:last-child { border-bottom:0; }
        .step-icon { display:grid; width:1.65rem; height:1.65rem; place-items:center; border-radius:50%; font-size:.68rem; font-weight:700; }
        .step-icon.done { background:#eaf8f3; color:var(--green); }
        .step-icon.running { background:#eef3ff; color:var(--blue); }
        .step-icon.waiting { background:#f2f4f7; color:#9aa4b2; }
        .step-title { color:var(--ink); font-size:.78rem; font-weight:600; }
        .step-detail { margin-top:.14rem; overflow:hidden; color:var(--muted); font-size:.74rem; line-height:1.45; text-overflow:ellipsis; white-space:nowrap; }
        .step-state { color:var(--muted); font-size:.68rem; font-weight:600; white-space:nowrap; }
        .step-state.done { color:var(--green); }
        .step-state.running { color:var(--blue); }
        .quality-wrap { display:grid; place-items:center; padding:.5rem 0 1.1rem; }
        .donut { display:grid; width:190px; height:190px; place-items:center; border-radius:50%; background:conic-gradient(var(--red) 0deg 26.64deg,#edf0f4 26.64deg 360deg); }
        .donut-inner { display:flex; width:146px; height:146px; flex-direction:column; align-items:center; justify-content:center; border-radius:50%; background:white; }
        .donut-value { color:var(--ink); font-size:1.75rem; font-weight:700; letter-spacing:-.05em; }
        .donut-label { margin-top:.15rem; color:var(--muted); font-size:.68rem; }
        .quality-grid { display:grid; grid-template-columns:1fr 1fr; gap:.58rem; margin-bottom:.85rem; }
        .quality-stat { padding:.65rem; border-radius:10px; background:#f7f9fb; }
        .quality-stat-label { color:var(--muted); font-size:.68rem; }
        .quality-stat-value { margin-top:.18rem; color:var(--ink); font-size:.9rem; font-weight:700; }
        .delta-good { color:var(--green); }
        .quick-actions-label { margin-top:.75rem; }
        [data-testid="stHorizontalBlock"]:has(.st-key-pipeline_status_card) {
            align-items:stretch!important;
        }
        [data-testid="stColumn"]:has(.st-key-pipeline_status_card),
        [data-testid="stColumn"]:has(.st-key-quality_metrics_card) {
            display:flex!important; flex-direction:column!important;
        }
        [data-testid="stColumn"]:has(.st-key-pipeline_status_card) > div,
        [data-testid="stColumn"]:has(.st-key-quality_metrics_card) > div {
            flex:1 1 auto;
        }
        :is(.st-key-pipeline_status_card,.st-key-quality_metrics_card),
        [data-testid="stVerticalBlockBorderWrapper"]:has(.st-key-pipeline_status_card),
        [data-testid="stVerticalBlockBorderWrapper"]:has(.st-key-quality_metrics_card) {
            width:100%; height:100%; min-height:440px; box-sizing:border-box;
            border-color:var(--line)!important; border-radius:15px!important;
            background:var(--surface)!important; box-shadow:0 2px 10px rgba(21,36,58,.035);
        }
        :is(.st-key-action_card_load,.st-key-action_card_retry,.st-key-action_card_logs) div[data-testid="stButton"] > button {
            min-height:106px; padding:1rem 1.1rem!important; align-items:flex-start!important; justify-content:flex-start!important;
            border:1px solid var(--line); border-radius:15px; background:var(--surface);
            text-align:left; white-space:normal; transition:border-color .18s ease,box-shadow .18s ease,transform .18s ease;
        }
        :is(.st-key-action_card_load,.st-key-action_card_retry,.st-key-action_card_logs) div[data-testid="stButton"] > button:hover {
            border-color:#9db4ff; background:#fff; box-shadow:0 10px 24px rgba(41,98,255,.1); transform:translateY(-3px);
        }
        :is(.st-key-action_card_load,.st-key-action_card_retry,.st-key-action_card_logs) div[data-testid="stButton"] > button [data-testid="stMarkdownContainer"] {
            display:block!important; width:100%!important; margin:0!important; text-align:left!important;
        }
        :is(.st-key-action_card_load,.st-key-action_card_retry,.st-key-action_card_logs) div[data-testid="stButton"] > button > div {
            display:block!important; width:100%!important; margin:0!important; text-align:left!important;
        }
        :is(.st-key-action_card_load,.st-key-action_card_retry,.st-key-action_card_logs) div[data-testid="stButton"] > button * {
            text-align:left!important;
        }
        :is(.st-key-action_card_load,.st-key-action_card_retry,.st-key-action_card_logs) div[data-testid="stButton"] > button p {
            width:100%; margin:0; color:var(--muted); font-size:.76rem; font-weight:400; line-height:1.55; text-align:left!important;
        }
        :is(.st-key-action_card_load,.st-key-action_card_retry,.st-key-action_card_logs) div[data-testid="stButton"] > button strong {
            display:block; margin-bottom:.3rem; color:var(--ink); font-size:.86rem; font-weight:700;
        }
        :is(.st-key-action_card_load,.st-key-action_card_retry) div[data-testid="stButton"] > button:disabled {
            cursor:not-allowed; opacity:.58; transform:none; box-shadow:none;
        }
        div[data-testid="stButton"] > button { width:100%; min-height:2.35rem; border:1px solid #dbe2ea; border-radius:10px; background:#fff; color:var(--ink); font-size:.875rem; font-weight:650; box-shadow:none; transition:.18s ease; }
        div[data-testid="stButton"] > button:hover { border-color:#9db4ff; color:var(--blue); transform:translateY(-1px); }
        div[data-testid="stButton"] > button[kind="primary"] { border-color:var(--blue); background:var(--blue); color:#fff; }
        div[data-testid="stProgress"] > div > div > div > div { background-color:var(--blue); }
        .pipeline-progress { height:.43rem; margin:.3rem 0 .72rem; overflow:hidden; border-radius:999px; background:#e9edf2; }
        .pipeline-progress-bar { height:100%; border-radius:inherit; background:var(--blue); }
        .pipeline-progress-bar.running { background:var(--blue); transition:width .35s ease; }
        .pipeline-progress-bar.success { width:100%; background:var(--green); }
        .pipeline-progress-bar.failed { width:100%; background:var(--red); }
        .step-icon.failed { background:#fff0f0; color:var(--red); }
        .step-state.failed { color:var(--red); }
        [data-testid="stDialog"] h2 { font-size:1rem!important; line-height:1.35!important; }
        [data-testid="stDialog"] [data-testid="stMetricLabel"] p { font-size:.72rem!important; }
        [data-testid="stDialog"] [data-testid="stMetricValue"] { font-size:1rem!important; }
        [data-testid="stDialog"] [data-testid="stAlert"] p { font-size:.76rem!important; }
        [data-testid="stDialog"] [data-testid="stDataFrame"] { font-size:.72rem!important; }
        @keyframes indeterminate { 0% { transform:translateX(-110%); } 100% { transform:translateX(310%); } }
        @media (max-width:900px) { .status-badge { float:none; margin:.75rem 0 0; } .metric-card { min-height:114px; } }
    </style>
    """,
    unsafe_allow_html=True,
)


def render_metric_card(label: str, value: str, footnote: str, icon: str) -> None:
    """상단 데이터베이스 통계 카드를 그린다."""
    st.markdown(
        f"""
        <div class="metric-card">
            <div class="metric-topline">
                <div class="metric-label">{label}</div>
                <div class="metric-icon">{icon}</div>
            </div>
            <div class="metric-value">{value}</div>
            <div class="metric-footnote">{footnote}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_pipeline_step(index: int, title: str, detail: str, state: str, state_label: str) -> None:
    """파이프라인의 단일 처리 단계를 그린다."""
    symbol = "✓" if state == "done" else ("!" if state == "failed" else str(index))
    st.markdown(
        f"""
        <div class="pipeline-row">
            <div class="step-icon {state}">{symbol}</div>
            <div>
                <div class="step-title">{title}</div>
                <div class="step-detail">{detail}</div>
            </div>
            <div class="step-state {state}">{state_label}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

PIPELINE_STEPS = (
    ("논문 데이터 준비", "논문 수집·정제·청킹을 API에서 한 번에 처리합니다."),
    ("의료 Knowledge Graph 생성", "논문에서 엔티티와 관계를 추출하고 구조를 검증합니다."),
    ("데이터 검증", "생성된 Graph 데이터의 엔티티와 관계 형식을 검증합니다."),
    ("데이터 저장", "생성된 Knowledge Graph 결과를 저장 단계로 전달합니다."),
    ("오류 데이터 재검증", "오류 항목을 근거 논문과 다시 대조해 보정합니다."),
    ("최종 저장", "재검증 결과를 반영해 최종 데이터를 저장합니다."),
)


@st.cache_resource
def get_rag_pipeline_executor() -> ThreadPoolExecutor:
    """긴 RAG 작업 중에도 Streamlit UI가 상태를 갱신할 수 있게 한다."""
    return ThreadPoolExecutor(max_workers=1, thread_name_prefix="rag-pipeline")


def get_rag_pipeline_state() -> dict:
    """현재 브라우저 세션의 파이프라인 UI 상태를 반환한다."""
    if "rag_pipeline_ui" not in st.session_state:
        st.session_state.rag_pipeline_ui = {
            "state": "idle",
            "current_step": 0,
            "progress": 0,
            "status_message": "실행 대기",
            "pipeline_started_monotonic": None,
            "worker_finished_monotonic": None,
            "step_timings": {},
            "started_at": None,
            "finished_at": None,
            "error": None,
        }

    state = st.session_state.rag_pipeline_ui
    state.setdefault("pipeline_started_monotonic", None)
    state.setdefault("worker_finished_monotonic", None)
    state.setdefault("step_timings", {})
    state.setdefault("pipeline_type", None)
    state.setdefault("logs", [])
    return state


def finish_step_timer(state: dict, step: int, ended_at: float | None = None) -> None:
    """단계 타이머를 종료하고 확정 소요시간을 기록한다."""
    timing = state.setdefault("step_timings", {}).get(step)
    if timing is None or timing.get("finished_at") is not None:
        return

    finished_at = ended_at if ended_at is not None else monotonic()
    timing["finished_at"] = finished_at
    timing["elapsed"] = max(0.0, finished_at - timing["started_at"])


def get_step_elapsed(state: dict, step: int) -> float | None:
    """완료 단계의 확정 시간 또는 현재 단계의 실시간 경과시간을 반환한다."""
    timing = state.get("step_timings", {}).get(step)
    if timing is None:
        return None
    if timing.get("finished_at") is not None:
        return float(timing.get("elapsed", 0.0))
    return max(0.0, monotonic() - timing["started_at"])


def format_elapsed(seconds: float | None) -> str:
    """초 단위 시간을 MM:SS 또는 HH:MM:SS로 표시한다."""
    if seconds is None:
        return "--:--"

    total_seconds = max(0, int(seconds))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def append_pipeline_log(
    state: dict,
    level: str,
    message: str,
    step: int | None = None,
) -> None:
    """현재 실행의 단계 이벤트를 로그 목록에 추가한다."""
    step_name = "-"
    if step is not None and 1 <= step <= len(PIPELINE_STEPS):
        step_name = PIPELINE_STEPS[step - 1][0]
    state.setdefault("logs", []).append(
        {
            "시간": datetime.now().strftime("%H:%M:%S"),
            "레벨": level,
            "단계": step_name,
            "메시지": message,
        }
    )

def apply_pipeline_event(state: dict, event) -> None:
    """run_rag_pipeline()이 yield한 메시지를 6개 UI 단계로 변환한다."""
    if isinstance(event, dict):
        message = str(event.get("status") or event.get("message") or "")
        explicit_step = event.get("step")
    else:
        message = str(event or "")
        explicit_step = None

    if explicit_step is not None:
        try:
            step = max(1, min(len(PIPELINE_STEPS), int(explicit_step)))
        except (TypeError, ValueError):
            step = state.get("current_step", 1)
    else:
        normalized = message.lower()
        if "최종 저장" in message:
            step = 6
        elif "재검증" in message or "revalid" in normalized:
            step = 5
        elif "데이터 검증" in message:
            step = 3
        elif "데이터 저장" in message:
            step = 4
        elif "graph" in normalized or "그래프" in message:
            step = 2
        elif any(keyword in message for keyword in ("논문", "수집", "정제", "청킹")):
            step = 1
        else:
            step = state.get("current_step", 1)

    previous_step = state.get("current_step", 0)
    if previous_step and previous_step != step:
        finish_step_timer(state, previous_step)

    state.setdefault("step_timings", {}).setdefault(
        step,
        {"started_at": monotonic(), "finished_at": None, "elapsed": 0.0},
    )
    state["current_step"] = step
    state["progress"] = {1: 10, 2: 25, 3: 40, 4: 55, 5: 75, 6: 90}[step]
    state["status_message"] = message or PIPELINE_STEPS[step - 1][0]
    append_pipeline_log(state, "INFO", state["status_message"], step)


def run_rag_pipeline_job(state: dict, pipeline_type: int) -> None:
    """실행 유형을 전달하고 yield 이벤트를 UI 상태에 반영한다."""
    try:
        result = MedicalService.run_rag_pipeline(pipeline_type)
        if isinstance(result, Iterator):
            for event in result:
                apply_pipeline_event(state, event)
    finally:
        state["worker_finished_monotonic"] = monotonic()


def sync_rag_pipeline_future() -> bool:
    """백그라운드 작업 결과와 마지막 단계 시간을 세션 상태에 반영한다."""
    state = get_rag_pipeline_state()
    future = st.session_state.get("rag_pipeline_future")
    if state["state"] != "running" or future is None or not future.done():
        return False

    final_step = max(state.get("current_step", 1), 1)
    finish_step_timer(state, final_step, state.get("worker_finished_monotonic"))

    try:
        future.result()
        state["state"] = "success"
        state["current_step"] = len(PIPELINE_STEPS)
        state["progress"] = 100
        state["status_message"] = "모든 파이프라인 작업 완료"
        state["error"] = None
        append_pipeline_log(state, "SUCCESS", "파이프라인 작업이 완료되었습니다.", len(PIPELINE_STEPS))
    except Exception as exc:
        state["state"] = "failed"
        state["error"] = str(exc) or exc.__class__.__name__
        append_pipeline_log(state, "ERROR", state["error"], final_step)
    finally:
        state["finished_at"] = datetime.now().isoformat(timespec="seconds")
        st.session_state.rag_pipeline_ui = state
        del st.session_state["rag_pipeline_future"]
    return True


@st.fragment(run_every="1s")
def render_live_pipeline() -> None:
    """yield 이벤트와 단계별 소요시간을 1초마다 갱신한다."""
    if sync_rag_pipeline_future():
        st.rerun()

    state = get_rag_pipeline_state()
    run_state = state["state"]
    current_step = state.get("current_step", 0)
    progress = state.get("progress", 0)
    started_at = state.get("started_at")
    pipeline_started = state.get("pipeline_started_monotonic")
    pipeline_finished = state.get("worker_finished_monotonic")

    total_elapsed = None
    if pipeline_started is not None:
        endpoint = pipeline_finished if pipeline_finished is not None else monotonic()
        total_elapsed = max(0.0, endpoint - pipeline_started)

    if run_state == "running":
        title = "논문 데이터 파이프라인 실행 중"
        badge = '<div class="live-badge"><span class="live-pulse"></span>LIVE PROCESSING</div>'
        progress_class = "running"
        summary = PIPELINE_STEPS[max(current_step, 1) - 1][0]
        summary_meta = f"{progress}% · 전체 {format_elapsed(total_elapsed)}"
    elif run_state == "success":
        title = "논문 데이터 파이프라인 완료"
        badge = '<div class="live-badge" style="background:#effbf7;color:#127052;">COMPLETED</div>'
        progress_class = "success"
        summary = "모든 작업이 정상적으로 완료되었습니다."
        summary_meta = f"총 소요시간 {format_elapsed(total_elapsed)}"
    elif run_state == "failed":
        title = "논문 데이터 파이프라인 실패"
        badge = '<div class="live-badge" style="background:#fff0f0;color:#b83232;">FAILED</div>'
        progress_class = "failed"
        summary = "실행 중 오류가 발생했습니다."
        summary_meta = f"실패까지 {format_elapsed(total_elapsed)}"
    else:
        title = "논문 데이터 파이프라인 실행 대기"
        badge = '<div class="live-badge" style="background:#f2f4f7;color:#6b788c;">READY</div>'
        progress_class = ""
        summary = "논문 데이터 불러오기를 눌러 시작하세요."
        summary_meta = "아직 실행 기록이 없습니다."

    started_label = started_at.replace("T", " ") if started_at else "-"
    st.markdown(
        f"""
        <div class="panel-header">
            <div><div class="panel-title">{title}</div>
            <div class="panel-caption">시작 시간 {started_label}</div></div>
            {badge}
        </div>
        <div class="pipeline-summary"><strong>{summary}</strong><span>{summary_meta}</span></div>
        <div class="pipeline-progress"><div class="pipeline-progress-bar {progress_class}" style="width:{progress}%;"></div></div>
        """,
        unsafe_allow_html=True,
    )

    for index, (step_title, step_detail) in enumerate(PIPELINE_STEPS, start=1):
        elapsed_label = format_elapsed(get_step_elapsed(state, index))
        if run_state == "success" or (run_state == "running" and index < current_step):
            step_state, state_label = "done", f"완료 · {elapsed_label}"
        elif run_state == "running" and index == current_step:
            step_state, state_label = "running", f"처리 중 · {elapsed_label}"
        elif run_state == "failed" and index < current_step:
            step_state, state_label = "done", f"완료 · {elapsed_label}"
        elif run_state == "failed" and index == max(current_step, 1):
            step_state, state_label = "failed", f"실패 · {elapsed_label}"
        elif run_state == "failed":
            step_state, state_label = "waiting", "중단 · --:--"
        else:
            step_state, state_label = "waiting", "대기 · --:--"
        render_pipeline_step(index, step_title, step_detail, step_state, state_label)

    if run_state == "failed":
        st.error(f"파이프라인 오류: {state.get('error') or '알 수 없는 오류'}")


def start_rag_pipeline(pipeline_type: int) -> None:
    """동일한 UI 상태로 신규 수집 또는 실패 데이터 재처리를 시작한다."""
    started_at = datetime.now().isoformat(timespec="seconds")
    started_monotonic = monotonic()
    pipeline_label = "논문 데이터 불러오기" if pipeline_type == 1 else "RAG 데이터화 재시도"
    pipeline_job = {
        "state": "running",
        "pipeline_type": pipeline_type,
        "current_step": 1,
        "progress": 10,
        "status_message": "API에서 논문 데이터 수집·정제·청킹 중",
        "pipeline_started_monotonic": started_monotonic,
        "worker_finished_monotonic": None,
        "step_timings": {
            1: {
                "started_at": started_monotonic,
                "finished_at": None,
                "elapsed": 0.0,
            }
        },
        "logs": [],
        "started_at": started_at,
        "finished_at": None,
        "error": None,
    }
    append_pipeline_log(pipeline_job, "INFO", f"{pipeline_label} 작업을 시작했습니다.")
    st.session_state.rag_pipeline_ui = pipeline_job
    st.session_state.rag_pipeline_future = get_rag_pipeline_executor().submit(
        run_rag_pipeline_job,
        pipeline_job,
        pipeline_type,
    )


@st.dialog("파이프라인 실행 로그", width="large")
def show_pipeline_logs() -> None:
    """현재 세션의 최근 파이프라인 실행 로그를 모달로 표시한다."""
    state = get_rag_pipeline_state()
    state_labels = {
        "idle": "실행 대기",
        "running": "실행 중",
        "success": "완료",
        "failed": "실패",
    }
    type_labels = {1: "논문 데이터 불러오기", 2: "RAG 데이터화 재시도"}

    info_col, type_col = st.columns(2)
    with info_col:
        st.metric("실행 상태", state_labels.get(state.get("state"), "실행 대기"))
    with type_col:
        st.metric("실행 유형", type_labels.get(state.get("pipeline_type"), "실행 기록 없음"))

    logs = list(state.get("logs", []))
    if not logs:
        st.info("표시할 파이프라인 실행 로그가 없습니다.")
        return

    st.dataframe(
        logs,
        hide_index=True,
        use_container_width=True,
        height=360,
        column_config={
            "시간": st.column_config.TextColumn("시간", width="small"),
            "레벨": st.column_config.TextColumn("레벨", width="small"),
            "단계": st.column_config.TextColumn("단계", width="medium"),
            "메시지": st.column_config.TextColumn("메시지", width="large"),
        },
    )
    if state.get("state") == "running":
        st.info("파이프라인이 실행 중입니다. 모달을 다시 열면 최신 로그를 확인할 수 있습니다.")
# Header
header_left, header_right = st.columns([5, 1.25], vertical_alignment="top")
with header_left:
    st.markdown(
        '<p class="page-subtitle">의료 논문의 수집부터 엔티티·관계 추출, 벡터 데이터화와 품질 검증까지 하나의 화면에서 관리합니다.</p>',
        unsafe_allow_html=True,
    )
with header_right:
    st.markdown(
        '<div class="status-badge"><span class="status-dot"></span>SYSTEM READY</div>',
        unsafe_allow_html=True,
    )


# Database overview
st.markdown('<div class="section-label">Database overview</div>', unsafe_allow_html=True)
metric_cols = st.columns(4, gap="medium")
with metric_cols[0]:
    render_metric_card("저장된 논문", f"{MOCK_STATS['paper_count']:,}", "중복 제거 후 저장된 원문 기준", "▤")
with metric_cols[1]:
    render_metric_card("추출 엔티티", f"{MOCK_STATS['entity_count']:,}", "질병 · 증상 · 약물 · 해부학 용어", "◇")
with metric_cols[2]:
    render_metric_card("지식 관계", f"{MOCK_STATS['relation_count']:,}", "검증 완료된 엔티티 연결 수", "⌘")
with metric_cols[3]:
    render_metric_card("활성 데이터 버전", MOCK_STATS["active_version"], "Production 컬렉션 기준", "↗")


# Live pipeline and RAG quality
st.markdown('<div class="section-label">Live operations</div>', unsafe_allow_html=True)
pipeline_col, quality_col = st.columns([1.75, 1], gap="medium")
with pipeline_col:
    with st.container(border=True, key="pipeline_status_card"):
        render_live_pipeline()

with quality_col:
    with st.container(border=True, key="quality_metrics_card"):
        st.markdown(
            """
            <div class="panel-header">
                <div>
                    <div class="panel-title">RAG 품질 지표</div>
                    <div class="panel-caption">최근 테스트 세트 기준 오답률</div>
                </div>
                <div class="live-badge" style="background:#eef3ff;color:#3157bf;">LATEST RUN</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.markdown(
            f"""
            <div class="quality-wrap">
                <div class="donut"><div class="donut-inner">
                    <div class="donut-value">{MOCK_ERROR['error_rate']}%</div>
                    <div class="donut-label">RAG 오답률</div>
                </div></div>
            </div>
            <div class="quality-grid">
                <div class="quality-stat"><div class="quality-stat-label">테스트 문항</div><div class="quality-stat-value">{MOCK_ERROR['total_tests']:,}건</div></div>
                <div class="quality-stat"><div class="quality-stat-label">오답 문항</div><div class="quality-stat-value">{MOCK_ERROR['wrong_answers']:,}건</div></div>
                <div class="quality-stat"><div class="quality-stat-label">이전 대비</div><div class="quality-stat-value delta-good">↓ {abs(MOCK_ERROR['change_from_previous'])}%p</div></div>
                <div class="quality-stat"><div class="quality-stat-label">품질 상태</div><div class="quality-stat-value" style="color:#17a673;">정상</div></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

# Primary actions
st.markdown('<div class="section-label quick-actions-label">Quick actions</div>', unsafe_allow_html=True)
action_cols = st.columns(3, gap="medium")
pipeline_state = get_rag_pipeline_state()
is_pipeline_running = pipeline_state["state"] == "running"

with action_cols[0]:
    with st.container(key="action_card_load"):
        load_card_title = "논문 데이터 처리 중..." if is_pipeline_running else "논문 데이터 불러오기"
        load_card_label = f"**{load_card_title}**\n\n등록된 외부 소스에서 최신 의료 논문과 메타데이터를 수집합니다."
        if st.button(
            load_card_label,
            key="load_paper_data",
            use_container_width=True,
            disabled=is_pipeline_running,
        ):
            start_rag_pipeline(1)
            st.toast("논문 데이터 파이프라인을 시작했습니다.", icon="📚")
            st.rerun()

with action_cols[1]:
    with st.container(key="action_card_retry"):
        retry_card_title = "RAG 데이터 재처리 중..." if is_pipeline_running else "RAG 데이터화 재시도"
        retry_card_label = f"**{retry_card_title}**\n\n실패하거나 보류된 데이터를 대상으로 동일한 파이프라인을 다시 실행합니다."
        if st.button(
            retry_card_label,
            key="retry_rag_data",
            use_container_width=True,
            disabled=is_pipeline_running,
        ):
            start_rag_pipeline(2)
            st.toast("RAG 데이터 재처리를 시작했습니다.", icon="🔄")
            st.rerun()

with action_cols[2]:
    with st.container(key="action_card_logs"):
        if st.button(
            "**파이프라인 로그 확인**\n\n단계별 상태 이벤트와 완료·실패 기록을 확인합니다.",
            key="open_pipeline_logs",
            use_container_width=True,
        ):
            show_pipeline_logs()
