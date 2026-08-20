from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agent import model_name, open_conversation_reply, shape_question
from .questionnaire import (
    Session,
    extract_volunteer_name,
    load_questionnaire,
    make_summary,
    normalize_answer,
)


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)
CONFIG = load_questionnaire()

app = FastAPI(title="StreetCare Outreach Agent API", version="0.1.0")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


class CreateSessionRequest(BaseModel):
    timezone: str = "America/New_York"
    account_info: dict[str, str] = Field(default_factory=dict)


class AnswerRequest(BaseModel):
    question_id: str
    answer: Any = None
    other_text: str | None = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


def session_path(session_id: str) -> Path:
    if not session_id.replace("-", "").isalnum():
        raise HTTPException(400, "Invalid session ID")
    return DATA_DIR / f"{session_id}.json"


def save_session(session: Session) -> None:
    session_path(session.id).write_text(json.dumps(session.to_dict(), indent=2), encoding="utf-8")


def get_session(session_id: str) -> Session:
    path = session_path(session_id)
    if not path.exists():
        raise HTTPException(404, "Session not found")
    return Session.from_dict(json.loads(path.read_text(encoding="utf-8")))


def response_for(session: Session) -> dict[str, Any]:
    question = session.next_question(CONFIG)
    if question is None and session.phase == "questionnaire":
        session.phase = "conversation"
        save_session(session)
    display_question = None
    if question:
        display_question = dict(question)
        previous_answer = next(
            (message["content"] for message in reversed(session.messages) if message["role"] == "user"),
            None,
        )
        display_question["prompt"] = shape_question(question, previous_answer)
    return {
        "session_id": session.id,
        "phase": session.phase,
        "question": display_question,
        "progress": session.progress(CONFIG),
        "summary": make_summary(session) if session.phase != "questionnaire" else None,
    }


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/v1/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "ollama_model": model_name() or "disabled"}


@app.get("/api/v1/questionnaire")
def questionnaire() -> dict[str, Any]:
    return CONFIG


@app.post("/api/v1/sessions")
def create_session(request: CreateSessionRequest) -> dict[str, Any]:
    session = Session(
        id=str(uuid.uuid4()),
        questionnaire_version=CONFIG["version"],
        created_at=datetime.now(timezone.utc).isoformat(),
        timezone=request.timezone,
    )
    for question in CONFIG["questions"]:
        account_field = question.get("account_field")
        if account_field and request.account_info.get(account_field):
            session.answers[question["id"]] = request.account_info[account_field]
    session.messages.append({"role": "assistant", "content": CONFIG["intro"]})
    save_session(session)
    return {**response_for(session), "intro": CONFIG["intro"]}


@app.get("/api/v1/sessions/{session_id}")
def read_session(session_id: str) -> dict[str, Any]:
    session = get_session(session_id)
    return {**response_for(session), "answers": session.answers, "messages": session.messages}


@app.post("/api/v1/sessions/{session_id}/answers")
def answer_question(session_id: str, request: AnswerRequest) -> dict[str, Any]:
    session = get_session(session_id)
    current = session.next_question(CONFIG)
    if current is None:
        raise HTTPException(409, "Questionnaire is already complete")
    if request.question_id != current["id"]:
        raise HTTPException(409, f"Expected answer for {current['id']}")
    try:
        answer = normalize_answer(current, request.answer)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    captured_answers = {current["id"]: answer}
    if current["id"] == "volunteer_first_name" and isinstance(answer, str):
        captured_answers = extract_volunteer_name(answer)
    other_field_by_question = {
        "assistance_types": "assistance_other",
        "follow_up_types": "follow_up_other",
    }
    other_field = other_field_by_question.get(current["id"])
    if other_field and isinstance(answer, list) and "Other" in answer:
        other_text = (request.other_text or "").strip()
        if not other_text:
            raise HTTPException(422, "Please describe the Other selection.")
        captured_answers[other_field] = other_text
    session.answers.update(captured_answers)
    session.messages.extend([
        {"role": "assistant", "content": current["prompt"]},
        {"role": "user", "content": str(answer)},
    ])
    save_session(session)
    return {**response_for(session), "captured_answers": captured_answers}


@app.post("/api/v1/sessions/{session_id}/messages")
def chat(session_id: str, request: ChatRequest) -> dict[str, str]:
    session = get_session(session_id)
    if session.phase == "questionnaire":
        raise HTTPException(409, "Complete the questionnaire before open conversation")
    try:
        reply = open_conversation_reply(session.messages, request.message)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    session.messages.extend([
        {"role": "user", "content": request.message},
        {"role": "assistant", "content": reply},
    ])
    save_session(session)
    return {"reply": reply}
