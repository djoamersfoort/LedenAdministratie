from django.contrib.auth.backends import ModelBackend

from LedenAdministratie.models import Member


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
