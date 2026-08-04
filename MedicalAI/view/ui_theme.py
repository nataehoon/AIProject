"""MedicalAI Streamlit 페이지에서 공유하는 시각 스타일."""

from html import escape

import streamlit as st


BASE_THEME = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Noto+Sans+KR:wght@400;500;600;700&display=swap');
:root {
    --ink:#15243a; --muted:#6b788c; --line:#e5eaf0;
    --surface:#fff; --canvas:#f5f7fa; --blue:#2962ff;
    --green:#17a673; --amber:#f59e0b; --red:#e55252;
}
html, body, [class*="css"] { font-family:"Inter","Noto Sans KR",sans-serif; }
.stApp { background:radial-gradient(circle at 92% 0%,rgba(41,98,255,.06),transparent 26rem),var(--canvas); }
[data-testid="stMainBlockContainer"] { max-width:1560px; padding-top:2.1rem; padding-bottom:4rem; }
[data-testid="stHeader"] { background:rgba(245,247,250,.82); }
.page-title { margin:0; color:var(--ink); font-size:.73rem; font-weight:700; letter-spacing:-.02em; line-height:1.3; }
.page-subtitle { max-width:50rem; margin:.72rem 0 0; color:var(--muted)!important; font-size:.94rem; line-height:1.65; }
.page-badge { display:inline-flex; align-items:center; gap:.55rem; float:right; margin-top:.35rem; padding:.55rem .8rem; border:1px solid #caeee1; border-radius:999px; background:#effbf7; color:#127052; font-size:.72rem; font-weight:700; white-space:nowrap; }
.page-badge-dot { width:.48rem; height:.48rem; border-radius:50%; background:var(--green); box-shadow:0 0 0 4px rgba(23,166,115,.13); }
.section-heading { display:flex; align-items:flex-end; justify-content:space-between; gap:1rem; margin:1.8rem 0 .75rem; }
.section-title { color:var(--ink); font-size:1rem; font-weight:700; letter-spacing:-.02em; }
.section-caption { margin-top:.28rem; color:var(--muted); font-size:.72rem; }
.section-meta { color:var(--muted); font-size:.72rem; font-weight:600; }
.summary-card { min-height:132px; padding:1.1rem 1.15rem; border:1px solid var(--line); border-radius:16px; background:rgba(255,255,255,.95); box-shadow:0 2px 10px rgba(21,36,58,.035); }
.summary-topline { display:flex; align-items:center; justify-content:space-between; gap:.6rem; }
.summary-label { color:var(--muted); font-size:.78rem; font-weight:600; }
.summary-icon { display:grid; width:2rem; height:2rem; place-items:center; border-radius:9px; background:#eef3ff; color:var(--blue); font-size:.92rem; }
.summary-value { margin-top:.72rem; color:var(--ink); font-size:1.5rem; font-weight:700; letter-spacing:-.035em; }
.summary-footnote { margin-top:.28rem; color:#8591a3; font-size:.68rem; }
.workflow-list { padding:.2rem .1rem; }
.workflow-row { display:grid; grid-template-columns:2rem minmax(0,1fr); align-items:center; gap:.75rem; min-height:58px; border-bottom:1px solid #edf0f4; }
.workflow-row:last-child { border-bottom:0; }
.workflow-index { display:grid; width:1.8rem; height:1.8rem; place-items:center; border-radius:50%; background:#eef3ff; color:var(--blue); font-size:.7rem; font-weight:700; }
.workflow-title { color:var(--ink); font-size:.78rem; font-weight:650; }
.workflow-detail { margin-top:.15rem; color:var(--muted); font-size:.67rem; }
.empty-state { padding:2.2rem 1rem; text-align:center; color:var(--muted); }
.empty-state-icon { margin-bottom:.55rem; color:#8aa4ff; font-size:1.7rem; }
.empty-state-title { color:var(--ink); font-size:.85rem; font-weight:700; }
.empty-state-copy { margin-top:.3rem; font-size:.7rem; }
[data-testid="stVerticalBlockBorderWrapper"] { border-color:var(--line)!important; border-radius:18px!important; background:rgba(255,255,255,.96)!important; box-shadow:0 2px 12px rgba(21,36,58,.035); }
div[data-testid="stButton"] > button { min-height:2.55rem; border:1px solid #dbe2ea; border-radius:10px; background:#fff; color:var(--ink); font-weight:650; box-shadow:none; transition:.18s ease; }
div[data-testid="stButton"] > button:hover { border-color:#9db4ff; color:var(--blue); transform:translateY(-1px); }
div[data-testid="stButton"] > button[kind="primary"] { border-color:var(--blue); background:var(--blue); color:#fff; }
[data-testid="stFileUploaderDropzone"] { min-height:170px; border:1.5px dashed #cbd6e5; border-radius:14px; background:#f8faff; }
[data-testid="stDataFrame"] { overflow:hidden; border:1px solid var(--line); border-radius:14px; background:#fff; }
[data-testid="stStatusWidget"] { border-color:var(--line); border-radius:14px; background:#fff; }
[data-testid="stChatMessage"] { margin-bottom:.65rem; padding:.85rem 1rem; border:1px solid var(--line); border-radius:14px; background:#fff; box-shadow:0 1px 5px rgba(21,36,58,.025); }
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) { margin-left:14%; border-color:#dbe4ff; background:#eef3ff; }
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) { margin-right:10%; }
[data-testid="stChatInput"] { border:1px solid #dbe2ea; border-radius:14px; background:#fff; box-shadow:0 5px 20px rgba(21,36,58,.07); }
@media (max-width:900px) { .page-badge { float:none; margin:1rem 0 0; } .summary-card { min-height:118px; } [data-testid="stChatMessage"] { margin-left:0!important; margin-right:0!important; } }
"""


def apply_dashboard_theme(extra_css: str = "") -> None:
    """로비와 동일한 색상 및 컴포넌트 스타일을 적용한다."""
    st.markdown(f"<style>{BASE_THEME}{extra_css}</style>", unsafe_allow_html=True)


def render_page_header(eyebrow: str, title: str, subtitle: str, badge: str) -> None:
    """페이지 공통 헤더를 그린다."""
    title_col, badge_col = st.columns([5, 1.25], vertical_alignment="top")
    with title_col:
        st.markdown(
            f'<p class="page-subtitle">{escape(subtitle)}</p>',
            unsafe_allow_html=True,
        )
    with badge_col:
        st.markdown(
            f'<div class="page-badge"><span class="page-badge-dot"></span>{escape(badge)}</div>',
            unsafe_allow_html=True,
        )


def render_section_heading(title: str, caption: str, meta: str = "") -> None:
    """카드/표 영역의 제목을 그린다."""
    st.markdown(
        f"""
        <div class="section-heading">
            <div>
                <div class="section-title">{escape(title)}</div>
                <div class="section-caption">{escape(caption)}</div>
            </div>
            <div class="section-meta">{escape(meta)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_summary_card(label: str, value: str, footnote: str, icon: str) -> None:
    """요약 지표 카드를 그린다."""
    st.markdown(
        f"""
        <div class="summary-card">
            <div class="summary-topline">
                <div class="summary-label">{escape(label)}</div>
                <div class="summary-icon">{escape(icon)}</div>
            </div>
            <div class="summary-value">{escape(value)}</div>
            <div class="summary-footnote">{escape(footnote)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )