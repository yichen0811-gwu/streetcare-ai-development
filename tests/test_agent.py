import json
import unittest
import urllib.error
from unittest.mock import patch

from app.agent import validate_workflow_answer


class AgentValidationTests(unittest.TestCase):
    def test_model_validates_non_text_answers(self):
        question = {
            "id": "assistance_types",
            "prompt": "What support did you provide?",
            "type": "multi_select",
            "required": True,
        }
        model_response = {
            "message": {
                "content": json.dumps(
                    {"valid": False, "retry_message": "Please choose the support that was actually provided."}
                )
            }
        }
        with patch.dict("os.environ", {"OLLAMA_MODEL": "qwen-test"}, clear=False), patch(
            "app.agent._chat", return_value=model_response
        ) as chat:
            valid, retry = validate_workflow_answer(question, ["Food & Water"])
        self.assertFalse(valid)
        self.assertIn("actually provided", retry)
        chat.assert_called_once()

    def test_configured_model_failure_does_not_accept_answer(self):
        question = {
            "id": "person_description",
            "prompt": "Describe the person you met.",
            "type": "textarea",
            "required": True,
        }
        with patch.dict("os.environ", {"OLLAMA_MODEL": "qwen-test"}, clear=False), patch(
            "app.agent._chat", side_effect=RuntimeError("offline")
        ):
            valid, retry = validate_workflow_answer(question, "Adult requesting support")
        self.assertFalse(valid)
        self.assertIn("couldn't verify", retry)
        self.assertIn(question["prompt"], retry)

    def test_validator_accepts_qwen_json_code_fence(self):
        question = {
            "id": "volunteer_first_name",
            "prompt": "What name should I use for you?",
            "type": "text",
            "required": True,
        }
        model_response = {
            "message": {
                "content": '```json\n{"valid": false, "retry_message": "Could you share a plausible name?"}\n```'
            }
        }
        with patch.dict("os.environ", {"OLLAMA_MODEL": "qwen-test"}, clear=False), patch(
            "app.agent._chat", return_value=model_response
        ):
            valid, retry = validate_workflow_answer(question, "qwerty")
        self.assertFalse(valid)
        self.assertEqual(retry, "Could you share a plausible name?")

    def test_authentication_error_has_actionable_message(self):
        question = {
            "id": "volunteer_first_name",
            "prompt": "What name should I use for you?",
            "type": "text",
            "required": True,
        }
        http_error = urllib.error.HTTPError(
            "https://ollama.com/api/chat", 401, "Unauthorized", {}, None
        )
        with patch.dict("os.environ", {"OLLAMA_MODEL": "qwen3.5:cloud"}, clear=False), patch(
            "app.agent._chat", side_effect=http_error
        ):
            valid, retry = validate_workflow_answer(question, "Alex")
        self.assertFalse(valid)
        self.assertIn("API key", retry)

    def test_subscription_error_is_not_reported_as_bad_key(self):
        question = {
            "id": "volunteer_first_name",
            "prompt": "What name should I use for you?",
            "type": "text",
            "required": True,
        }
        http_error = urllib.error.HTTPError(
            "https://ollama.com/api/chat", 403, "Forbidden", {}, None
        )
        with patch.dict("os.environ", {"OLLAMA_MODEL": "qwen3.5:397b"}, clear=False), patch(
            "app.agent._chat", side_effect=http_error
        ):
            valid, retry = validate_workflow_answer(question, "Alex")
        self.assertFalse(valid)
        self.assertIn("upgrade", retry)
        self.assertNotIn("API key", retry)


if __name__ == "__main__":
    unittest.main()
