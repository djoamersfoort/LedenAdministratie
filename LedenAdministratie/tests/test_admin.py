from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import RequestFactory, TestCase

from LedenAdministratie.admin import MemberAdmin
from LedenAdministratie.models import Member

User = get_user_model()


class MemberAdminTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create(
            first_name="Admin",
            last_name="Tester",
            gebdat="2000-01-01",
            geslacht="m",
            email_address="admintester@example.com",
            straat="Straat 1",
            postcode="1234 AB",
            woonplaats="Amersfoort",
            aanmeld_datum="2020-01-01",
        )
        self.model_admin = MemberAdmin(Member, admin.site)
        self.request = RequestFactory().get("/admin/")
        self.request.user = User.objects.create_user(
            username="staff", password="password", is_staff=True
        )
        self.request.user.user_permissions.add(
            Permission.objects.get(codename="change_member")
        )

    def test_non_superuser_cannot_edit_member_account_fields_in_admin(self):
        form_class = self.model_admin.get_form(self.request, self.member)

        self.assertNotIn("email_address", form_class.base_fields)
        self.assertNotIn("user", form_class.base_fields)

    def test_superuser_can_edit_member_account_fields_in_admin(self):
        self.request.user.is_superuser = True

        form_class = self.model_admin.get_form(self.request, self.member)

        self.assertIn("email_address", form_class.base_fields)
        self.assertIn("user", form_class.base_fields)

    def test_non_superuser_cannot_assign_existing_user_when_adding_member(self):
        form_class = self.model_admin.get_form(self.request)

        self.assertIn("email_address", form_class.base_fields)
        self.assertNotIn("user", form_class.base_fields)
