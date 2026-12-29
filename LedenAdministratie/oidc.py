from oauth2_provider.oauth2_validators import OAuth2Validator
from two_factor.utils import default_device

from LedenAdministratie.authentication import (
    is_user_active,
    user_requires_oauth_two_factor,
)


# pylint: disable=abstract-method
class DJOOAuth2Validator(OAuth2Validator):
    # Mapping of claim -> required scope
    oidc_claim_scope = {
        "sub": "openid",
        "account_type": "user/basic",
        "stripcard": "user/basic",
        "days": "user/basic",
        "given_name": "user/names",
        "family_name": "user/names",
        "email": "user/email",
        "aanmelden": "aanmelden",
        "media": "media",
        "corvee": "corvee",
    }

    # This needs to be without the 'request' parameter + lambda's to support claim discovery
    # pylint: disable=arguments-differ
    def get_additional_claims(self) -> dict:
        return {
            "given_name": lambda request: request.user.first_name,
            "family_name": lambda request: request.user.last_name,
            "email": lambda request: request.user.email,
            "aanmelden": lambda request: True,
            "media": lambda request: True,
            "account_type": lambda request: request.user.member.idp_types(),
            "days": lambda request: request.user.member.days,
            "stripcard": lambda request: (
                {
                    "count": request.user.member.active_stripcard.count,
                    "used": request.user.member.active_stripcard.used,
                    "expires": request.user.member.active_stripcard.expiration_date,
                }
                if request.user.member.active_stripcard
                else None
            ),
            "corvee": lambda request: True,
        }

    def validate_user(
        self, username, password, client, request, *args, **kwargs
    ) -> bool:
        if not super().validate_user(
            username, password, client, request, *args, **kwargs
        ):
            # User doesn't exist or is not active
            return False
        return is_user_active(request.user)

    def validate_bearer_token(self, token, scopes, request) -> bool:
        if not super().validate_bearer_token(token, scopes, request):
            return False
        return request.user is None or is_user_active(request.user)

    def validate_refresh_token(
        self, refresh_token, client, request, *args, **kwargs
    ) -> bool:
        if not super().validate_refresh_token(
            refresh_token, client, request, *args, **kwargs
        ):
            return False
        if request.user is None:
            return True
        if not is_user_active(request.user):
            return False
        return not (
            user_requires_oauth_two_factor(request.user)
            and not default_device(request.user)
        )
