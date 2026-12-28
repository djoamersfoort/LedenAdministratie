from unittest.mock import patch

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import (
    Client,
    RequestFactory,
    SimpleTestCase,
    TestCase,
    override_settings,
)
from django.urls import reverse

from LedenAdministratie import recaptcha
from LedenAdministratie.models import Setting
from LedenAdministratie.views import SettingsView


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    RECAPTCHA_SITE_KEY="site-key",
    RECAPTCHA_SECRET_KEY="secret-key",
)
class ContactViewTests(TestCase):
    def setUp(self):
        self.url = reverse("contact")
        self.sent_url = reverse("contact_sent")
        patcher = patch("LedenAdministratie.recaptcha.verify", return_value=True)
        self.verify = patcher.start()
        self.addCleanup(patcher.stop)

    def submit(self, **kwargs):
        data = {
            "first_name": "Henk",
            "last_name": "Jansen",
            "email": "henk@example.com",
            "message": "Mag ik een keer langskomen?",
            "consent": "on",
            "recaptcha": "token",
        }
        return self.client.post(self.url, data | kwargs)

    def test_form_is_public(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'data-recaptcha-key="site-key"')
        self.assertContains(response, "recaptcha/api.js?render=site-key")
        self.assertNotContains(response, "secret-key")

    @override_settings(RECAPTCHA_SITE_KEY="")
    def test_recaptcha_is_not_loaded_without_key(self):
        self.assertNotContains(self.client.get(self.url), "<script")

    def test_message_is_sent_to_configured_address(self):
        Setting.objects.create(name="contact_form_email", value="contact@example.com")
        self.assertRedirects(self.submit(), self.sent_url)

        self.verify.assert_called_once_with("token", "contact")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["contact@example.com"])
        self.assertEqual(message.reply_to, ["henk@example.com"])
        self.assertEqual(message.from_email, settings.EMAIL_SENDER)
        self.assertEqual(message.subject, "Contactformulier: Henk Jansen")
        self.assertIn("Mag ik een keer langskomen?", message.body)

    def test_recipient_falls_back_to_sender_if_not_configured(self):
        for value in (None, ""):
            with self.subTest(value=value):
                mail.outbox.clear()
                Setting.objects.update_or_create(
                    name="contact_form_email", defaults={"value": value}
                )
                self.submit()
                self.assertEqual(mail.outbox[0].to, [settings.EMAIL_SENDER])

    def test_recipient_can_be_changed_on_settings_page(self):
        data = {
            "invoice_amount_year": "175.00",
            "invoice_amount_year_senior": "215.00",
            "invoice_amount_day": "6.00",
            "invoice_amount_month": "14.50",
            "invoice_amount_sponsor": "150.00",
            "welcome_pdf_location": "https://example.com/welcome.pdf",
            "contact_form_email": "new@example.com",
        }
        request = RequestFactory().post("/settings/", data)
        request.user = get_user_model().objects.create_superuser("admin")
        request.user.is_verified = lambda: True
        self.assertEqual(SettingsView.as_view()(request).status_code, 302)

        request.method = "GET"
        response = SettingsView.as_view()(request).render()
        self.assertContains(response, 'value="new@example.com"')

        self.submit()
        self.assertEqual(mail.outbox[0].to, ["new@example.com"])

    def test_required_fields(self):
        for field in ("first_name", "last_name", "email", "message", "consent"):
            with self.subTest(field=field):
                response = self.submit(**{field: ""})
                self.assertIn(field, response.context["form"].errors)
        self.assertEqual(mail.outbox, [])
        self.verify.assert_not_called()

    def test_newlines_in_name_cannot_inject_headers(self):
        self.submit(first_name="Henk\r\nBcc: victim@example.com")
        self.assertEqual(
            mail.outbox[0].subject,
            "Contactformulier: Henk Bcc: victim@example.com Jansen",
        )
        self.assertEqual(mail.outbox[0].recipients(), [settings.EMAIL_SENDER])

    def test_rejected_recaptcha_keeps_message(self):
        self.verify.return_value = False
        response = self.submit()
        self.assertContains(response, "of u een mens bent")
        self.assertContains(response, "Mag ik een keer langskomen?")
        self.assertEqual(mail.outbox, [])

    def test_failed_mail_is_reported(self):
        with patch("LedenAdministratie.views.Utils.send_email", return_value=False):
            response = self.submit()
        self.assertContains(response, "kon niet worden verzonden")
        self.assertContains(response, "Mag ik een keer langskomen?")

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(self.url, {}).status_code, 403)


@override_settings(RECAPTCHA_SECRET_KEY="secret-key")
@patch("LedenAdministratie.recaptcha.requests.post")
class RecaptchaTests(SimpleTestCase):
    def test_result(self, post):
        valid = {"success": True, "action": "contact", "score": 0.9}
        for result, expected in (
            (valid, True),
            (valid | {"score": 0.1}, False),
            (valid | {"action": "other"}, False),
            ({"success": False, "error-codes": ["timeout-or-duplicate"]}, False),
        ):
            with self.subTest(result=result):
                post.return_value.json.return_value = result
                self.assertIs(recaptcha.verify("token", "contact"), expected)
        self.assertEqual(
            post.call_args.kwargs["data"],
            {"secret": "secret-key", "response": "token"},
        )

    def test_missing_token(self, post):
        self.assertFalse(recaptcha.verify("", "contact"))
        post.assert_not_called()

    def test_unreachable(self, post):
        post.side_effect = requests.ConnectionError
        self.assertFalse(recaptcha.verify("token", "contact"))

    def test_missing_key_is_only_allowed_in_development(self, post):
        with override_settings(RECAPTCHA_SECRET_KEY="", DEBUG=False):
            self.assertFalse(recaptcha.verify("token", "contact"))
        with override_settings(RECAPTCHA_SECRET_KEY="", DEBUG=True):
            self.assertTrue(recaptcha.verify("token", "contact"))
        post.assert_not_called()
