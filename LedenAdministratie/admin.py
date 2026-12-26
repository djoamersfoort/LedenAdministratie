from django.contrib import admin

from LedenAdministratie import models


class MemberAdmin(admin.ModelAdmin):
    exclude = ["foto", "thumbnail"]

    def get_exclude(self, request, obj=None):
        excluded_fields = super().get_exclude(request, obj) or []
        if not request.user.is_superuser:
            excluded_fields = [*excluded_fields, "user"]
            if obj is not None:
                excluded_fields.append("email_address")
        return excluded_fields


class InvoiceAdmin(admin.ModelAdmin):
    exclude = ["pdf"]


admin.site.register(models.Member, MemberAdmin)
admin.site.register(models.MemberType)
admin.site.register(models.Invoice, InvoiceAdmin)
admin.site.register(models.Note)
admin.site.register(models.Setting)
admin.site.register(models.Stripcard)
