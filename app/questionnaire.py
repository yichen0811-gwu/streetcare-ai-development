from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent


def load_questionnaire() -> dict[str, Any]:
    return json.loads((ROOT / "questionnaire.json").read_text(encoding="utf-8"))


def question_is_visible(question: dict[str, Any], answers: dict[str, Any]) -> bool:
    condition = question.get("show_if")
    if not condition:
        return True
    answer = answers.get(condition["question_id"])
    if "equals" in condition:
        return answer == condition["equals"]
    if "contains" in condition:
        return isinstance(answer, list) and condition["contains"] in answer
    return False


def normalize_answer(question: dict[str, Any], value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
    if question["type"] == "date" and isinstance(value, str) and value.lower() == "today":
        return date.today().isoformat()
    if question["type"] == "multi_select":
        if isinstance(value, str):
            value = [part.strip() for part in value.split(",") if part.strip()]
        if not isinstance(value, list):
            raise ValueError("Choose one or more options.")
        allowed = set(question.get("options", []))
        invalid = [item for item in value if item not in allowed]
        if invalid:
            raise ValueError(f"Unknown option: {invalid[0]}")
    if question["type"] == "single_select" and value not in question.get("options", []):
        raise ValueError("Choose one of the available options.")
    if question["type"] == "email" and value and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value):
        raise ValueError("Enter a valid email address.")
    if question.get("required") and (value is None or value == "" or value == []):
        raise ValueError("This question is required.")
    return value


def extract_volunteer_name(value: str) -> dict[str, str]:
    """Extract first and last name when a volunteer answers with a full name.

    The questionnaire is English and treats the first token as the first name.
    A single-token answer remains first-name-only so the workflow asks for a
    last name next.
    """
    cleaned = re.sub(
        r"^(?:my name is|i am|i'm|this is)\s+",
        "",
        value.strip(),
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"[,.]+$", "", cleaned).strip()
    parts = cleaned.split()
    if not parts:
        return {}
    result = {"volunteer_first_name": parts[0]}
    if len(parts) > 1:
        result["volunteer_last_name"] = " ".join(parts[1:])
    return result


@dataclass
class Session:
    id: str
    questionnaire_version: str
    created_at: str
    timezone: str
    answers: dict[str, Any] = field(default_factory=dict)
    messages: list[dict[str, str]] = field(default_factory=list)
    phase: str = "questionnaire"

    def next_question(self, config: dict[str, Any]) -> dict[str, Any] | None:
        for question in config["questions"]:
            if question["id"] not in self.answers and question_is_visible(question, self.answers):
                return question
        return None

    def progress(self, config: dict[str, Any]) -> dict[str, int]:
        visible = [q for q in config["questions"] if question_is_visible(q, self.answers)]
        answered = sum(q["id"] in self.answers for q in visible)
        return {"answered": answered, "total": len(visible)}

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "questionnaire_version": self.questionnaire_version,
            "created_at": self.created_at,
            "timezone": self.timezone,
            "answers": self.answers,
            "messages": self.messages,
            "phase": self.phase,
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Session":
        return cls(**value)


def make_summary(session: Session) -> str:
    answers = session.answers
    assistance = ", ".join(answers.get("assistance_types", [])) or "Not recorded"
    lines = [
        "Interaction log complete.",
        f"Date and time: {answers.get('interaction_date', 'Not recorded')} {answers.get('interaction_time', '')} ({session.timezone})",
        f"Location: {answers.get('interaction_location', 'Not recorded')}",
        f"Person: {answers.get('person_description', 'Not recorded')}",
        f"Assistance provided: {assistance}",
        f"Follow-up needed: {answers.get('follow_up_needed', 'Not recorded')}",
    ]
    if answers.get("follow_up_needed") == "Yes":
        lines.append(f"Follow-up type: {', '.join(answers.get('follow_up_types', []))}")
        lines.append(f"Urgency: {answers.get('follow_up_urgency', 'Not recorded')}")
    return "\n".join(lines)
