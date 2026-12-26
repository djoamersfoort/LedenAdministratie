import runpy
from pathlib import Path

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, override_settings


class PasswordPolicyTests(SimpleTestCase):
    def test_example_settings_reject_a_one_character_password(self):
        settings_path = Path(__file__).resolve().parents[1] / "settings.py.example"
        example_settings = runpy.run_path(str(settings_path))

        with override_settings(
            AUTH_PASSWORD_VALIDATORS=example_settings["AUTH_PASSWORD_VALIDATORS"]
        ):
            with self.assertRaises(ValidationError):
                validate_password("1")
