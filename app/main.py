from __future__ import annotations

import json
import hmac
import os
import secrets
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agent import model_name, open_conversation_reply, shape_question, validate_workflow_answer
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


def env_flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).lower() in {"1", "true", "yes"}


PUBLIC_DEMO_MODE = env_flag("PUBLIC_DEMO_MODE")
PUBLIC_DEMO_PASSWORD = os.getenv("PUBLIC_DEMO_PASSWORD")
if PUBLIC_DEMO_MODE and not PUBLIC_DEMO_PASSWORD:
    raise RuntimeError("PUBLIC_DEMO_PASSWORD is required when PUBLIC_DEMO_MODE is enabled")
DEMO_AUTH_TOKEN = secrets.token_urlsafe(32)
DEMO_COOKIE_NAME = "streetcare_demo_access"
DEMO_COOKIE_MAX_AGE = max(300, int(os.getenv("DEMO_COOKIE_MAX_AGE", "43200")))
DEMO_MAX_SESSIONS = max(1, int(os.getenv("DEMO_MAX_SESSIONS", "200")))
DEMO_RATE_LIMIT = max(1, int(os.getenv("DEMO_RATE_LIMIT", "120")))
DEMO_RATE_WINDOW_SECONDS = max(1, int(os.getenv("DEMO_RATE_WINDOW_SECONDS", "60")))
MEMORY_SESSIONS: OrderedDict[str, Session] = OrderedDict()
MEMORY_LOCK = Lock()
REQUEST_TIMES: defaultdict[str, deque[float]] = defaultdict(deque)
RATE_LIMIT_LOCK = Lock()

app = FastAPI(
    title="StreetCare Outreach Agent API",
    version="0.1.0",
    docs_url=None if PUBLIC_DEMO_MODE else "/docs",
    redoc_url=None if PUBLIC_DEMO_MODE else "/redoc",
    openapi_url=None if PUBLIC_DEMO_MODE else "/openapi.json",
)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.middleware("http")
async def protect_public_demo(request: Request, call_next):
    if not PUBLIC_DEMO_MODE or not request.url.path.startswith("/api/"):
        return await call_next(request)

    forwarded_ip = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for")
    client_ip = (forwarded_ip or (request.client.host if request.client else "unknown")).split(",")[0].strip()
    current_time = time.monotonic()
    with RATE_LIMIT_LOCK:
        request_times = REQUEST_TIMES[client_ip]
        cutoff = current_time - DEMO_RATE_WINDOW_SECONDS
        while request_times and request_times[0] < cutoff:
            request_times.popleft()
        if len(request_times) >= DEMO_RATE_LIMIT:
            return JSONResponse(
                status_code=429,
                content={"detail": "Public demo request limit reached. Please wait a minute and try again."},
                headers={"Retry-After": str(DEMO_RATE_WINDOW_SECONDS)},
            )
        request_times.append(current_time)

    public_auth_paths = {"/api/v1/demo/login", "/api/v1/demo/status"}
    if request.url.path not in public_auth_paths:
        supplied_token = request.cookies.get(DEMO_COOKIE_NAME, "")
        if not hmac.compare_digest(supplied_token, DEMO_AUTH_TOKEN):
            return JSONResponse(status_code=401, content={"detail": "Demo password required"})

    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


class CreateSessionRequest(BaseModel):
    timezone: str = "America/New_York"
    account_info: dict[str, str] = Field(default_factory=dict)


class AnswerRequest(BaseModel):
    question_id: str
    answer: Any = None
    other_text: str | None = Field(default=None, max_length=1000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class DemoLoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


def session_path(session_id: str) -> Path:
    if not session_id.replace("-", "").isalnum():
        raise HTTPException(400, "Invalid session ID")
    return DATA_DIR / f"{session_id}.json"


def save_session(session: Session) -> None:
    if PUBLIC_DEMO_MODE:
        with MEMORY_LOCK:
            MEMORY_SESSIONS[session.id] = Session.from_dict(session.to_dict())
            MEMORY_SESSIONS.move_to_end(session.id)
            while len(MEMORY_SESSIONS) > DEMO_MAX_SESSIONS:
                MEMORY_SESSIONS.popitem(last=False)
        return
    session_path(session.id).write_text(json.dumps(session.to_dict(), indent=2), encoding="utf-8")


def get_session(session_id: str) -> Session:
    if PUBLIC_DEMO_MODE:
        with MEMORY_LOCK:
            session = MEMORY_SESSIONS.get(session_id)
            if session is None:
                raise HTTPException(404, "Session not found or expired")
            MEMORY_SESSIONS.move_to_end(session_id)
            return Session.from_dict(session.to_dict())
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
        "public_demo": PUBLIC_DEMO_MODE,
    }


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/v1/demo/status")
def demo_status(request: Request) -> dict[str, bool]:
    if not PUBLIC_DEMO_MODE:
        return {"public_demo": False, "authenticated": True}
    supplied_token = request.cookies.get(DEMO_COOKIE_NAME, "")
    return {
        "public_demo": True,
        "authenticated": hmac.compare_digest(supplied_token, DEMO_AUTH_TOKEN),
    }


@app.post("/api/v1/demo/login")
def demo_login(payload: DemoLoginRequest, request: Request) -> JSONResponse:
    if not PUBLIC_DEMO_MODE:
        return JSONResponse({"authenticated": True, "public_demo": False})
    if not hmac.compare_digest(payload.password, PUBLIC_DEMO_PASSWORD or ""):
        raise HTTPException(401, "Incorrect demo password")
    forwarded_protocol = request.headers.get("x-forwarded-proto", request.url.scheme)
    response = JSONResponse({"authenticated": True, "public_demo": True})
    response.set_cookie(
        key=DEMO_COOKIE_NAME,
        value=DEMO_AUTH_TOKEN,
        max_age=DEMO_COOKIE_MAX_AGE,
        httponly=True,
        secure=forwarded_protocol.split(",")[0].strip() == "https",
        samesite="strict",
    )
    return response


@app.get("/api/v1/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "ollama_model": model_name() or "disabled",
        "public_demo": PUBLIC_DEMO_MODE,
        "storage": "memory" if PUBLIC_DEMO_MODE else "local_json",
    }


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
            try:
                session.answers[question["id"]] = normalize_answer(
                    question,
                    request.account_info[account_field],
                )
            except ValueError as exc:
                raise HTTPException(422, f"Invalid {account_field}: {exc}") from exc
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
    if len(json.dumps(request.answer, default=str).encode("utf-8")) > 8000:
        raise HTTPException(413, "Answer is too large")
    current = session.next_question(CONFIG)
    if current is None:
        raise HTTPException(409, "Questionnaire is already complete")
    if request.question_id != current["id"]:
        raise HTTPException(409, f"Expected answer for {current['id']}")
    try:
        answer = normalize_answer(current, request.answer)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    answer_is_valid, retry_message = validate_workflow_answer(current, answer)
    if not answer_is_valid:
        raise HTTPException(422, retry_message or "That answer doesn't seem to fit. Could you try again?")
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
