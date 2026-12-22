from __future__ import annotations

import unittest
from collections import Counter

from practice_templates import (
    TEMPLATES,
    select_template,
    templates_for_category,
    validate_template,
)


class PracticeTemplateTests(unittest.TestCase):
    def test_covers_all_fifteen_categories_with_two_templates_each(self) -> None:
        counts = Counter(template.category for template in TEMPLATES)

        self.assertEqual(len(TEMPLATES), 30)
        self.assertEqual(len(counts), 15)
        self.assertTrue(all(count == 2 for count in counts.values()))

    def test_all_templates_pass_compile_and_runtime_validation(self) -> None:
        failures = {}
        for template in TEMPLATES:
            result = validate_template(template)
            if not result["ok"]:
                failures[template.id] = result["issues"]

        self.assertEqual(failures, {})

    def test_select_template_avoids_previous_code(self) -> None:
        templates = templates_for_category("漏分号")
        second = select_template(
            "漏分号",
            previous_code=templates[0].wrong_code,
            seed=0,
        )

        self.assertIsNotNone(second)
        self.assertNotEqual(second.id, templates[0].id)


if __name__ == "__main__":
    unittest.main()
