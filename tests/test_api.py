import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main


class ApiFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        main.DATA_DIR = Path(self.temp_dir.name)
        self.client = TestClient(main.app)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_health_and_homepage(self):
        self.assertEqual(self.client.get("/api/v1/health").status_code, 200)
        self.assertIn("StreetCare", self.client.get("/").text)

    def test_complete_no_follow_up_flow(self):
        created = self.client.post(
            "/api/v1/sessions",
            json={"timezone": "America/New_York", "account_info": {}},
        ).json()
        session_id = created["session_id"]
        state = created
        sample_answers = {
            "volunteer_first_name": "Alex",
            "volunteer_last_name": "Rivera",
            "volunteer_email": "alex@example.org",
            "volunteer_phone": "",
            "interaction_date": "2026-08-20",
            "interaction_location": "Journal Square",
            "interaction_time": "10:00",
            "person_description": "Adult requesting food support",
            "assistance_types": ["Food & Water"],
            "items_given": "One care package",
            "additional_notes": "",
            "follow_up_needed": "No",
        }
        while state["question"]:
            question_id = state["question"]["id"]
            response = self.client.post(
                f"/api/v1/sessions/{session_id}/answers",
                json={"question_id": question_id, "answer": sample_answers[question_id]},
            )
            self.assertEqual(response.status_code, 200, response.text)
            state = response.json()
        self.assertEqual(state["phase"], "conversation")
        self.assertIn("Follow-up needed: No", state["summary"])

    def test_full_name_skips_last_name_question(self):
        created = self.client.post(
            "/api/v1/sessions",
            json={"timezone": "America/New_York", "account_info": {}},
        ).json()
        response = self.client.post(
            f"/api/v1/sessions/{created['session_id']}/answers",
            json={
                "question_id": "volunteer_first_name",
                "answer": "My name is Alex Rivera",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        state = response.json()
        self.assertEqual(state["question"]["id"], "volunteer_email")
        self.assertEqual(
            state["captured_answers"],
            {
                "volunteer_first_name": "Alex",
                "volunteer_last_name": "Rivera",
            },
        )

    def test_other_selection_requires_and_captures_detail(self):
        created = self.client.post(
            "/api/v1/sessions",
            json={
                "timezone": "America/New_York",
                "account_info": {
                    "first_name": "Alex",
                    "last_name": "Rivera",
                    "email": "alex@example.org",
                    "phone": "2015550123",
                },
            },
        ).json()
        session_id = created["session_id"]
        answers = {
            "interaction_date": "2026-08-20",
            "interaction_location": "Journal Square",
            "interaction_time": "10:00",
            "person_description": "Adult",
        }
        state = created
        while state["question"]["id"] != "assistance_types":
            question_id = state["question"]["id"]
            state = self.client.post(
                f"/api/v1/sessions/{session_id}/answers",
                json={"question_id": question_id, "answer": answers[question_id]},
            ).json()

        missing_detail = self.client.post(
            f"/api/v1/sessions/{session_id}/answers",
            json={"question_id": "assistance_types", "answer": ["Other"]},
        )
        self.assertEqual(missing_detail.status_code, 422)

        captured = self.client.post(
            f"/api/v1/sessions/{session_id}/answers",
            json={
                "question_id": "assistance_types",
                "answer": ["Other"],
                "other_text": "Transportation support",
            },
        ).json()
        self.assertEqual(captured["question"]["id"], "items_given")
        self.assertEqual(captured["captured_answers"]["assistance_other"], "Transportation support")


if __name__ == "__main__":
    unittest.main()
