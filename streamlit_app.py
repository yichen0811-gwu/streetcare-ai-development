from __future__ import annotations

import hmac
import html
import os
import uuid
from datetime import date, datetime, time, timezone
from typing import Any

import streamlit as st
from streamlit_geolocation import streamlit_geolocation
from streamlit_mic_recorder import speech_to_text

from app.agent import open_conversation_reply, shape_question, validate_workflow_answer
from app.questionnaire import Session, extract_volunteer_name, load_questionnaire, make_summary, normalize_answer


CONFIG = load_questionnaire()


class AnswerValidationError(ValueError):
    """Raised when Qwen asks the user to answer the current question again."""

st.set_page_config(
    page_title="StreetCare Outreach Companion",
    page_icon="🌿",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    #MainMenu, footer {visibility:hidden}
    .stApp {background:radial-gradient(circle at 15% 5%,#fff9e9 0,transparent 28%),linear-gradient(145deg,#eef3ee,#f4f0e7)}
    .block-container {max-width:820px;min-height:100vh;padding:3.5rem 1.5rem 4.5rem;background-color:#efeae2;background-image:radial-gradient(rgba(60,80,68,.045) 1px,transparent 1px);background-size:18px 18px;box-shadow:0 0 55px rgba(20,61,48,.13);overflow:visible}
    .header-card {position:relative;z-index:10;margin:0 -1.5rem;background:#075e54;padding:16px 72px 16px 20px;box-shadow:0 2px 8px rgba(0,0,0,.18)}
    .header-line {display:flex;align-items:center;gap:12px}
    .header-avatar {width:42px;height:42px;border-radius:50%;display:grid;place-items:center;background:#d9eee7;font-size:21px}
    .header-title {font-weight:750;color:white;font-size:1.02rem}
    .header-subtitle {color:#d8eee9;font-size:.75rem;margin-top:2px}
    .status-dot {display:inline-block;width:7px;height:7px;border-radius:50%;background:#64d894;margin-right:5px}
    .safety {color:#725f3a;background:#fff8dc;padding:8px 12px;font-size:.73rem;margin:0 -1.5rem 1.2rem;text-align:center;border-bottom:1px solid #eadcaf}
    .wa-row {display:flex;width:100%;margin:9px 0;align-items:flex-end;gap:7px;overflow:visible;padding-top:2px;padding-bottom:2px}
    .wa-row.assistant {justify-content:flex-start;padding-right:18%}
    .wa-row.user {justify-content:flex-end;padding-left:18%}
    .wa-avatar {flex:0 0 29px;width:29px;height:29px;border-radius:50%;display:grid;place-items:center;background:#d7ebe3;font-size:14px;margin-bottom:2px}
    .wa-bubble {position:relative;max-width:100%;min-height:38px;padding:10px 13px 11px;border-radius:8px;line-height:1.55;font-size:.94rem;white-space:pre-wrap;overflow-wrap:anywhere;overflow:visible;box-shadow:0 1px 1px rgba(0,0,0,.10)}
    .assistant .wa-bubble {background:#fff;color:#1f2c2a;border-top-left-radius:2px}
    .user .wa-bubble {background:#d9fdd3;color:#1f2c2a;border-top-right-radius:2px}
    .assistant .wa-bubble:before {content:"";position:absolute;left:-7px;top:0;border-top:8px solid #fff;border-left:8px solid transparent}
    .user .wa-bubble:after {content:"";position:absolute;right:-7px;top:0;border-top:8px solid #d9fdd3;border-right:8px solid transparent}
    .wa-section {color:#66756f;font-size:.65rem;text-transform:uppercase;letter-spacing:.07em;font-weight:750;margin-bottom:3px}
    [data-testid="stForm"] {background:transparent;border:0;padding:8px 0}
    .section-label {color:#708078;font-size:.72rem;text-transform:uppercase;letter-spacing:.08em;font-weight:700;margin-bottom:5px}
    .privacy {text-align:center;color:#8c9992;font-size:.72rem;margin-top:12px}
    .access-spacer {height:0}
    .access-title {font-size:1.65rem;font-weight:750;line-height:1.4;color:#19372f;margin:0 0 .6rem;overflow:visible}
    .access-copy {line-height:1.55;color:#52645e;margin-bottom:1rem}
    [class*="st-key-composer_bar_"] {margin-top:8px;padding:4px 6px 2px;background:#f0f2f5;border-radius:15px;border:1px solid #d8dedb;box-shadow:0 5px 16px rgba(20,61,48,.08)}
    [class*="st-key-composer_bar_"] [data-testid="stVerticalBlock"] {gap:0!important}
    [data-testid="stTextInput"] input {background:white;border-radius:18px;border:1px solid #d8dedb;min-height:40px;height:40px;line-height:1.25;padding-top:7px;padding-bottom:7px}
    [class*="st-key-composer_bar_"] button {min-height:40px!important;height:40px!important;padding-top:0!important;padding-bottom:0!important}
    .st-key-header_restart {position:absolute;top:4.2rem;right:max(1rem,calc((100vw - 790px)/2 + 1.5rem));z-index:999}
    .st-key-header_restart button {min-height:42px!important;width:42px!important;border-radius:50%!important;border:1px solid rgba(255,255,255,.45)!important;background:rgba(255,255,255,.12)!important;color:white!important;font-size:1.2rem!important;padding:0!important}
    .composer-hint {text-align:center;color:#708078;font-size:.75rem;margin:.6rem 0 .2rem}
    iframe[title="streamlit_mic_recorder.speech_to_text"] {height:42px!important;margin:0;overflow:visible}
    iframe[title="streamlit_geolocation.streamlit_geolocation"] {min-height:52px!important}
    .location-note {font-size:.76rem;color:#66756f;text-align:center;margin:7px 0}
    @media(max-width:600px){.block-container{padding:3.25rem .8rem 4rem}.header-card,.safety{margin-left:-.8rem;margin-right:-.8rem}.wa-row.assistant{padding-right:8%}.wa-row.user{padding-left:8%}.st-key-header_restart{right:.8rem;top:3.9rem}}
    </style>
    """,
    unsafe_allow_html=True,
)


def secret(name: str, default: str = "") -> str:
    try:
        return str(st.secrets.get(name, default))
    except FileNotFoundError:
        return default


def configure_ai() -> None:
    for name in ("OLLAMA_API_KEY", "OLLAMA_URL", "OLLAMA_MODEL"):
        value = secret(name)
        if value:
            os.environ[name] = value


def require_demo_password() -> None:
    expected = secret("DEMO_PASSWORD")
    if not expected or st.session_state.get("authenticated"):
        return
    st.markdown(
        '<div class="access-spacer"></div><div class="access-title">🌿 StreetCare Companion</div>'
        '<div class="access-copy">This prototype is password protected. Enter the demo password to continue.</div>',
        unsafe_allow_html=True,
    )
    with st.form("access_form"):
        supplied = st.text_input("Demo password", type="password")
        submitted = st.form_submit_button("Continue", use_container_width=True)
    st.caption("Use test information only. Do not enter real outreach records.")
    if submitted:
        if hmac.compare_digest(supplied, expected):
            st.session_state.authenticated = True
            st.rerun()
        st.error("Incorrect demo password.")
    st.stop()


def new_session() -> Session:
    return Session(
        id=str(uuid.uuid4()),
        questionnaire_version=CONFIG["version"],
        created_at=datetime.now(timezone.utc).isoformat(),
        timezone="America/New_York",
        messages=[{"role": "assistant", "content": CONFIG["intro"]}],
    )


def initialize() -> None:
    if "session" not in st.session_state:
        st.session_state.session = new_session()
        st.session_state.ui_messages = [{"role": "assistant", "content": CONFIG["intro"]}]
        st.session_state.prompted_question_id = None


def ensure_question_prompt(session: Session, question: dict[str, Any] | None) -> None:
    if question is None or st.session_state.prompted_question_id == question["id"]:
        return
    previous = next((item["content"] for item in reversed(session.messages) if item["role"] == "user"), None)
    prompt = shape_question(question, previous)
    st.session_state.ui_messages.append({"role": "assistant", "content": prompt, "section": question["section"]})
    st.session_state.prompted_question_id = question["id"]


def answer_label(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(value)
    return str(value) if value not in (None, "") else "Skipped"


def capture_answer(session: Session, question: dict[str, Any], raw: Any) -> None:
    answer = normalize_answer(question, raw)
    valid, retry_message = validate_workflow_answer(question, answer)
    if not valid:
        raise AnswerValidationError(retry_message or "That answer doesn't seem to fit. Could you try again?")
    captured = {question["id"]: answer}
    if question["id"] == "volunteer_first_name" and isinstance(answer, str):
        captured = extract_volunteer_name(answer)
    session.answers.update(captured)
    session.messages.extend(
        [
            {"role": "assistant", "content": question["prompt"]},
            {"role": "user", "content": answer_label(answer)},
        ]
    )
    st.session_state.ui_messages.append({"role": "user", "content": answer_label(answer)})
    st.session_state.prompted_question_id = None
    if session.next_question(CONFIG) is None:
        session.phase = "conversation"
        st.session_state.ui_messages.append(
            {
                "role": "assistant",
                "content": "Thank you — the interaction log is complete. You can review the summary below or continue the conversation.",
            }
        )


def continue_conversation(session: Session, message: str) -> None:
    st.session_state.ui_messages.append({"role": "user", "content": message})
    try:
        reply = open_conversation_reply(session.messages, message)
    except RuntimeError:
        reply = "I’m sorry, the conversation service is temporarily unavailable. Please try again."
    session.messages.extend([{"role": "user", "content": message}, {"role": "assistant", "content": reply}])
    st.session_state.ui_messages.append({"role": "assistant", "content": reply})
    st.rerun()


def render_message(item: dict[str, str]) -> None:
    role = "user" if item["role"] == "user" else "assistant"
    section = html.escape(item.get("section", ""))
    content = html.escape(item["content"])
    avatar = "🌿" if role == "assistant" else ""
    section_html = f'<div class="wa-section">{section}</div>' if section else ""
    avatar_html = f'<div class="wa-avatar">{avatar}</div>' if role == "assistant" else ""
    st.markdown(
        f'<div class="wa-row {role}">{avatar_html}<div class="wa-bubble">{section_html}{content}</div></div>',
        unsafe_allow_html=True,
    )


def message_composer(key: str, placeholder: str) -> tuple[str | None, str | None]:
    with st.container(key=f"composer_bar_{key}"):
        mic_column, text_column = st.columns([1, 7], vertical_alignment="bottom")
        with mic_column:
            voice = speech_to_text(
                language="en",
                start_prompt="🎙️",
                stop_prompt="⏹️",
                just_once=True,
                use_container_width=True,
                key=f"voice_{key}",
            )
        with text_column:
            with st.form(f"composer_{key}", clear_on_submit=True, border=False):
                input_column, send_column = st.columns([7, 1], vertical_alignment="bottom")
                with input_column:
                    typed = st.text_input(
                        "Message",
                        placeholder=placeholder,
                        label_visibility="collapsed",
                        key=f"text_{key}",
                    )
                with send_column:
                    submitted = st.form_submit_button("➤", use_container_width=True)
    return voice, typed if submitted and typed.strip() else None


def show_retry(error: AnswerValidationError) -> None:
    st.session_state.ui_messages.append({"role": "assistant", "content": str(error)})
    st.rerun()


def location_picker(session: Session, question: dict[str, Any]) -> None:
    st.markdown(
        '<div class="location-note">📍 Optional: share your current general location and preview it on the map.</div>',
        unsafe_allow_html=True,
    )
    location = streamlit_geolocation()
    if not isinstance(location, dict):
        return
    latitude = location.get("latitude")
    longitude = location.get("longitude")
    if latitude is None or longitude is None:
        return
    general_latitude = round(float(latitude), 4)
    general_longitude = round(float(longitude), 4)
    st.map([{"lat": general_latitude, "lon": general_longitude}], zoom=14, use_container_width=True)
    st.caption("Only rounded, neighborhood-level coordinates will be submitted.")
    if st.button("Use this location", key="use_current_location", type="primary", use_container_width=True):
        capture_answer(
            session,
            question,
            f"Pinned general location: {general_latitude}, {general_longitude}",
        )
        st.rerun()


def structured_question_input(question: dict[str, Any]) -> tuple[Any, bool, bool]:
    kind = question["type"]
    qid = question["id"]
    if kind == "multi_select":
        value = st.multiselect("Choose one or more", question["options"], key=f"input_{qid}")
    elif kind == "single_select":
        value = st.radio("Choose one", question["options"], index=None, key=f"input_{qid}")
    elif kind == "date":
        value = st.date_input("Date", value=date.today(), key=f"input_{qid}").isoformat()
    elif kind == "time":
        selected = st.time_input("Approximate time", value=time(12, 0), key=f"input_{qid}")
        value = selected.strftime("%H:%M")
    skipped = False
    left, right = st.columns([3, 1])
    with left:
        submitted = st.form_submit_button("Send", use_container_width=True)
    with right:
        if not question.get("required"):
            skipped = st.form_submit_button("Skip", use_container_width=True)
    return value, submitted, skipped


configure_ai()
require_demo_password()
initialize()
session: Session = st.session_state.session
question = session.next_question(CONFIG)
ensure_question_prompt(session, question)

st.markdown(
    """
    <div class="header-card">
      <div class="header-line"><div class="header-avatar">🌿</div><div>
        <div class="header-title">StreetCare Companion</div>
        <div class="header-subtitle"><span class="status-dot"></span>online · outreach support</div>
      </div></div>
    </div>
    <div class="safety"><strong>Prototype demo</strong> · Use test information only. Do not enter real names, contact details, or sensitive outreach information.</div>
    """,
    unsafe_allow_html=True,
)

if st.button("↻", key="header_restart", help="Start a new test session"):
    st.session_state.session = new_session()
    st.session_state.ui_messages = [{"role": "assistant", "content": CONFIG["intro"]}]
    st.session_state.prompted_question_id = None
    st.rerun()

for item in st.session_state.ui_messages:
    render_message(item)

if session.phase == "questionnaire" and question:
    text_kinds = {"text", "email", "tel", "location", "textarea"}
    if question["type"] in text_kinds:
        if question["id"] == "interaction_location":
            try:
                location_picker(session, question)
            except AnswerValidationError as exc:
                show_retry(exc)
        if not question.get("required"):
            st.markdown('<div class="composer-hint">Type a reply below, or skip this optional question.</div>', unsafe_allow_html=True)
            if st.button("Skip this question", key=f'skip_{question["id"]}', use_container_width=True):
                try:
                    capture_answer(session, question, "")
                except AnswerValidationError as exc:
                    show_retry(exc)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.rerun()
        else:
            st.markdown('<div class="composer-hint">Reply using the message box below.</div>', unsafe_allow_html=True)
        voice_reply, typed_reply = message_composer(
            question["id"],
            "Type your reply…",
        )
        if voice_reply:
            try:
                capture_answer(session, question, voice_reply)
            except AnswerValidationError as exc:
                show_retry(exc)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.rerun()
        if typed_reply:
            try:
                capture_answer(session, question, typed_reply)
            except AnswerValidationError as exc:
                show_retry(exc)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.rerun()
    else:
        with st.form(f'question_{question["id"]}', clear_on_submit=True):
            value, submitted, skipped = structured_question_input(question)
            if submitted or skipped:
                try:
                    capture_answer(session, question, "" if skipped else value)
                except AnswerValidationError as exc:
                    show_retry(exc)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.rerun()
else:
    st.subheader("Interaction summary")
    st.code(make_summary(session), language=None)
    voice_message, typed_message = message_composer(
        "open_conversation",
        "Message StreetCare Companion…",
    )
    if voice_message:
        continue_conversation(session, voice_message)
    if typed_message:
        continue_conversation(session, typed_message)

st.markdown('<div class="privacy">Demo responses are temporary and may be cleared at any time.</div>', unsafe_allow_html=True)
