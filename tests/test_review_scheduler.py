from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from review_scheduler import build_review_schedule, select_daily_review


class ReviewSchedulerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)

    def test_prioritizes_wrong_and_never_reviewed_then_caps_daily_queue(self) -> None:
        records = [
            {
                "uuid": f"u{i}",
                "display_id": f"R{i}",
                "category": f"类别{i % 2}",
                "date_label": "2026-12-01",
                "redo_status": "未重做",
            }
            for i in range(1, 7)
        ]
        attempts = [
            {
                "record_uuid": "u1",
                "verdict": "错误",
                "created_at": self.now - timedelta(hours=2),
            },
            {
                "record_uuid": "u2",
                "verdict": "正确",
                "created_at": self.now - timedelta(days=1),
            },
        ]

        schedule = build_review_schedule(records, attempts, now=self.now)
        selected, backlog = select_daily_review(schedule, limit=3)

        self.assertEqual(len(selected), 3)
        self.assertEqual(backlog, 3)
        self.assertEqual(selected[0]["uuid"], "u1")
        self.assertEqual(selected[0]["review_reason"], "上次重做错误")
        self.assertGreaterEqual(len({row["category"] for row in selected}), 2)

    def test_correct_streak_uses_spaced_intervals(self) -> None:
        record = [
            {
                "uuid": "u1",
                "display_id": "R1",
                "category": "漏分号",
                "date_label": "2026-12-01",
                "redo_status": "√ 已重做",
            }
        ]
        attempts = [
            {
                "record_uuid": "u1",
                "verdict": "正确",
                "created_at": self.now - timedelta(days=4),
            },
            {
                "record_uuid": "u1",
                "verdict": "正确",
                "created_at": self.now - timedelta(days=8),
            },
        ]

        schedule = build_review_schedule(record, attempts, now=self.now)

        self.assertEqual(schedule[0]["streak"], 2)
        self.assertEqual(schedule[0]["interval_days"], 3)
        self.assertTrue(schedule[0]["due_now"])
        self.assertIn("间隔到期", schedule[0]["review_reason"])

    def test_correct_question_not_due_is_excluded_from_today(self) -> None:
        record = [
            {
                "uuid": "u1",
                "display_id": "R1",
                "category": "逻辑错误",
                "date_label": "2026-12-01",
                "redo_status": "√ 已重做",
            }
        ]
        attempts = [
            {
                "record_uuid": "u1",
                "verdict": "正确",
                "created_at": self.now - timedelta(hours=3),
            }
        ]

        schedule = build_review_schedule(record, attempts, now=self.now)
        selected, backlog = select_daily_review(schedule, limit=3)

        self.assertFalse(schedule[0]["due_now"])
        self.assertEqual(selected, [])
        self.assertEqual(backlog, 0)
        self.assertIn("1天后到期", schedule[0]["review_reason"])

    def test_eligible_only_skips_due_records_without_codes(self) -> None:
        records = [
            {
                "uuid": "blocked",
                "display_id": "R1",
                "category": "逻辑错误",
                "date_label": "2026-12-01",
                "redo_status": "未重做",
                "student_code": "",
                "correct_code": "",
            },
            {
                "uuid": "eligible",
                "display_id": "R2",
                "category": "循环边界",
                "date_label": "2026-12-01",
                "redo_status": "未重做",
                "student_code": "int main(void){return 1;}",
                "correct_code": "int main(void){return 0;}",
            },
        ]

        schedule = build_review_schedule(records, [], now=self.now)
        selected, backlog = select_daily_review(
            schedule,
            limit=3,
            eligible_only=True,
        )

        self.assertEqual([row["uuid"] for row in selected], ["eligible"])
        self.assertEqual(backlog, 0)


if __name__ == "__main__":
    unittest.main()
