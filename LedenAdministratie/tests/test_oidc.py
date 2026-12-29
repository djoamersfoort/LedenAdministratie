from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth import authenticate, get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django_otp.plugins.otp_totp.models import TOTPDevice

from LedenAdministratie.models import Member, MemberType, Setting, Stripcard
from LedenAdministratie.oidc import DJOOAuth2Validator

User = get_user_model()
FAST_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class DJOOAuth2ValidatorTests(TestCase):
    def setUp(self):
        self.validator = DJOOAuth2Validator()
        self.type_member = MemberType.objects.create(slug="member", display_name="Lid")
        self.member = Member.objects.create(
            first_name="Alice",
            last_name="Tester",
            gebdat=date(2004, 3, 10),
            email_address="alice@example.com",
            straat="Straat 2",
            postcode="2345 CD",
            woonplaats="Amersfoort",
            telnr_ouders="0611112222",
            email_ouders="parents@example.com",
            aanmeld_datum=date(2020, 1, 1),
            days=2,
        )
        self.member.types.add(self.type_member)

    def test_additional_claims_basic_and_profile(self):
        request = MagicMock()
        request.user = self.member.user

        claims = self.validator.get_additional_claims()
        self.assertEqual(claims["given_name"](request), "Alice")
        self.assertEqual(claims["family_name"](request), "Tester")
        self.assertEqual(claims["email"](request), "alice@example.com")
        self.assertEqual(claims["aanmelden"](request), True)
        self.assertEqual(claims["media"](request), True)
        self.assertEqual(claims["corvee"](request), True)
        self.assertEqual(claims["account_type"](request), "lid")
        self.assertEqual(claims["days"](request), 2)
        self.assertIsNone(claims["stripcard"](request))

    def test_additional_claims_stripcard(self):
        Stripcard.objects.create(
            member=self.member,
            issue_date=date.today(),
            issued_by="admin",
            count=10,
            used=4,
            expiration_date=date(2025, 12, 31),
        )
        request = MagicMock()
        request.user = self.member.user

        claims = self.validator.get_additional_claims()
        stripcard_claim = claims["stripcard"](request)
        self.assertIsNotNone(stripcard_claim)
        self.assertEqual(stripcard_claim["count"], 10)
        self.assertEqual(stripcard_claim["used"], 4)
        self.assertEqual(stripcard_claim["expires"], date(2025, 12, 31))

    @patch("oauth2_provider.oauth2_validators.OAuth2Validator.validate_user")
    def test_validate_user_active_member(self, mock_super_validate):
        mock_super_validate.return_value = True
        request = MagicMock()
        request.user = self.member.user

        result = self.validator.validate_user(
            username=self.member.user.username,
            password="password",
            client=MagicMock(),
            request=request,
        )
        self.assertTrue(result)

    @patch("oauth2_provider.oauth2_validators.OAuth2Validator.validate_user")
    def test_validate_user_rejects_inactive_user(self, mock_super_validate):
        mock_super_validate.return_value = True
        self.member.user.is_active = False
        request = MagicMock()
        request.user = self.member.user

        result = self.validator.validate_user(
            username=self.member.user.username,
            password="password",
            client=MagicMock(),
            request=request,
        )

        self.assertFalse(result)

    @patch("oauth2_provider.oauth2_validators.OAuth2Validator.validate_user")
    def test_validate_user_inactive_member(self, mock_super_validate):
        mock_super_validate.return_value = True
        self.member.afmeld_datum = date.today() - timedelta(days=1)
        self.member.save()

        request = MagicMock()
        request.user = self.member.user

        result = self.validator.validate_user(
            username=self.member.user.username,
            password="password",
            client=MagicMock(),
            request=request,
        )
        self.assertFalse(result)

    def test_authenticate_rejects_member_with_expired_end_date(self):
        self.member.user.set_password("password")
        self.member.user.save()
        Member.objects.filter(pk=self.member.pk).update(
            afmeld_datum=date.today() - timedelta(days=1)
        )

        user = authenticate(
            username=self.member.user.username,
            password="password",
        )

        self.assertIsNone(user)
        self.assertFalse(User.objects.get(pk=self.member.user.pk).is_active)

    def test_session_is_rejected_after_member_end_date_passes(self):
        self.member.user.set_password("password")
        self.member.user.save()
        self.assertTrue(
            self.client.login(
                username=self.member.user.username,
                password="password",
            )
        )
        Member.objects.filter(pk=self.member.pk).update(
            afmeld_datum=date.today() - timedelta(days=1)
        )

        response = self.client.get(reverse("logged_in"))

        self.assertFalse(response.wsgi_request.user.is_authenticated)
        self.assertFalse(User.objects.get(pk=self.member.user.pk).is_active)

    @patch("oauth2_provider.oauth2_validators.OAuth2Validator.validate_bearer_token")
    def test_validate_bearer_token_rejects_expired_member(self, mock_super_validate):
        mock_super_validate.return_value = True
        Member.objects.filter(pk=self.member.pk).update(
            afmeld_datum=date.today() - timedelta(days=1)
        )
        request = MagicMock()
        request.user = User.objects.get(pk=self.member.user.pk)

        result = self.validator.validate_bearer_token("token", [], request)

        self.assertFalse(result)
        self.assertFalse(User.objects.get(pk=self.member.user.pk).is_active)

    @patch("oauth2_provider.oauth2_validators.OAuth2Validator.validate_refresh_token")
    def test_validate_refresh_token_rejects_expired_member(self, mock_super_validate):
        mock_super_validate.return_value = True
        Member.objects.filter(pk=self.member.pk).update(
            afmeld_datum=date.today() - timedelta(days=1)
        )
        request = MagicMock()
        request.user = User.objects.get(pk=self.member.user.pk)

        result = self.validator.validate_refresh_token(
            refresh_token="refresh-token",
            client=MagicMock(),
            request=request,
        )

        self.assertFalse(result)
        self.assertFalse(User.objects.get(pk=self.member.user.pk).is_active)

    @patch("oauth2_provider.oauth2_validators.OAuth2Validator.validate_refresh_token")
    def test_validate_refresh_token_rejects_required_role_without_two_factor_device(
        self, mock_super_validate
    ):
        mock_super_validate.return_value = True
        Setting.objects.create(name="oauth_2fa_required_roles", value="member")
        request = MagicMock()
        request.user = self.member.user

        result = self.validator.validate_refresh_token(
            refresh_token="refresh-token",
            client=MagicMock(),
            request=request,
        )

        self.assertFalse(result)

    @patch("oauth2_provider.oauth2_validators.OAuth2Validator.validate_refresh_token")
    def test_validate_refresh_token_allows_required_role_with_two_factor_device(
        self, mock_super_validate
    ):
        mock_super_validate.return_value = True
        Setting.objects.create(name="oauth_2fa_required_roles", value="member")
        TOTPDevice.objects.create(user=self.member.user, name="default", confirmed=True)
        request = MagicMock()
        request.user = self.member.user

        result = self.validator.validate_refresh_token(
            refresh_token="refresh-token",
            client=MagicMock(),
            request=request,
        )

        self.assertTrue(result)

    @patch("oauth2_provider.oauth2_validators.OAuth2Validator.validate_refresh_token")
    def test_validate_refresh_token_allows_user_without_required_role(
        self, mock_super_validate
    ):
        mock_super_validate.return_value = True
        Setting.objects.create(name="oauth_2fa_required_roles", value="board")
        request = MagicMock()
        request.user = self.member.user

        result = self.validator.validate_refresh_token(
            refresh_token="refresh-token",
            client=MagicMock(),
            request=request,
        )

        self.assertTrue(result)

    @patch("oauth2_provider.oauth2_validators.OAuth2Validator.validate_user")
    def test_validate_user_super_fails(self, mock_super_validate):
        mock_super_validate.return_value = False
        request = MagicMock()
        request.user = self.member.user

        result = self.validator.validate_user(
            username=self.member.user.username,
            password="wrong_password",
            client=MagicMock(),
            request=request,
        )
        self.assertFalse(result)
