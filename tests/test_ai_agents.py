"""Smoke tests for the seven role-based agents."""
import unittest

from core.ai_agents import AGENTS, run_agent


class RoleAgentTests(unittest.TestCase):
    def test_all_seven_agents_return_a_plan(self):
        self.assertEqual(len(AGENTS), 7)
        for key in AGENTS:
            with self.subTest(agent=key):
                result = run_agent(key, "إطلاق منصة لإدارة المشاريع")
                self.assertTrue(result["steps"])
                self.assertTrue(result["questions"])
                self.assertIn("Rule-based", result["mode"])

    def test_unknown_agent_is_rejected(self):
        with self.assertRaises(ValueError):
            run_agent("unknown", "مهمة تجريبية")

    def test_empty_brief_is_rejected(self):
        with self.assertRaises(ValueError):
            run_agent("ceo", "  ")

    def test_optional_provider_success_is_marked_as_unverified_draft(self):
        class MockProvider:
            name = "groq"
            model = "free-model"

            def generate(self, brief):
                return {
                    "summary": "خطة LLM",
                    "deliverables": ["خطوة معتمدة للمراجعة"],
                    "assumptions": ["افتراض واحد"],
                    "risks": ["خطر واحد"],
                    "questions": ["هل تم التأكيد؟"],
                    "provenance": {"source": "model_draft"},
                }

        result = run_agent("ceo", "إطلاق منصة لإدارة المشاريع", MockProvider())
        self.assertEqual(result["provider"], "groq")
        self.assertEqual(result["mode"], "LLM")
        self.assertIn("غير متحقق", result["notice"])


if __name__ == "__main__":
    unittest.main()
