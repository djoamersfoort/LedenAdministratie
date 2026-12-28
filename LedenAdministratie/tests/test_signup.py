from datetime import date
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

import requests
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from LedenAdministratie import views
from LedenAdministratie.api import ApiV1Smoelenboek, ApiV1SmoelenboekUser
from LedenAdministratie.invoice import InvoiceTool, InvoiceType
from LedenAdministratie.models import Member, MemberType, Setting, Stripcard

User = get_user_model()


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class SignupTestCase(TestCase):
    def setUp(self):
        for slug, name in (("member", "Lid"), ("strippenkaart", "Strippenkaart")):
            MemberType.objects.create(slug=slug, display_name=name)
        for name, value in (
            ("invoice_amount_year", "185.00"),
            ("invoice_amount_month", "15.00"),
            ("invoice_amount_day", "6.50"),
            ("contact_form_email", "contact@example.com"),
            ("welcome_pdf_location", "https://example.com/welcome.pdf"),
        ):
            Setting.objects.create(name=name, value=value)
        self.admin = User.objects.create_superuser("admin", "admin@example.com")
        self.admin.is_verified = lambda: True

        patcher = patch("LedenAdministratie.recaptcha.verify", return_value=True)
        self.verify = patcher.start()
        self.addCleanup(patcher.stop)

    def set_today(self, today):
        for module in ("views", "invoice"):
            patcher = patch(f"LedenAdministratie.{module}.date", wraps=date)
            patcher.start().today.return_value = today
            self.addCleanup(patcher.stop)

    def submit(self, **kwargs):
        data = {
            "first_name": "Nina",
            "last_name": "Nieuw",
            "email_address": "Nina@example.com",
            "email_ouders": "ouder@example.com",
            "telnr_ouders": "0612345678",
            "gebdat": "2014-05-06",
            "straat": "Straat 1",
            "postcode": "1234 AB",
            "woonplaats": "Amersfoort",
            "membership": "member",
            "days": "1",
            "media_toestemming": "3",
            "consent": "on",
            "recaptcha": "token",
        }
        return self.client.post(reverse("signup"), data | kwargs)

    def signup(self, **kwargs):
        self.assertRedirects(self.submit(**kwargs), reverse("signup_sent"))
        member = Member.objects.latest("pk")
        mail.outbox.clear()
        return member

    def call(self, view, data=None, user=None, **kwargs):
        factory = RequestFactory()
        request = factory.get("/") if data is None else factory.post("/", data)
        request.user = user or self.admin
        response = view.as_view()(request, **kwargs)
        return response.render() if hasattr(response, "render") else response


class SignupViewTests(SignupTestCase):
    def test_creates_pending_member(self):
        self.assertRedirects(
            self.submit(remarks="Allergisch voor noten", hoe_gevonden="Via school"),
            reverse("signup_sent"),
        )
        self.verify.assert_called_once_with("token", "aanmelden")

        member = Member.objects.get()
        self.assertTrue(member.pending)
        self.assertFalse(member.is_active())
        self.assertIsNone(member.user)
        self.assertFalse(User.objects.filter(username="nina@example.com").exists())
        self.assertEqual(member.gebdat, date(2014, 5, 6))
        self.assertEqual(member.aanmeld_datum, date.today())
        self.assertEqual(member.media_toestemming, 3)
        self.assertEqual(member.hoe_gevonden, "Via school")
        self.assertTrue(member.is_standard())
        self.assertIn("Allergisch voor noten", member.notes.get().text)

    def test_board_is_notified(self):
        self.submit(first_name="Nina\r\nBcc: victim@example.com")
        member = Member.objects.get()
        self.assertEqual(len(mail.outbox), 2)
        message = mail.outbox[0]
        self.assertEqual(message.recipients(), ["contact@example.com"])
        self.assertIn("Nina Bcc: victim@example.com Nieuw", message.subject)
        self.assertIn(f"http://testserver/member/edit/{member.pk}/", message.body)

    def test_parents_receive_confirmation(self):
        self.set_today(date(2026, 3, 1))
        self.submit(first_name="<b>Nina</b>", days="2")
        message = mail.outbox[1]
        self.assertEqual(message.recipients(), ["ouder@example.com"])
        self.assertIn("&lt;b&gt;Nina&lt;/b&gt;", message.body)
        self.assertIn("Totaal: € 232,50", message.body)
        self.assertIn("onder voorbehoud", message.body)
        self.assertIn("Jeugdfonds", message.body)

    def test_required_and_invalid_fields(self):
        for field, value in (
            ("first_name", ""),
            ("email_address", ""),
            ("email_ouders", "geen adres"),
            ("telnr_ouders", ""),
            ("gebdat", "2999-01-01"),
            ("postcode", "12"),
            ("membership", ""),
            ("membership", "bestuur"),
            ("days", ""),
            ("days", "3"),
            ("media_toestemming", ""),
            ("consent", ""),
        ):
            with self.subTest(field=field, value=value):
                response = self.submit(**{field: value})
                self.assertIn(field, response.context["form"].errors)
        self.assertFalse(Member.objects.exists())
        self.assertEqual(mail.outbox, [])

    def test_rejected_recaptcha(self):
        self.verify.return_value = False
        self.assertContains(self.submit(), "of u een mens bent")
        self.assertFalse(Member.objects.exists())

    def test_privileged_fields_cannot_be_set(self):
        member = self.signup(pending="", types="1", user=self.admin.pk, approve="1")
        self.assertTrue(member.pending)
        self.assertIsNone(member.user)

    def test_known_email_address_is_not_disclosed(self):
        User.objects.create_user("nina@example.com")
        self.signup()

    def test_nothing_is_preselected(self):
        response = self.client.get(reverse("signup"))
        self.assertNotContains(response, "checked")


class SignupPriceTests(SignupTestCase):
    def test_prices(self):
        for today, membership, days, total in (
            (date(2026, 2, 28), "member", 1, "185.00"),
            (date(2026, 2, 28), "member", 2, "277.50"),
            (date(2026, 3, 1), "member", 1, "155.00"),
            (date(2026, 3, 1), "member", 2, "232.50"),
            (date(2026, 3, 2), "member", 1, "140.00"),
            (date(2026, 11, 30), "member", 1, "20.00"),
            (date(2026, 12, 1), "member", 1, "20.00"),
            (date(2026, 12, 2), "member", 1, "0.00"),
            (date(2026, 12, 31), "member", 1, "0.00"),
            (date(2026, 12, 31), "member", 2, "0.00"),
            (date(2026, 12, 31), "strippenkaart", 1, "65.00"),
            (date(2026, 12, 31), "strippenkaart", 2, "65.00"),
        ):
            with self.subTest(today=today, membership=membership, days=days):
                self.set_today(today)
                lines = InvoiceTool.get_signup_lines(membership, days)
                self.assertEqual(
                    InvoiceTool.calculate_grand_total(lines), Decimal(total)
                )

    def test_price_is_shown_and_saved(self):
        self.set_today(date(2026, 3, 1))
        response = self.client.get(reverse("signup"))
        self.assertContains(response, 'data-price="member-2"')
        self.assertContains(response, "€ 232,50")
        self.assertIn("€ 232.50", self.signup(days="2").notes.get().text)


class PendingMemberTests(SignupTestCase):
    def setUp(self):
        super().setUp()
        self.pending = self.signup()

    def form_data(self, **kwargs):
        form = views.forms.MemberForm(instance=self.pending)
        data = {
            name: form.get_initial_for_field(field, name)
            for name, field in form.fields.items()
            if name != "foto"
        }
        data["types"] = [member_type.pk for member_type in data["types"]]
        for name in ("gebdat", "aanmeld_datum"):
            data[name] = data[name].strftime("%d-%m-%Y")
        data = {key: value for key, value in data.items() if value is not None}
        return data | kwargs

    def update(self, user=None, **kwargs):
        return self.call(
            views.MemberUpdateView, self.form_data(**kwargs), user, pk=self.pending.pk
        )

    @patch("LedenAdministratie.views.requests.get")
    def test_approve(self, get):
        get.return_value.ok = True
        get.return_value.status_code = 200
        get.return_value.content = b"pdf"
        get.side_effect = (
            lambda *args, **kwargs: self.assertTrue(Member.objects.get().pending)
            or get.return_value
        )
        response = self.update(approve="", first_name="Nienke")
        self.assertEqual(response.url, reverse("members"))

        member = Member.objects.get()
        self.assertFalse(member.pending)
        self.assertTrue(member.user.is_active)
        self.assertEqual(member.user.username, "nina@example.com")
        self.assertEqual(member.first_name, "Nienke")
        self.assertEqual(mail.outbox[0].to, ["ouder@example.com", "Nina@example.com"])

        # Saving again doesn't send another e-mail
        self.pending = member
        self.update(approve="")
        self.assertEqual(len(mail.outbox), 1)

    @patch("LedenAdministratie.views.requests.get", side_effect=requests.Timeout)
    def test_approve_without_welcome_pdf(self, _get):
        response = self.update(approve="", first_name="Nienke")
        self.assert_welcome_error(response)

    @patch("LedenAdministratie.views.requests.get")
    def test_approve_with_non_200_welcome_pdf(self, get):
        get.return_value.status_code = 503

        response = self.update(approve="", first_name="Nienke")
        self.assert_welcome_error(response)

    @patch("LedenAdministratie.views.Utils.send_email", return_value=False)
    @patch("LedenAdministratie.views.requests.get")
    def test_approve_when_welcome_email_fails(self, get, _send_email):
        get.return_value.status_code = 200
        get.return_value.content = b"pdf"

        response = self.update(approve="", first_name="Nienke")
        self.assert_welcome_error(response)

    def assert_welcome_error(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "De welkomstmail kon niet worden verzonden.")
        member = Member.objects.get()
        self.assertTrue(member.pending)
        self.assertIsNone(member.user)
        self.assertEqual(member.first_name, "Nina")

    def test_save_keeps_pending(self):
        response = self.update(first_name="Nienke")
        self.assertEqual(response.url, reverse("triage"))
        member = Member.objects.get()
        self.assertEqual(member.first_name, "Nienke")
        self.assertTrue(member.pending)
        self.assertIsNone(member.user)
        self.assertEqual(mail.outbox, [])

    def test_approve_with_existing_account(self):
        User.objects.create_user("nina@example.com")
        self.assertContains(self.update(approve=""), "al een account")
        self.assertTrue(Member.objects.get().pending)
        self.assertEqual(mail.outbox, [])

    def test_approve_requires_permission(self):
        user = User.objects.create_user("user")
        user.is_verified = lambda: True
        with self.assertRaises(views.PermissionDenied):
            self.update(user=user, approve="")
        self.assertTrue(Member.objects.get().pending)

    def test_edit_page(self):
        response = self.call(views.MemberUpdateView, pk=self.pending.pk)
        self.assertContains(response, "Volledig lid maken")
        self.pending.pending = False
        self.pending.save()
        response = self.call(views.MemberUpdateView, pk=self.pending.pk)
        self.assertNotContains(response, "Volledig lid maken")

    def test_only_listed_on_triage_page(self):
        self.assertContains(self.call(views.TriageView), "Nina Nieuw")
        for slug in ("", "member", "inactive"):
            with self.subTest(slug=slug):
                response = self.call(views.MemberListView, filter_slug=slug)
                self.assertNotContains(response, "Nina")

        self.pending.pending = False
        self.pending.save()
        self.assertNotContains(self.call(views.TriageView), "Nina")
        self.assertContains(self.call(views.MemberListView), "Nina Nieuw")

    def test_delete(self):
        response = self.call(views.MemberDeleteView, {}, pk=self.pending.pk)
        self.assertEqual(response.url, reverse("triage"))
        self.assertFalse(Member.objects.exists())

    def test_excluded_from_export_mail_and_invoices(self):
        self.assertNotIn(b"Nina", self.call(views.ExportView, {}).content)
        self.call(
            views.EmailSendView,
            {
                "reply_to": "info",
                "recipients": ["members", "parents"],
                "subject": "Test",
                "body": "Test",
            },
        )
        self.assertEqual(mail.outbox, [])
        for invoice_type in InvoiceType:
            members = InvoiceTool.get_members_invoice_type(invoice_type)
            self.assertNotIn(self.pending, members)

    def test_excluded_from_apis(self):
        view = ApiV1Smoelenboek()
        self.assertEqual(view.get(RequestFactory().get("/")).content, b"[]")
        view = ApiV1SmoelenboekUser()
        view.kwargs = {"pk": self.pending.pk}
        self.assertEqual(view.get(RequestFactory().get("/")).status_code, 404)

    @patch("requests.get")
    def test_excluded_from_stripcard_sync(self, get):
        Stripcard.objects.create(member=self.pending, issue_date=date.today())
        call_command("sync_stripcards", stdout=StringIO())
        get.assert_not_called()
