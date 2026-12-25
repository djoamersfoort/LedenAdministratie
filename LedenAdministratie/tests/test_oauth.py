import base64
from urllib.parse import urlencode, urlparse

from django.contrib.auth import SESSION_KEY, get_user_model
from django.test import TestCase
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice
from oauth2_provider.models import get_access_token_model, get_application_model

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
    def test_authorization_requires_two_factor_login_before_consent(self):
        user = User.objects.create_user(username="sso_user", password="password")
        device = TOTPDevice.objects.create(user=user, name="default", confirmed=True)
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
