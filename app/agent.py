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


def ollama_model_name() -> str | None:
    return os.getenv("OLLAMA_MODEL")


def _chat(
    messages: list[dict[str, str]],
    *,
    structured: bool = False,
    response_format: dict[str, Any] | None = None,
) -> dict[str, Any]:
    model = ollama_model_name()
    if not model:
        raise RuntimeError("Ollama is not enabled")
    payload: dict[str, Any] = {
        "model": model,
        "stream": False,
        "think": "low" if model.startswith("gpt-oss") else False,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages],
    }
    ollama_url = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    if ollama_url != "https://ollama.com":
        payload["keep_alive"] = os.getenv("OLLAMA_KEEP_ALIVE", "30m")
        payload["options"] = {"temperature": 0.25, "num_predict": 140}
    if response_format is not None:
        payload["format"] = response_format
    elif structured:
        payload["format"] = {
            "type": "object",
            "properties": {"message": {"type": "string"}},
            "required": ["message"],
        }
    headers = {"Content-Type": "application/json"}
    if os.getenv("OLLAMA_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['OLLAMA_API_KEY']}"
    request = urllib.request.Request(
        ollama_url + "/api/chat",
        data=json.dumps(payload).encode(),
        headers=headers,
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read())


def validate_workflow_answer(question: dict[str, Any], answer: Any) -> tuple[bool, str | None]:
    """Use the configured model to judge whether an answer meaningfully answers the field."""
    is_blank = answer is None or answer == "" or answer == []
    if not model_name() or is_blank:
        return True, None
    if os.getenv("AI_VALIDATE_ANSWERS", os.getenv("OLLAMA_VALIDATE_ANSWERS", "1")).lower() not in {"1", "true", "yes"}:
        return True, None

    instruction = f"""Judge whether the volunteer's answer is a meaningful, plausible answer to the current question.

Question: {question['prompt']}
Expected input type: {question['type']}
Required: {question.get('required', False)}
Answer: {json.dumps(answer, ensure_ascii=False)}

Mark invalid when the answer is random text, gibberish, unrelated, only filler, an obvious placeholder, internally inconsistent, clearly fabricated, or clearly not the requested kind of information. Apply this judgment to text, dates, times, single selections, and multi-selections. For a name, accept real names from any language and common punctuation, but reject strings that do not plausibly function as a person's name. For an email, reject keyboard mashing, random filler, and obvious throwaway placeholders in the local part even when the address is syntactically valid; accept plausible personal or organizational addresses, but do not claim to verify ownership. For descriptions and notes, accept brief answers if they address the question. For predefined choices, accept allowed selections unless they conflict with the question. Do not reject merely because an answer is unusual or unverifiable.

If invalid, write one warm, concise retry message that explains what is needed and asks the same question again. Do not mention AI, validation, databases, or rules.

Return only a JSON object in this exact shape, without markdown or commentary:
{{"valid": true, "retry_message": null}}
or
{{"valid": false, "retry_message": "A warm retry question specific to this field."}}"""
    try:
        # Some Ollama Cloud Qwen variants do not consistently support the
        # structured `format` parameter. Request JSON in the prompt and parse
        # it defensively instead so validation works across local and cloud.
        result = _chat([{"role": "user", "content": instruction}])
        raw_decision = result["message"]["content"].strip()
        if raw_decision.startswith("```"):
            raw_decision = raw_decision.removeprefix("```json").removeprefix("```")
            raw_decision = raw_decision.removesuffix("```").strip()
        object_start = raw_decision.find("{")
        object_end = raw_decision.rfind("}")
        if object_start < 0 or object_end < object_start:
            raise ValueError("The model did not return a JSON decision")
        decision = json.loads(raw_decision[object_start : object_end + 1])
        if decision["valid"] is True:
            return True, None
        retry = str(decision.get("retry_message") or "That answer doesn't seem to fit. Could you try again?").strip()
        if len(retry) > 300:
            retry = "That answer doesn't seem to fit. Could you try again?"
        return False, retry
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return False, "The Ollama AI service could not authenticate. Please ask the demo owner to update the Ollama API key."
        if exc.code == 403:
            return False, "This Ollama Cloud model is not enabled for the current account. The demo owner needs to select an available model or upgrade the Ollama plan."
        if exc.code == 404:
            return False, "The configured Ollama model is not available. Please ask the demo owner to check the model setting."
        if exc.code == 429:
            return False, "The Ollama AI service has reached its current usage limit. Please try again later."
        return False, f"The Ollama AI service returned an HTTP {exc.code} error. Please try again shortly."
    except (urllib.error.URLError, TimeoutError):
        return False, "The Ollama AI service could not be reached. Please try again shortly."
    except Exception:
        return False, f"I couldn't verify that answer. {question['prompt']}"


def shape_question(question: dict[str, Any], previous_answer: str | None = None) -> str:
    """Use the model for a conversational bridge while preserving the exact question."""
    default_dynamic = "1" if os.getenv("OLLAMA_API_KEY") else "0"
    dynamic_questions = os.getenv("AI_DYNAMIC_QUESTIONS", os.getenv("OLLAMA_DYNAMIC_QUESTIONS", default_dynamic)).lower() in {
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
    except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError, RuntimeError, ValueError, Exception):
        transition = "Thanks for sharing that." if previous_answer else "Let's get started."
        return f"{transition} {question['prompt']}"


def open_conversation_reply(messages: list[dict[str, str]], message: str) -> str:
    if not ollama_model_name():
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
        raise RuntimeError(f"The Ollama model is unavailable: {exc}") from exc
