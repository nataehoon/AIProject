import streamlit as st
import extra_streamlit_components as stx
from services.member_service import MemberService

st.markdown(
    """
    <style>
    [data-testid="stSidebarNavItems"] span {
        font-size:16px!important;
        font-weight:500!important;
        color:#31333f;
    }

    @media (min-width:769px) {
        section[data-testid="stSidebar"][aria-expanded="false"] {
            width:72px!important;
            min-width:72px!important;
            max-width:72px!important;
            flex:0 0 72px!important;
            transform:translateX(0)!important;
            border-right:1px solid #e5eaf0;
            box-shadow:none!important;
        }
        section[data-testid="stSidebar"][aria-expanded="false"]
        [data-testid="stSidebarContent"] {
            width:72px!important;
            padding-right:10px!important;
            padding-left:10px!important;
            overflow:hidden!important;
            scrollbar-gutter:auto!important;
        }
        section[data-testid="stSidebar"][aria-expanded="false"]
        [data-testid="stSidebarHeader"] {
            height:3.5rem!important;
            justify-content:center!important;
            margin-bottom:.65rem!important;
        }
        section[data-testid="stSidebar"][aria-expanded="false"]
        [data-testid="stLogoSpacer"] {
            display:none!important;
        }
        section[data-testid="stSidebar"][aria-expanded="false"]
        [data-testid="stSidebarCollapseButton"] {
            display:inline-flex!important;
            visibility:visible!important;
            margin-left:0!important;
        }
        section[data-testid="stSidebar"][aria-expanded="false"]
        [data-testid="stSidebarCollapseButton"] [data-testid="stIconMaterial"] {
            transform:rotate(180deg);
        }
        section[data-testid="stSidebar"][aria-expanded="false"]
        [data-testid="stSidebarNavLink"] {
            justify-content:center!important;
            gap:0!important;
            min-height:2.75rem;
            margin:.3rem 0!important;
            padding:.55rem 0!important;
        }
        section[data-testid="stSidebar"][aria-expanded="false"]
        [data-testid="stSidebarNavLink"] > span:last-child {
            display:none!important;
        }
        section[data-testid="stSidebar"][aria-expanded="false"]
        [data-testid="stSidebarNavLink"] > span:first-child {
            display:inline-flex!important;
            align-items:center;
            justify-content:center;
            font-size:1.05rem!important;
        }
        section[data-testid="stSidebar"][aria-expanded="false"]
        [data-testid="stSidebarUserContent"] {
            display:none!important;
        }
        body:has(section[data-testid="stSidebar"][aria-expanded="false"])
        [data-testid="stExpandSidebarButton"] {
            display:none!important;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,  # HTML 및 내부 CSS 스타일 시트 렌더링 허용
)
if "cookie" not in st.session_state:
    st.session_state.cookie = stx.CookieManager()

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False


def _has_valid_profile(profile) -> bool:
    """하위 페이지에서 사용할 수 있는 로그인 프로필인지 확인한다."""
    return profile is not None and getattr(profile, "id", None) is not None


def _restore_user_profile():
    """새로고침 요청의 쿠키에서 사용자 세션을 동기적으로 복원한다."""
    token = st.context.cookies.get("access_token")
    cached_profile = st.session_state.get("user_profile")
    cached_token = st.session_state.get("authenticated_access_token")

    if token:
        if token == cached_token and _has_valid_profile(cached_profile):
            return cached_profile

        profile = MemberService.login_by_token(token)
        if _has_valid_profile(profile):
            st.session_state.user_profile = profile
            st.session_state.authenticated_access_token = token
            st.session_state.logged_in = True
            return profile

        st.session_state.logged_in = False
        st.session_state.pop("user_profile", None)
        st.session_state.pop("authenticated_access_token", None)
        return None

    if st.session_state.logged_in and _has_valid_profile(cached_profile):
        return cached_profile

    st.session_state.logged_in = False
    return None

login_page = st.Page("view/login.py", title="로그인", icon="🔒", default=True)
chat_page = st.Page("view/chat.py", title="채팅", icon="💬") #🤖🧑‍⚕️
lobby_page = st.Page("view/lobby.py", title="RAG", icon="🧬", default=True)
file_research_page = st.Page("view/DICOM_Parsing.py", title="파일 분석", icon="🔍")

user_profile = _restore_user_profile()

if _has_valid_profile(user_profile):
    pages = [lobby_page, file_research_page, chat_page]
    pg = st.navigation(pages).run()
else:
    pg = st.navigation([login_page]).run()
