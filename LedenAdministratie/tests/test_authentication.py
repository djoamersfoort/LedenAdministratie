from django.contrib.auth import SESSION_KEY, get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

User = get_user_model()
FAST_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class TwoFactorLoginTests(TestCase):
    login_url = reverse("two_factor:login")

    def create_user(self, username):
        return User.objects.create_user(username=username, password="password")

    def post_password(self, user):
        self.client.get(self.login_url)
        return self.client.post(
            self.login_url,
            {
                "login_view-current_step": "auth",
                "auth-username": user.username,
                "auth-password": "password",
            },
        )

    def otp_token(self, device):
        token = totp(
            device.bin_key, device.step, device.t0, device.digits, device.drift
        )
        return f"{token:0{device.digits}d}"

    def test_regular_user_without_two_factor_can_login_with_password(self):
        user = self.create_user("regular_user")

        response = self.post_password(user)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session[SESSION_KEY], str(user.pk))

    def test_regular_user_with_two_factor_can_login_with_valid_otp(self):
        user = self.create_user("two_factor_user")
        device = TOTPDevice.objects.create(user=user, name="default", confirmed=True)

        password_response = self.post_password(user)

        self.assertEqual(password_response.status_code, 200)
        self.assertEqual(password_response.context["wizard"]["steps"].current, "token")
        self.assertNotIn(SESSION_KEY, self.client.session)

        token_response = self.client.post(
            self.login_url,
            {
                "login_view-current_step": "token",
                "token-otp_token": self.otp_token(device),
            },
        )

        self.assertEqual(token_response.status_code, 302)
        self.assertEqual(self.client.session[SESSION_KEY], str(user.pk))
        verified_response = self.client.get(reverse("logged_in"))
        self.assertTrue(verified_response.wsgi_request.user.is_verified())

    def test_regular_user_with_two_factor_cannot_login_with_invalid_otp(self):
        user = self.create_user("invalid_otp_user")
        device = TOTPDevice.objects.create(user=user, name="default", confirmed=True)
        password_response = self.post_password(user)
        self.assertEqual(password_response.context["wizard"]["steps"].current, "token")
        valid_token = int(self.otp_token(device))
        invalid_token = f"{(valid_token + 1) % (10 ** device.digits):0{device.digits}d}"

        response = self.client.post(
            self.login_url,
            {
                "login_view-current_step": "token",
                "token-otp_token": invalid_token,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["wizard"]["steps"].current, "token")
        self.assertNotIn(SESSION_KEY, self.client.session)
