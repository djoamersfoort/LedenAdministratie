from django.contrib.auth.backends import ModelBackend

from LedenAdministratie.models import Member
from LedenAdministratie.utils import Utils


def user_requires_oauth_two_factor(user):
    required_roles = {
        role.strip()
        for role in Utils.get_setting("oauth_2fa_required_roles").split(",")
        if role.strip()
    }
    if not required_roles:
        return False

    try:
        member = user.member
    except Member.DoesNotExist:
        return False

    return member.types.filter(slug__in=required_roles).exists()


def is_user_active(user):
    if not user.is_active:
        return False

    try:
        member = user.member
    except Member.DoesNotExist:
        return True

    if member.is_active():
        return True

    user.is_active = False
    user.save(update_fields=["is_active"])
    return False


class MemberModelBackend(ModelBackend):
    def user_can_authenticate(self, user):
        return super().user_can_authenticate(user) and is_user_active(user)
