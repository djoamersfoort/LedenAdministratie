from datetime import date, timedelta
from io import StringIO
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.test import TestCase, override_settings

from LedenAdministratie.models import Member, MemberType, Note, Stripcard

FAST_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class SyncStripcardsCommandTests(TestCase):
    def setUp(self):
        self.type_member = MemberType.objects.create(slug="member", display_name="Lid")
        self.type_stripcard = MemberType.objects.create(
            slug="strippenkaart", display_name="Strippenkaart"
        )
        self.member = Member.objects.create(
            first_name="Sync",
            last_name="Member",
            gebdat=date(2005, 1, 1),
            geslacht="m",
            email_address="sync@example.com",
            straat="Straat 1",
            postcode="1234 AB",
            woonplaats="Amersfoort",
            telnr_ouders="0612345678",
            email_ouders="parents@example.com",
            aanmeld_datum=date(2020, 1, 1),
        )
        self.member.types.add(self.type_stripcard)

    @patch("requests.get")
    def test_sync_stripcards_updates_count(self, mock_get):
        mock_response = MagicMock()
        mock_response.json.return_value = {"count": 4}
        mock_get.return_value = mock_response

        card = Stripcard.objects.create(
            member=self.member,
            issue_date=date(2023, 1, 1),
            issued_by="Admin",
            count=10,
            used=1,
            expiration_date=date.today() + timedelta(days=365),
        )

        out = StringIO()
        call_command("sync_stripcards", stdout=out)

        card.refresh_from_db()
        self.assertEqual(card.used, 4)
        mock_get.assert_called_once()

    @patch("requests.get")
    def test_sync_stripcards_full_card_is_skipped(self, mock_get):
        card = Stripcard.objects.create(
            member=self.member,
            issue_date=date(2023, 1, 1),
            issued_by="Admin",
            count=10,
            used=10,
            expiration_date=date.today() + timedelta(days=365),
        )

        out = StringIO()
        call_command("sync_stripcards", stdout=out)

        mock_get.assert_not_called()
        card.refresh_from_db()
        self.assertEqual(card.used, 10)

    def test_sync_stripcards_expired_card_is_deleted_with_note(self):
        expiration_date = date.today() - timedelta(days=1)
        card = Stripcard.objects.create(
            member=self.member,
            issue_date=date(2020, 1, 1),
            issued_by="Admin",
            count=10,
            used=3,
            expiration_date=expiration_date,
        )

        out = StringIO()
        call_command("sync_stripcards", stdout=out)

        self.assertFalse(Stripcard.objects.filter(pk=card.pk).exists())
        note = Note.objects.filter(member=self.member).first()
        self.assertIsNotNone(note)
        self.assertIn("Deleting expired stripcard", note.text)
        self.assertTrue(note.done)
        self.member.refresh_from_db()
        self.assertEqual(self.member.afmeld_datum, expiration_date)

    @patch("requests.get")
    def test_expired_stripcard_does_not_end_member_with_active_slots(self, mock_get):
        mock_response = MagicMock()
        mock_response.json.return_value = {"count": 0}
        mock_get.return_value = mock_response

        Stripcard.objects.create(
            member=self.member,
            issue_date=date(2020, 1, 1),
            issued_by="Admin",
            count=10,
            used=3,
            expiration_date=date.today() - timedelta(days=1),
        )
        Stripcard.objects.create(
            member=self.member,
            issue_date=date.today(),
            issued_by="Admin",
            count=10,
            used=0,
            expiration_date=date.today() + timedelta(days=365),
        )

        call_command("sync_stripcards", stdout=StringIO())

        self.member.refresh_from_db()
        self.assertIsNone(self.member.afmeld_datum)

    def test_expired_stripcard_does_not_end_member_with_non_expired_full_card(self):
        Stripcard.objects.create(
            member=self.member,
            issue_date=date(2020, 1, 1),
            issued_by="Admin",
            count=10,
            used=3,
            expiration_date=date.today() - timedelta(days=1),
        )
        Stripcard.objects.create(
            member=self.member,
            issue_date=date.today(),
            issued_by="Admin",
            count=10,
            used=10,
            expiration_date=date.today() + timedelta(days=365),
        )

        call_command("sync_stripcards", stdout=StringIO())

        self.member.refresh_from_db()
        self.assertIsNone(self.member.afmeld_datum)

    def test_expired_full_stripcard_ends_member(self):
        expiration_date = date.today() - timedelta(days=1)
        Stripcard.objects.create(
            member=self.member,
            issue_date=date(2020, 1, 1),
            issued_by="Admin",
            count=10,
            used=10,
            expiration_date=expiration_date,
        )

        call_command("sync_stripcards", stdout=StringIO())

        self.member.refresh_from_db()
        self.assertEqual(self.member.afmeld_datum, expiration_date)

    def test_expired_stripcard_does_not_end_regular_member(self):
        expiration_date = date.today() - timedelta(days=1)
        self.member.types.clear()
        self.member.types.add(self.type_member)
        Stripcard.objects.create(
            member=self.member,
            issue_date=date(2020, 1, 1),
            issued_by="Admin",
            count=10,
            used=10,
            expiration_date=expiration_date,
        )

        call_command("sync_stripcards", stdout=StringIO())

        self.assertFalse(Stripcard.objects.filter(member=self.member).exists())
        self.member.refresh_from_db()
        self.assertIsNone(self.member.afmeld_datum)

    @patch("requests.get")
    def test_sync_stripcards_api_error_handled_gracefully(self, mock_get):
        mock_get.side_effect = ConnectionError("Connection refused")

        card = Stripcard.objects.create(
            member=self.member,
            issue_date=date(2023, 1, 1),
            issued_by="Admin",
            count=10,
            used=1,
            expiration_date=date.today() + timedelta(days=365),
        )

        out = StringIO()
        call_command("sync_stripcards", stdout=out)

        card.refresh_from_db()
        self.assertEqual(card.used, 1)  # Unchanged
