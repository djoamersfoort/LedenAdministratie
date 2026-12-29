from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from LedenAdministratie.mixins import PermissionRequiredMixin
from LedenAdministratie.models import (
    Invoice,
    Member,
    MemberType,
    Note,
    Setting,
    Stripcard,
)
from LedenAdministratie.views import (
    InvoiceDeleteView,
    InvoicePayFullView,
    InvoicePayPartView,
    InvoiceSendView,
    LoggedInView,
    MemberDeleteNoteView,
    MemberDownloadNoteAttachmentView,
    MemberUpdateView,
    Profile,
    SettingsView,
    StripcardCreateView,
    StripcardDeleteView,
)

User = get_user_model()
FAST_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class PermissionRequiredMixinTests(TestCase):
    def setUp(self):
        self.mixin = PermissionRequiredMixin()
        self.user = User.objects.create_user(username="testuser", password="password")

    def test_check_user_anonymous(self):
        anon_user = MagicMock()
        anon_user.is_authenticated = False
        self.assertFalse(self.mixin.check_user(anon_user))

    def test_check_user_without_permission(self):
        self.assertFalse(self.mixin.check_user(self.user))

    def test_check_user_with_permission(self):
        perm = Permission.objects.get(codename="view_member")
        self.user.user_permissions.add(perm)
        self.assertTrue(self.mixin.check_user(self.user))

    def test_check_user_inactive(self):
        perm = Permission.objects.get(codename="view_member")
        self.user.user_permissions.add(perm)
        self.user.is_active = False
        self.assertFalse(self.mixin.check_user(self.user))


class ViewTestCase(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.type_member = MemberType.objects.create(slug="member", display_name="Lid")
        self.member = Member.objects.create(
            first_name="View",
            last_name="Tester",
            gebdat=date(2005, 1, 1),
            email_address="viewtester@example.com",
            straat="Straat 1",
            postcode="1234 AB",
            woonplaats="Amersfoort",
            telnr_ouders="0612345678",
            email_ouders="parents@example.com",
            aanmeld_datum=date(2020, 1, 1),
        )


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class ViewTests(ViewTestCase):
    def test_triage_navigation_requires_view_member_permission(self):
        request = self.factory.get("/")
        request.user = self.member.user

        content = render_to_string("base.html", request=request)
        self.assertNotIn("Aanmeldingen", content)

        permission = Permission.objects.get(codename="view_member")
        self.member.user.user_permissions.add(permission)
        request.user = User.objects.get(pk=self.member.user.pk)

        content = render_to_string("base.html", request=request)
        self.assertIn("Aanmeldingen", content)

    def test_member_update_ignores_email_change_from_non_superuser(self):
        perm = Permission.objects.get(codename="change_member")
        self.member.user.user_permissions.add(perm)
        original_email = self.member.email_address
        request = self.factory.post(
            f"/member/edit/{self.member.pk}/",
            {"email_address": "attacker@example.com"},
        )
        request.user = self.member.user
        view = MemberUpdateView()
        view.setup(request, pk=self.member.pk)
        view.object = self.member

        form = view.get_form()
        form.is_valid()

        self.assertTrue(form.fields["email_address"].disabled)
        self.assertEqual(form.cleaned_data["email_address"], original_email)
        self.assertNotIn("email_address", form.changed_data)

    def test_permission_required_mixin_rejects_expired_member(self):
        perm = Permission.objects.get(codename="view_member")
        self.member.user.user_permissions.add(perm)
        Member.objects.filter(pk=self.member.pk).update(
            afmeld_datum=date.today() - timedelta(days=1)
        )
        user = User.objects.get(pk=self.member.user.pk)

        self.assertFalse(PermissionRequiredMixin().check_user(user))
        user.refresh_from_db()
        self.assertFalse(user.is_active)

    def test_logged_in_view_unverified_or_no_perm_redirects_to_profile(self):
        request = self.factory.get("/logged_in/")
        request.user = self.member.user
        # Mock is_verified
        request.user.is_verified = lambda: False

        response = LoggedInView.as_view()(request)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("profile"))

    def test_logged_in_view_verified_with_perm_redirects_to_members(self):
        perm = Permission.objects.get(codename="view_member")
        self.member.user.user_permissions.add(perm)

        request = self.factory.get("/logged_in/")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        response = LoggedInView.as_view()(request)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("members"))

    def test_profile_post_forbidden(self):
        request = self.factory.post("/profile/")
        request.user = self.member.user
        response = Profile.as_view()(request)
        self.assertEqual(response.status_code, 403)

    def test_member_delete_note_view_get_method_not_allowed(self):
        note = Note.objects.create(
            member=self.member, text="Test Note", username="admin"
        )
        perm = Permission.objects.get(codename="delete_note")
        self.member.user.user_permissions.add(perm)

        request = self.factory.get(f"/member/delnote/{note.pk}")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        response = MemberDeleteNoteView.as_view()(request, pk=note.pk)
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Note.objects.filter(pk=note.pk).exists())

    def test_note_attachment_download_returns_database_bytes(self):
        content = b"note attachment download works"
        note = Note.objects.create(
            member=self.member,
            username="admin",
            attachment=content,
            attachment_name="note.txt",
        )
        perm = Permission.objects.get(codename="view_note")
        self.member.user.user_permissions.add(perm)

        request = self.factory.get(f"/member/download_note_attachment/{note.pk}")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        response = MemberDownloadNoteAttachmentView.as_view()(request, pk=note.pk)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), content)
        self.assertIn('filename="note.txt"', response["Content-Disposition"])

    def test_member_delete_note_view_post_success(self):
        note = Note.objects.create(
            member=self.member, text="Test Note", username="admin"
        )
        perm = Permission.objects.get(codename="delete_note")
        self.member.user.user_permissions.add(perm)

        request = self.factory.post(f"/member/delnote/{note.pk}")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        response = MemberDeleteNoteView.as_view()(request, pk=note.pk)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Note.objects.filter(pk=note.pk).exists())

    def test_invoice_delete_view_get_method_not_allowed(self):
        invoice = Invoice.objects.create(
            member=self.member,
            amount=Decimal("20.00"),
            username="admin",
        )
        perm = Permission.objects.get(codename="delete_invoice")
        self.member.user.user_permissions.add(perm)

        request = self.factory.get(f"/invoice/delete/{invoice.pk}")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        response = InvoiceDeleteView.as_view()(request, pk=invoice.pk)
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Invoice.objects.filter(pk=invoice.pk).exists())

    def test_invoice_delete_view_post_success(self):
        invoice = Invoice.objects.create(
            member=self.member,
            amount=Decimal("20.00"),
            username="admin",
        )
        perm = Permission.objects.get(codename="delete_invoice")
        self.member.user.user_permissions.add(perm)

        request = self.factory.post(f"/invoice/delete/{invoice.pk}")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        response = InvoiceDeleteView.as_view()(request, pk=invoice.pk)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Invoice.objects.filter(pk=invoice.pk).exists())

    def test_invoice_pay_full_view_get_method_not_allowed(self):
        invoice = Invoice.objects.create(
            member=self.member,
            amount=Decimal("20.00"),
            amount_payed=Decimal("0.00"),
            username="admin",
        )
        perm = Permission.objects.get(codename="change_invoice")
        self.member.user.user_permissions.add(perm)

        request = self.factory.get(f"/invoice/pay_full/{invoice.pk}")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        response = InvoicePayFullView.as_view()(request, pk=invoice.pk)
        self.assertEqual(response.status_code, 405)
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_payed, Decimal("0.00"))

    def test_invoice_pay_full_view_post_success(self):
        invoice = Invoice.objects.create(
            member=self.member,
            amount=Decimal("20.00"),
            amount_payed=Decimal("0.00"),
            username="admin",
        )
        perm = Permission.objects.get(codename="change_invoice")
        self.member.user.user_permissions.add(perm)

        request = self.factory.post(f"/invoice/pay_full/{invoice.pk}")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        response = InvoicePayFullView.as_view()(request, pk=invoice.pk)
        self.assertEqual(response.status_code, 302)
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_payed, Decimal("20.00"))

    def test_stripcard_delete_view_get_method_not_allowed(self):
        stripcard = Stripcard.objects.create(
            member=self.member,
            issue_date=date(2023, 1, 1),
            issued_by="admin",
            count=10,
        )
        perm = Permission.objects.get(codename="delete_stripcard")
        self.member.user.user_permissions.add(perm)

        request = self.factory.get(f"/stripcard/delete/{stripcard.pk}")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        response = StripcardDeleteView.as_view()(request, pk=stripcard.pk)
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Stripcard.objects.filter(pk=stripcard.pk).exists())

    def test_stripcard_delete_view_post_success(self):
        stripcard = Stripcard.objects.create(
            member=self.member,
            issue_date=date(2023, 1, 1),
            issued_by="admin",
            count=10,
        )
        perm = Permission.objects.get(codename="delete_stripcard")
        self.member.user.user_permissions.add(perm)

        request = self.factory.post(f"/stripcard/delete/{stripcard.pk}")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        response = StripcardDeleteView.as_view()(request, pk=stripcard.pk)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Stripcard.objects.filter(pk=stripcard.pk).exists())


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class PermissionViewTests(ViewTestCase):
    def test_invoice_pay_full_view_requires_change_permission(self):
        invoice = Invoice.objects.create(
            member=self.member,
            amount=Decimal("20.00"),
            amount_payed=Decimal("0.00"),
            username="admin",
        )
        perm = Permission.objects.get(codename="view_invoice")
        self.member.user.user_permissions.add(perm)

        request = self.factory.post(f"/invoice/pay_full/{invoice.pk}")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        with self.assertRaises(PermissionDenied):
            InvoicePayFullView.as_view()(request, pk=invoice.pk)
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_payed, Decimal("0.00"))

    def test_invoice_pay_part_view_requires_change_permission(self):
        invoice = Invoice.objects.create(
            member=self.member,
            amount=Decimal("20.00"),
            amount_payed=Decimal("0.00"),
            username="admin",
        )
        perm = Permission.objects.get(codename="view_invoice")
        self.member.user.user_permissions.add(perm)

        request = self.factory.post(
            f"/invoice/pay_part/{invoice.pk}", {"amount_payed": "5.00"}
        )
        request.user = self.member.user
        request.user.is_verified = lambda: True

        with self.assertRaises(PermissionDenied):
            InvoicePayPartView.as_view()(request, pk=invoice.pk)
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_payed, Decimal("0.00"))

    def test_invoice_send_view_requires_change_permission(self):
        perm = Permission.objects.get(codename="view_invoice")
        self.member.user.user_permissions.add(perm)

        request = self.factory.post("/invoice/send/")
        request.user = self.member.user
        request.user.is_verified = lambda: True

        with self.assertRaises(PermissionDenied):
            InvoiceSendView.as_view()(request)

    def test_settings_view_requires_change_permission_to_save(self):
        setting = Setting.objects.create(name="invoice_amount_year", value="100.00")
        perm = Permission.objects.get(codename="view_setting")
        self.member.user.user_permissions.add(perm)

        request = self.factory.post(
            "/settings/",
            {
                "invoice_amount_year": "200.00",
                "invoice_amount_year_senior": "215.00",
                "invoice_amount_day": "6.00",
                "invoice_amount_month": "14.50",
                "invoice_amount_sponsor": "150.00",
                "welcome_pdf_location": "https://example.com/welcome.pdf",
            },
        )
        request.user = self.member.user
        request.user.is_verified = lambda: True

        with self.assertRaises(PermissionDenied):
            SettingsView.as_view()(request)
        setting.refresh_from_db()
        self.assertEqual(setting.value, "100.00")

    def test_settings_view_saves_oauth_two_factor_roles(self):
        board_type = MemberType.objects.create(slug="board", display_name="Bestuur")
        self.member.user.user_permissions.add(
            Permission.objects.get(codename="change_setting")
        )
        request = self.factory.post(
            "/settings/",
            {
                "oauth_2fa_required_roles": [self.type_member.slug, board_type.slug],
                "invoice_amount_year": "200.00",
                "invoice_amount_year_senior": "215.00",
                "invoice_amount_day": "6.00",
                "invoice_amount_month": "14.50",
                "invoice_amount_sponsor": "150.00",
                "welcome_pdf_location": "https://example.com/welcome.pdf",
                "contact_form_email": "",
            },
        )
        request.user = self.member.user
        request.user.is_verified = lambda: True

        response = SettingsView.as_view()(request)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            Setting.objects.get(name="oauth_2fa_required_roles").value,
            "member,board",
        )

    def get_stripcard_create_request(self, create_invoice):
        data = {
            "issue_date": "2026-12-26",
            "expiration_date": "2028-12-26",
            "count": "10",
        }
        if create_invoice:
            data["create_invoice"] = "on"
        request = self.factory.post(f"/stripcard/create/{self.member.pk}/", data)
        request.user = self.member.user
        request.user.is_verified = lambda: True
        return request

    def test_stripcard_create_requires_invoice_permission_when_requested(self):
        perm = Permission.objects.get(codename="add_stripcard")
        self.member.user.user_permissions.add(perm)

        with patch(
            "LedenAdministratie.views.InvoiceTool.create_invoice"
        ) as create_invoice, patch(
            "LedenAdministratie.views.InvoiceTool.get_defaults_for_invoice_type",
            return_value=[{"count": 10, "amount": Decimal("6.00")}],
        ):
            with self.assertRaises(PermissionDenied):
                StripcardCreateView.as_view()(
                    self.get_stripcard_create_request(create_invoice=True),
                    member_id=self.member.pk,
                )
        create_invoice.assert_not_called()
        self.assertFalse(Stripcard.objects.exists())
        self.assertFalse(Invoice.objects.exists())

    def test_stripcard_create_without_invoice_needs_only_stripcard_permission(self):
        perm = Permission.objects.get(codename="add_stripcard")
        self.member.user.user_permissions.add(perm)

        response = StripcardCreateView.as_view()(
            self.get_stripcard_create_request(create_invoice=False),
            member_id=self.member.pk,
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(Stripcard.objects.filter(member=self.member).exists())
        self.assertFalse(Invoice.objects.exists())

    def test_stripcard_create_with_invoice_permission(self):
        self.member.user.user_permissions.add(
            Permission.objects.get(codename="add_stripcard"),
            Permission.objects.get(codename="add_invoice"),
        )

        with patch(
            "LedenAdministratie.views.InvoiceTool.create_invoice"
        ) as create_invoice, patch(
            "LedenAdministratie.views.InvoiceTool.get_defaults_for_invoice_type",
            return_value=[{"count": 10, "amount": Decimal("6.00")}],
        ):
            response = StripcardCreateView.as_view()(
                self.get_stripcard_create_request(create_invoice=True),
                member_id=self.member.pk,
            )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(Stripcard.objects.filter(member=self.member).exists())
        create_invoice.assert_called_once()
