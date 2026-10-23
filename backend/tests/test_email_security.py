import unittest

from email_delivery import account_action_link, account_email_content, public_app_url, smtp_settings
from email_retry import retry_delay_seconds, retries_exhausted
from email_tokens import email_action_token_digest, new_email_action_token


class EmailSecurityTests(unittest.TestCase):
    def test_action_token_is_high_entropy_and_only_digest_is_persisted(self):
        first = new_email_action_token()
        second = new_email_action_token()
        self.assertGreaterEqual(len(first), 40)
        self.assertNotEqual(first, second)
        self.assertNotEqual(first, email_action_token_digest(first))
        self.assertEqual(email_action_token_digest(first), email_action_token_digest(first))

    def test_smtp_configuration_requires_secure_relay_and_valid_sender(self):
        base = {
            "SMTP_HOST": "relay.example.test",
            "SMTP_FROM": "RTEQ <accounts@example.test>",
            "APP_ORIGIN": "https://portal.example.test",
        }
        self.assertEqual(smtp_settings(base).security, "starttls")
        self.assertEqual(smtp_settings({**base, "SMTP_SECURITY": "ssl", "SMTP_PORT": "465"}).port, 465)
        self.assertIsNone(smtp_settings({**base, "SMTP_SECURITY": "none"}))
        self.assertIsNone(smtp_settings({**base, "SMTP_USER": "relay-user"}))
        self.assertIsNone(smtp_settings({**base, "SMTP_FROM": "not-an-email"}))

    def test_account_links_keep_tokens_in_the_fragment(self):
        env = {"PUBLIC_APP_URL": "https://portal.example.test", "SMTP_HOST": "relay", "SMTP_FROM": "accounts@example.test"}
        self.assertEqual(account_action_link("/verify-email", "opaque", env), "https://portal.example.test/verify-email#token=opaque")
        self.assertEqual(account_action_link("/quote-response", "opaque", env), "https://portal.example.test/quote-response#token=opaque")
        self.assertEqual(public_app_url({"PUBLIC_APP_URL": "javascript:alert(1)"}), "")
        self.assertEqual(public_app_url({"PUBLIC_APP_URL": "http://localhost:3000"}), "http://localhost:3000")
        self.assertEqual(public_app_url({"PUBLIC_APP_URL": "http://portal.example.test"}), "")

    def test_mail_content_escapes_html_and_supports_both_languages(self):
        subject, text, html = account_email_content("verify", "<script>", "https://portal.example.test/verify#token=x")
        self.assertIn("Verify your RTEQ OS", subject)
        self.assertIn("<script>", text)
        self.assertNotIn("<script>", html)
        greek = account_email_content("reset", "Όνομα", "https://portal.example.test/reset#token=x", "el")
        self.assertIn("Επαναφορά", greek[0])

    def test_transactional_notice_email_has_no_action_link_expiry_copy(self):
        _, text, html = account_email_content("notification", "Customer", "https://portal.example.test/portal")
        self.assertNotIn("expires", text.lower())
        self.assertNotIn("expires", html.lower())
        self.assertIn("profile settings", text)
        greek = account_email_content("notification", "Πελάτης", "https://portal.example.test/portal", "el")
        self.assertNotIn("λήγει", greek[2])

    def test_quote_email_discloses_pending_tax_and_does_not_create_order(self):
        _, text, html = account_email_content("sales_quote", "Buyer", "https://portal.example.test/quote-response#token=x")
        self.assertIn("before VAT", text)
        self.assertIn("does not create an order", text)
        self.assertIn("does not create an order", html)
        greek = account_email_content("sales_quote", "Αγοραστής", "https://portal.example.test/quote-response#token=x", "el")
        self.assertIn("ΦΠΑ", greek[1])
        self.assertIn("δεν δημιουργεί παραγγελία", greek[1])

    def test_email_retry_schedule_is_exponential_and_bounded(self):
        self.assertEqual([retry_delay_seconds(n) for n in (1, 2, 3, 4)], [15, 30, 60, 120])
        self.assertEqual(retry_delay_seconds(20), 3600)
        self.assertFalse(retries_exhausted(7))
        self.assertTrue(retries_exhausted(8))
        self.assertTrue(retries_exhausted(9))


if __name__ == "__main__":
    unittest.main()
