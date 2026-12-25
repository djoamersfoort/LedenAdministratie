from types import SimpleNamespace

from django.contrib import admin
from django.test import RequestFactory, SimpleTestCase
from django.urls import Resolver404, resolve, reverse


class AuthenticationUrlTests(SimpleTestCase):
    def test_admin_requires_otp_verification(self):
        resolve("/admin/")
        request = RequestFactory().get("/admin/")
        request.user = SimpleNamespace(
            is_active=True,
            is_staff=True,
            is_verified=lambda: False,
        )

        self.assertFalse(admin.site.has_permission(request))

    def test_password_only_login_url_is_unavailable(self):
        with self.assertRaises(Resolver404):
            resolve("/accounts/login/")

    def test_password_reset_and_change_routes_are_available(self):
        route_names = (
            "password_reset",
            "password_reset_done",
            "password_reset_confirm",
            "password_reset_complete",
            "password_change",
            "password_change_done",
        )
        for route_name in route_names:
            kwargs = (
                {"uidb64": "uid", "token": "token"}
                if route_name == "password_reset_confirm"
                else None
            )
            with self.subTest(route_name=route_name):
                self.assertIsNotNone(resolve(reverse(route_name, kwargs=kwargs)))
