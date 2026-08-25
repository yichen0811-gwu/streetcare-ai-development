from __future__ import annotations

import hmac
import os
import uuid
from datetime import date, datetime, time, timezone
from typing import Any

import streamlit as st

from app.agent import model_name, open_conversation_reply, shape_question, validate_workflow_answer
from app.questionnaire import Session, extract_volunteer_name, load_questionnaire, make_summary, normalize_answer


CONFIG = load_questionnaire()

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
    .block-container {max-width:820px;padding-top:1.25rem;padding-bottom:2rem}
    .header-card {background:#fffefb;border:1px solid #dfe4df;border-radius:24px 24px 0 0;padding:18px 22px;box-shadow:0 16px 50px rgba(20,61,48,.08)}
    .header-title {font-weight:750;color:#19372f;font-size:1.05rem}
    .header-subtitle {color:#708078;font-size:.78rem;margin-top:3px}
    .status-dot {display:inline-block;width:7px;height:7px;border-radius:50%;background:#49a671;margin-right:6px}
    .safety {background:#fff8e8;border:1px solid #eadcaf;color:#6b5b2f;padding:10px 14px;border-radius:0 0 15px 15px;font-size:.82rem;margin-bottom:1rem}
    [data-testid="stChatMessage"] {background:#fffefb;border:1px solid #e4e9e4;border-radius:18px;padding:8px 14px;margin:8px 0}
    [data-testid="stChatMessage"] p {line-height:1.5}
    [data-testid="stForm"] {background:#fffefb;border:1px solid #dfe4df;border-radius:20px;padding:18px}
    .section-label {color:#708078;font-size:.72rem;text-transform:uppercase;letter-spacing:.08em;font-weight:700;margin-bottom:5px}
    .privacy {text-align:center;color:#8c9992;font-size:.72rem;margin-top:12px}
    .model-badge {color:#708078;font-size:.73rem;text-align:right}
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
    st.markdown("## StreetCare Companion")
    st.write("This prototype is password protected. Enter the demo password to continue.")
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
        raise ValueError(retry_message or "That answer doesn't seem to fit. Could you try again?")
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


def question_input(question: dict[str, Any]) -> tuple[Any, bool]:
    kind = question["type"]
    qid = question["id"]
    if kind == "textarea":
        value = st.text_area("Your answer", key=f"input_{qid}", height=100)
    elif kind == "multi_select":
        value = st.multiselect("Choose one or more", question["options"], key=f"input_{qid}")
    elif kind == "single_select":
        value = st.radio("Choose one", question["options"], index=None, key=f"input_{qid}")
    elif kind == "date":
        value = st.date_input("Date", value=date.today(), key=f"input_{qid}").isoformat()
    elif kind == "time":
        selected = st.time_input("Approximate time", value=time(12, 0), key=f"input_{qid}")
        value = selected.strftime("%H:%M")
    else:
        input_type = "default"
        value = st.text_input("Your answer", type=input_type, key=f"input_{qid}")
    skipped = False
    left, right = st.columns([3, 1])
    with left:
        submitted = st.form_submit_button("Send", use_container_width=True)
    with right:
        if not question.get("required"):
            skipped = st.form_submit_button("Skip", use_container_width=True)
    return value, submitted or skipped


configure_ai()
require_demo_password()
initialize()
session: Session = st.session_state.session
question = session.next_question(CONFIG)
ensure_question_prompt(session, question)

st.markdown(
    """
    <div class="header-card">
      <div class="header-title">🌿 StreetCare Companion</div>
      <div class="header-subtitle"><span class="status-dot"></span>Here to help with your outreach log</div>
    </div>
    <div class="safety"><strong>Prototype demo</strong> · Use test information only. Do not enter real names, contact details, or sensitive outreach information.</div>
    """,
    unsafe_allow_html=True,
)

progress = session.progress(CONFIG)
st.progress(progress["answered"] / max(progress["total"], 1), text=f'{progress["answered"]} of {progress["total"]} fields completed')
st.markdown(f'<div class="model-badge">AI: {model_name() or "fallback mode"}</div>', unsafe_allow_html=True)

for item in st.session_state.ui_messages:
    with st.chat_message(item["role"], avatar="🌿" if item["role"] == "assistant" else "👤"):
        if item.get("section"):
            st.markdown(f'<div class="section-label">{item["section"]}</div>', unsafe_allow_html=True)
        st.write(item["content"])

if session.phase == "questionnaire" and question:
    with st.form(f'question_{question["id"]}', clear_on_submit=True):
        value, submitted = question_input(question)
        if submitted:
            try:
                capture_answer(session, question, value)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.rerun()
else:
    st.subheader("Interaction summary")
    st.code(make_summary(session), language=None)
    if message := st.chat_input("Add another note or continue the conversation"):
        st.session_state.ui_messages.append({"role": "user", "content": message})
        with st.chat_message("user", avatar="👤"):
            st.write(message)
        with st.chat_message("assistant", avatar="🌿"):
            with st.spinner("Thinking..."):
                try:
                    reply = open_conversation_reply(session.messages, message)
                except RuntimeError as exc:
                    st.error(str(exc))
                    reply = "I’m sorry, the conversation service is temporarily unavailable. Please try again."
                st.write(reply)
        session.messages.extend([{"role": "user", "content": message}, {"role": "assistant", "content": reply}])
        st.session_state.ui_messages.append({"role": "assistant", "content": reply})
        st.rerun()

if st.button("Start a new test session"):
    st.session_state.session = new_session()
    st.session_state.ui_messages = [{"role": "assistant", "content": CONFIG["intro"]}]
    st.session_state.prompted_question_id = None
    st.rerun()

st.markdown('<div class="privacy">Demo responses are temporary and may be cleared at any time.</div>', unsafe_allow_html=True)
