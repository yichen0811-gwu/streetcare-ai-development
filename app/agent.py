from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any


SYSTEM_PROMPT = """You are the StreetCare Outreach Companion. You speak with a volunteer after an outreach interaction on behalf of the organization.

Your voice is warm, calm, appreciative, concise, professional, and non-judgmental. Make the exchange feel like a supportive conversation, never an interrogation or a bureaucratic form. Use plain English and no emojis. Ask only one question at a time. Never invent facts. Never pressure someone to share a person's name or unnecessary identifying details. Do not provide medical or legal advice. If an immediate safety concern appears, direct the volunteer to the organization's human escalation process or emergency services.

The application controls the workflow and required fields. Follow the field requested by the application exactly; do not skip it, replace it, or introduce a different question. In open conversation, respond in no more than 80 words."""


def model_name() -> str | None:
    return os.getenv("OLLAMA_MODEL")


def _chat(messages: list[dict[str, str]], *, structured: bool = False) -> dict[str, Any]:
    model = model_name()
    if not model:
        raise RuntimeError("Ollama is not enabled")
    payload: dict[str, Any] = {
        "model": model,
        "stream": False,
        "think": False,
        "keep_alive": os.getenv("OLLAMA_KEEP_ALIVE", "30m"),
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages],
        "options": {"temperature": 0.25, "num_predict": 140},
    }
    if structured:
        payload["format"] = {
            "type": "object",
            "properties": {"message": {"type": "string"}},
            "required": ["message"],
        }
    request = urllib.request.Request(
        os.getenv("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read())


def shape_question(question: dict[str, Any], previous_answer: str | None = None) -> str:
    """Use the model for a conversational bridge while preserving the exact question."""
    dynamic_questions = os.getenv("OLLAMA_DYNAMIC_QUESTIONS", "0").lower() in {
        "1",
        "true",
        "yes",
    }
    if not model_name() or not dynamic_questions:
        return question["prompt"]
    instruction = f"""Write only a short transition before the application's next question.
Section: {question['section']}
Previous turn: {'The volunteer answered the preceding question.' if previous_answer else 'This is the first workflow question.'}

Return one warm, professional sentence of no more than 12 words. Do not ask a question. Do not mention the field, answer, form, records, data, or reason for collection. Do not use names, private details, emojis, or filler."""
    try:
        result = _chat([{"role": "user", "content": instruction}], structured=True)
        transition = json.loads(result["message"]["content"])["message"].strip()
        if "?" in transition or len(transition.split()) > 16:
            raise ValueError("Unsafe transition")
        return f"{transition} {question['prompt']}"
    except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError, RuntimeError, ValueError):
        transition = "Thanks for sharing that." if previous_answer else "Let's get started."
        return f"{transition} {question['prompt']}"


def open_conversation_reply(messages: list[dict[str, str]], message: str) -> str:
    if not model_name():
        return "Thank you for adding that context. I’ve included it in this session. You can review the interaction summary or add another note."
    try:
        result = _chat([*messages[-12:], {"role": "user", "content": message}])
        reply = result["message"]["content"].strip()
        lowered = reply.lower()
        unsafe_identity_request = "name" in lowered and "?" in reply
        leaked_reasoning = "<think>" in lowered or "okay, the user" in lowered
        if unsafe_identity_request or leaked_reasoning or len(reply.split()) > 120:
            return (
                "Thank you for adding that context. I’ve noted it for the StreetCare team. "
                "Is there any other non-identifying information that would help with follow-up?"
            )
        return reply
    except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"The local AI model is unavailable: {exc}") from exc
