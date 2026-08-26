import unittest

from app.questionnaire import (
    Session,
    extract_volunteer_name,
    load_questionnaire,
    normalize_answer,
    question_is_visible,
)


class QuestionnaireTests(unittest.TestCase):
    def setUp(self):
        self.config = load_questionnaire()

    def test_follow_up_questions_are_conditional(self):
        question = next(q for q in self.config["questions"] if q["id"] == "follow_up_types")
        self.assertFalse(question_is_visible(question, {"follow_up_needed": "No"}))
        self.assertTrue(question_is_visible(question, {"follow_up_needed": "Yes"}))

    def test_other_detail_question_uses_contains_condition(self):
        question = next(q for q in self.config["questions"] if q["id"] == "assistance_other")
        self.assertFalse(question_is_visible(question, {"assistance_types": ["Food & Water"]}))
        self.assertTrue(question_is_visible(question, {"assistance_types": ["Other"]}))

    def test_multi_select_rejects_unknown_option(self):
        question = next(q for q in self.config["questions"] if q["id"] == "assistance_types")
        with self.assertRaises(ValueError):
            normalize_answer(question, ["Unknown"])

    def test_no_follow_up_completes_without_hidden_questions(self):
        session = Session("test", self.config["version"], "now", "America/New_York")
        for question in self.config["questions"]:
            if question.get("show_if"):
                continue
            session.answers[question["id"]] = "No" if question["id"] == "follow_up_needed" else "value"
        self.assertIsNone(session.next_question(self.config))

    def test_full_name_extracts_first_and_last(self):
        self.assertEqual(
            extract_volunteer_name("My name is Alex Rivera"),
            {
                "volunteer_first_name": "Alex",
                "volunteer_last_name": "Rivera",
            },
        )

    def test_single_name_only_fills_first_name(self):
        self.assertEqual(
            extract_volunteer_name("Alex"),
            {"volunteer_first_name": "Alex"},
        )

    def test_name_rejects_structurally_invalid_values(self):
        question = next(q for q in self.config["questions"] if q["id"] == "volunteer_first_name")
        for value in ("12345", "---", "Alex123"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_answer(question, value)

    def test_name_accepts_international_and_punctuated_names(self):
        question = next(q for q in self.config["questions"] if q["id"] == "volunteer_first_name")
        for value in ("José", "O'Connor", "Anne-Marie", "李雷"):
            with self.subTest(value=value):
                self.assertEqual(normalize_answer(question, value), value)

    def test_email_rejects_structurally_invalid_values(self):
        question = next(q for q in self.config["questions"] if q["id"] == "volunteer_email")
        for value in ("not-an-email", "test@example", "a..b@example.org"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_answer(question, value)


if __name__ == "__main__":
    unittest.main()
