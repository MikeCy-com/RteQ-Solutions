import unittest

from notification_policy import notification_email_eligible, notification_preferences


class NotificationPreferenceTests(unittest.TestCase):
    def test_defaults_keep_in_app_and_disable_email(self):
        self.assertEqual(notification_preferences({}), {"in_app": True, "email": False, "push": False})

    def test_explicit_preferences_are_respected(self):
        self.assertEqual(
            notification_preferences({"notification_preferences": {"in_app": False, "email": True}}),
            {"in_app": False, "email": True, "push": False},
        )

    def test_only_boolean_false_disables_in_app_and_only_true_enables_email(self):
        self.assertEqual(
            notification_preferences({"notification_preferences": {"in_app": None, "email": "yes"}}),
            {"in_app": True, "email": False, "push": False},
        )

    def test_transactional_email_requires_verified_active_portal_membership_and_opt_in(self):
        user = {
            "status": "active",
            "email_verified": True,
            "email": "customer@example.test",
            "roles": ["customer"],
            "customer_ids": ["cust-1"],
            "notification_preferences": {"email": True},
        }
        self.assertTrue(notification_email_eligible(user, "cust-1", ["cust-1"]))
        self.assertFalse(notification_email_eligible({**user, "email_verified": False}, "cust-1", ["cust-1"]))
        self.assertFalse(notification_email_eligible({**user, "status": "disabled"}, "cust-1", ["cust-1"]))
        self.assertFalse(notification_email_eligible({**user, "roles": ["customer", "finance"]}, "cust-1", ["cust-1"]))
        self.assertFalse(notification_email_eligible(user, "cust-2", ["cust-1"]))
        self.assertFalse(notification_email_eligible(user, "cust-1", []))
        self.assertFalse(notification_email_eligible(user, "cust-1", ["cust-1"], contact_email_allowed=False))
        self.assertFalse(notification_email_eligible({**user, "notification_preferences": {"email": False}}, "cust-1", ["cust-1"]))


if __name__ == "__main__":
    unittest.main()
