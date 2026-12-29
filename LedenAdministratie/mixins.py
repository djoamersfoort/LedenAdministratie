from django.conf import settings
from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponseForbidden
from django.urls import reverse
from django.views import View
from oauth2_provider.views import ClientProtectedResourceView
from two_factor.utils import default_device

from LedenAdministratie.authentication import is_user_active
from LedenAdministratie.models import Member
from LedenAdministratie.utils import Utils


class PermissionRequiredMixin(UserPassesTestMixin):
    required_permission = "LedenAdministratie.view_member"

    def check_user(self, user):
        if (
            user.is_authenticated
            and user.has_perm(self.required_permission)
            and is_user_active(user)
        ):
            return True
        return False

    def test_func(self):
        return self.check_user(self.request.user)


class AllowListedClientCredentialsMixin(ClientProtectedResourceView):
    allowed_client_ids: list[str] | None = None

    def get_allowed_client_ids(self):
        if self.allowed_client_ids is not None:
            return self.allowed_client_ids
        return getattr(settings, "SMOELENBOEK_API_ALLOWED_CLIENTS", [])

    def dispatch(self, request, *args, **kwargs):
        if request.method.upper() == "OPTIONS":
            return super().dispatch(request, *args, **kwargs)

        # Set by oauth2_provider.middleware.OAuth2ExtraTokenMiddleware
        if not hasattr(request, "access_token"):
            return HttpResponseForbidden()

        token = request.access_token
        if not token.is_valid() or token.user is not None:
            return HttpResponseForbidden()

        client_id = token.application.client_id
        if client_id not in self.get_allowed_client_ids():
            return HttpResponseForbidden()
        return super().dispatch(request, *args, **kwargs)


class OAuthTwoFactorRequiredMixin(View):
    def dispatch(self, request, *args, **kwargs):
        required_roles = {
            role.strip()
            for role in Utils.get_setting("oauth_2fa_required_roles").split(",")
            if role.strip()
        }
        if request.user.is_authenticated and required_roles:
            try:
                member = request.user.member
            except Member.DoesNotExist:
                member = None
            if (
                member
                and member.types.filter(slug__in=required_roles).exists()
                and not request.user.is_verified()
            ):
                view_name = (
                    "two_factor:login"
                    if default_device(request.user)
                    else "two_factor:setup"
                )
                return redirect_to_login(request.get_full_path(), reverse(view_name))
        return super().dispatch(request, *args, **kwargs)
