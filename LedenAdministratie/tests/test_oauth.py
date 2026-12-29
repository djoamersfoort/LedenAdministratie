import base64
from urllib.parse import parse_qs, urlencode, urlparse

from django.contrib.auth import SESSION_KEY, get_user_model
from django.test import TestCase
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice
from oauth2_provider.models import get_access_token_model, get_application_model

from LedenAdministratie.models import Member, MemberType, Setting

User = get_user_model()
Application = get_application_model()
AccessToken = get_access_token_model()


class OAuthTokenTests(TestCase):
    def test_password_grant_is_rejected_for_user_with_two_factor_enabled(self):
        user = User.objects.create_user(username="two_factor_user", password="password")
        TOTPDevice.objects.create(user=user, name="default", confirmed=True)
        application = Application.objects.create(
            name="Password Grant Client",
            client_id="password_grant_client",
            client_secret="password_grant_secret",
            client_type=Application.CLIENT_CONFIDENTIAL,
            authorization_grant_type=Application.GRANT_PASSWORD,
            user=user,
        )
        credentials = base64.b64encode(
            f"{application.client_id}:{application.client_secret}".encode()
        ).decode()

        response = self.client.post(
            reverse("oauth2_provider:token"),
            {
                "grant_type": "password",
                "username": user.username,
                "password": "password",
            },
            HTTP_AUTHORIZATION=f"Basic {credentials}",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "unsupported_grant_type")
        self.assertFalse(
            AccessToken.objects.filter(user=user, application=application).exists()
        )


class OAuthAuthorizationTests(TestCase):
    def test_authorization_for_user_without_required_role_is_allowed(self):
        user = User.objects.create_user(username="regular_user", password="password")
        role = MemberType.objects.create(slug="member", display_name="Lid")
        member = Member.objects.create(
            user=user,
            first_name="Regular",
            last_name="User",
            gebdat="2000-01-01",
            email_address="regular@example.com",
            straat="Straat 1",
            postcode="1234 AB",
            woonplaats="Amersfoort",
            telnr_ouders="0611112222",
            email_ouders="parents@example.com",
            aanmeld_datum="2020-01-01",
        )
        member.types.add(role)
        Setting.objects.create(name="oauth_2fa_required_roles", value="board")
        application = Application.objects.create(
            name="Regular Client",
            client_id="regular_client",
            client_secret="regular_client_secret",
            client_type=Application.CLIENT_CONFIDENTIAL,
            authorization_grant_type=Application.GRANT_AUTHORIZATION_CODE,
            redirect_uris="https://client.example/callback",
            user=user,
        )
        authorization_url = (
            reverse("oauth2_provider:authorize")
            + "?"
            + urlencode(
                {
                    "client_id": application.client_id,
                    "response_type": "code",
                    "redirect_uri": "https://client.example/callback",
                }
            )
        )
        self.client.force_login(user)

        response = self.client.get(authorization_url)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_verified())

    def test_device_authorization_for_configured_role_requires_two_factor_setup(self):
        user = User.objects.create_user(
            username="device_role_user", password="password"
        )
        role = MemberType.objects.create(slug="board", display_name="Bestuur")
        member = Member.objects.create(
            user=user,
            first_name="Device",
            last_name="Role User",
            gebdat="2000-01-01",
            email_address="device-role@example.com",
            straat="Straat 1",
            postcode="1234 AB",
            woonplaats="Amersfoort",
            telnr_ouders="0611112222",
            email_ouders="parents@example.com",
            aanmeld_datum="2020-01-01",
        )
        member.types.add(role)
        Setting.objects.create(name="oauth_2fa_required_roles", value="board")
        device_authorization_url = reverse(
            "oauth2_provider:device-confirm",
            kwargs={"client_id": "client", "user_code": "user-code"},
        )
        self.client.force_login(user)

        response = self.client.get(device_authorization_url)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.url).path, reverse("two_factor:setup"))
        self.assertEqual(
            parse_qs(urlparse(response.url).query)["next"], [device_authorization_url]
        )

    def test_authorization_for_configured_role_with_device_requires_two_factor_login(
        self,
    ):
        user = User.objects.create_user(
            username="role_device_user", password="password"
        )
        role = MemberType.objects.create(slug="board", display_name="Bestuur")
        member = Member.objects.create(
            user=user,
            first_name="Role",
            last_name="Device User",
            gebdat="2000-01-01",
            email_address="role-device@example.com",
            straat="Straat 1",
            postcode="1234 AB",
            woonplaats="Amersfoort",
            telnr_ouders="0611112222",
            email_ouders="parents@example.com",
            aanmeld_datum="2020-01-01",
        )
        member.types.add(role)
        Setting.objects.create(name="oauth_2fa_required_roles", value="board")
        TOTPDevice.objects.create(user=user, name="default", confirmed=True)
        authorization_url = reverse("oauth2_provider:authorize") + "?client_id=client"
        self.client.force_login(user)

        response = self.client.get(authorization_url)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.url).path, reverse("two_factor:login"))
        self.assertEqual(
            parse_qs(urlparse(response.url).query)["next"], [authorization_url]
        )

    def test_authorization_for_configured_role_requires_two_factor_setup(self):
        user = User.objects.create_user(username="role_user", password="password")
        role = MemberType.objects.create(slug="board", display_name="Bestuur")
        member = Member.objects.create(
            user=user,
            first_name="Role",
            last_name="User",
            gebdat="2000-01-01",
            email_address="role@example.com",
            straat="Straat 1",
            postcode="1234 AB",
            woonplaats="Amersfoort",
            telnr_ouders="0611112222",
            email_ouders="parents@example.com",
            aanmeld_datum="2020-01-01",
        )
        member.types.add(role)
        Setting.objects.create(name="oauth_2fa_required_roles", value="board")
        application = Application.objects.create(
            name="Role Client",
            client_id="role_client",
            client_secret="role_client_secret",
            client_type=Application.CLIENT_CONFIDENTIAL,
            authorization_grant_type=Application.GRANT_AUTHORIZATION_CODE,
            redirect_uris="https://client.example/callback",
            user=user,
        )
        authorization_url = (
            reverse("oauth2_provider:authorize")
            + "?"
            + urlencode(
                {
                    "client_id": application.client_id,
                    "response_type": "code",
                    "redirect_uri": "https://client.example/callback",
                }
            )
        )
        self.client.force_login(user)

        response = self.client.get(authorization_url)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.url).path, reverse("two_factor:setup"))
        self.assertEqual(
            parse_qs(urlparse(response.url).query)["next"], [authorization_url]
        )

    def test_authorization_requires_two_factor_login_before_consent(self):
        user = User.objects.create_user(username="sso_user", password="password")
        device = TOTPDevice.objects.create(user=user, name="default", confirmed=True)
        role = MemberType.objects.create(slug="board", display_name="Bestuur")
        member = Member.objects.create(
            user=user,
            first_name="SSO",
            last_name="User",
            gebdat="2000-01-01",
            email_address="sso@example.com",
            straat="Straat 1",
            postcode="1234 AB",
            woonplaats="Amersfoort",
            telnr_ouders="0611112222",
            email_ouders="parents@example.com",
            aanmeld_datum="2020-01-01",
        )
        member.types.add(role)
        Setting.objects.create(name="oauth_2fa_required_roles", value="board")
        application = Application.objects.create(
            name="SSO Client",
            client_id="sso_client",
            client_secret="sso_client_secret",
            client_type=Application.CLIENT_CONFIDENTIAL,
            authorization_grant_type=Application.GRANT_AUTHORIZATION_CODE,
            redirect_uris="https://client.example/callback",
            user=user,
        )
        authorization_url = (
            reverse("oauth2_provider:authorize")
            + "?"
            + urlencode(
                {
                    "client_id": application.client_id,
                    "response_type": "code",
                    "redirect_uri": "https://client.example/callback",
                }
            )
        )

        login_redirect = self.client.get(authorization_url)

        self.assertEqual(login_redirect.status_code, 302)
        login_url = login_redirect.url
        self.assertEqual(urlparse(login_url).path, reverse("two_factor:login"))
        self.client.get(login_url)
        password_response = self.client.post(
            login_url,
            {
                "login_view-current_step": "auth",
                "auth-username": user.username,
                "auth-password": "password",
            },
        )

        self.assertEqual(password_response.context["wizard"]["steps"].current, "token")
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertFalse(
            AccessToken.objects.filter(user=user, application=application).exists()
        )

        token = totp(
            device.bin_key, device.step, device.t0, device.digits, device.drift
        )
        token_response = self.client.post(
            login_url,
            {
                "login_view-current_step": "token",
                "token-otp_token": f"{token:0{device.digits}d}",
            },
        )

        self.assertEqual(token_response.status_code, 302)
        authorization_response = self.client.get(token_response.url)

        self.assertEqual(authorization_response.status_code, 200)
        self.assertTrue(authorization_response.wsgi_request.user.is_verified())
