import requests
from django.conf import settings

VERIFY_URL = "https://www.google.com/recaptcha/api/siteverify"
ACTION = "contact"
MIN_SCORE = 0.5


def verify(token: str) -> bool:
    """Check a reCAPTCHA v3 token. Fails closed, except in development without keys"""
    secret = getattr(settings, "RECAPTCHA_SECRET_KEY", "")
    if not secret:
        if not settings.DEBUG:
            print("Contactformulier geblokkeerd: RECAPTCHA_SECRET_KEY ontbreekt")
        return settings.DEBUG
    if not token:
        return False

    try:
        result = requests.post(
            VERIFY_URL, data={"secret": secret, "response": token}, timeout=10
        ).json()
    except requests.RequestException as ex:
        print(f"Fout bij controleren van reCAPTCHA: {ex}")
        return False

    if not result.get("success"):
        print(f"reCAPTCHA afgewezen: {result.get('error-codes')}")
        return False
    return result.get("action") == ACTION and result.get("score", 0) >= MIN_SCORE
