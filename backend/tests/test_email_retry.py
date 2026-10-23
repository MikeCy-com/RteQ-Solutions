import unittest
from datetime import datetime, timedelta, timezone

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from email_retry import MAX_MANUAL_NOTIFICATION_RETRIES, manual_notification_retry_allowed


class ManualEmailRetryTests(unittest.TestCase):
    def setUp(self):
        self.current = datetime(2026, 10, 23, tzinfo=timezone.utc)
        self.job = {
            "kind": "notification",
            "state": "dead",
            "manual_retry_count": 0,
            "token_expires_at": self.current + timedelta(days=1),
        }

    def test_unexpired_dead_customer_notice_is_retryable(self):
        self.assertTrue(manual_notification_retry_allowed(self.job, self.current))

    def test_account_action_emails_require_fresh_user_requested_link(self):
        for kind in ("verify", "reset"):
            with self.subTest(kind=kind):
                self.assertFalse(manual_notification_retry_allowed({**self.job, "kind": kind}, self.current))

    def test_live_jobs_are_not_manual_retries(self):
        for state in ("pending", "retry", "sending", "sent", "expired", "cancelled"):
            with self.subTest(state=state):
                self.assertFalse(manual_notification_retry_allowed({**self.job, "state": state}, self.current))

    def test_expired_or_unparseable_notice_is_not_retryable(self):
        expired = self.current - timedelta(seconds=1)
        self.assertFalse(manual_notification_retry_allowed({**self.job, "token_expires_at": expired}, self.current))
        self.assertFalse(manual_notification_retry_allowed({**self.job, "token_expires_at": "bad"}, self.current))

    def test_manual_retry_budget_is_bounded(self):
        job = {**self.job, "manual_retry_count": MAX_MANUAL_NOTIFICATION_RETRIES}
        self.assertFalse(manual_notification_retry_allowed(job, self.current))


if __name__ == "__main__":
    unittest.main()
