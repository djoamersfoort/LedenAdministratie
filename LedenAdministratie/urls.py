"""LedenAdministratie URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/1.8/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  url(r'^$', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  url(r'^$', Home.as_view(), name='home')
Including another URLconf
    1. Add an import:  from blog import urls as blog_urls
    2. Add a URL to urlpatterns:  url(r'^blog/', include(blog_urls))
"""

from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, include
from django.views.generic import TemplateView
from oauth2_provider import urls as oauth2_urls
from two_factor.admin import AdminSiteOTPRequired
from two_factor.urls import urlpatterns as tf_urls
from two_factor.views import LoginView

from LedenAdministratie import views, api

admin.site.__class__ = AdminSiteOTPRequired

oauth2_patterns = (
    oauth2_urls.metadata_urlpatterns
    + [
        (
            path("authorize/", views.OAuthAuthorizationView.as_view(), name="authorize")
            if pattern.name == "authorize"
            else (
                path(
                    "device-confirm/<slug:client_id>/<slug:user_code>",
                    views.OAuthDeviceConfirmView.as_view(),
                    name="device-confirm",
                )
                if pattern.name == "device-confirm"
                else pattern
            )
        )
        for pattern in oauth2_urls.base_urlpatterns
    ]
    + oauth2_urls.oidc_urlpatterns
)
urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "accounts/password_reset/",
        auth_views.PasswordResetView.as_view(),
        name="password_reset",
    ),
    path(
        "accounts/password_reset/done/",
        auth_views.PasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "accounts/reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "accounts/reset/done/",
        auth_views.PasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    path(
        "accounts/password_change/",
        auth_views.PasswordChangeView.as_view(),
        name="password_change",
    ),
    path(
        "accounts/password_change/done/",
        auth_views.PasswordChangeDoneView.as_view(),
        name="password_change_done",
    ),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("tinymce/", include("tinymce.urls")),
    path("members/<filter_slug>/", views.MemberListView.as_view(), name="members"),
    path("members/", views.MemberListView.as_view(), name="members"),
    path("export/", views.ExportView.as_view(), name="export"),
    path("member/edit/<int:pk>/", views.MemberUpdateView.as_view(), name="lid_edit"),
    path(
        "member/delete/<int:pk>/", views.MemberDeleteView.as_view(), name="lid_delete"
    ),
    path("member/create/", views.MemberCreateView.as_view(), name="lid_create"),
    path(
        "member/addnote/<int:member_id>/",
        views.MemberAddNoteView.as_view(),
        name="lid_addnote",
    ),
    path(
        "member/delnote/<int:pk>",
        views.MemberDeleteNoteView.as_view(),
        name="lid_delnote",
    ),
    path(
        "member/editnote/<int:pk>",
        views.MemberEditNoteView.as_view(),
        name="lid_editnote",
    ),
    path(
        "member/download_note_attachment/<int:pk>",
        views.MemberDownloadNoteAttachmentView.as_view(),
        name="download_note_attachment",
    ),
    path("todolist/", views.TodoListView.as_view(), name="todolist"),
    path("invoice/create/", views.InvoiceCreateView.as_view(), name="invoice_create"),
    path(
        "invoice/create/<int:member_id>/",
        views.InvoiceCreateView.as_view(),
        name="invoice_create_for",
    ),
    path(
        "invoice/display/<int:pk>",
        views.InvoiceDisplayView.as_view(),
        name="invoice_display",
    ),
    path(
        "invoice/delete/<int:pk>",
        views.InvoiceDeleteView.as_view(),
        name="invoice_delete",
    ),
    path(
        "invoice/payment/", views.InvoicePaymentView.as_view(), name="invoice_payment"
    ),
    path("invoice/search/", views.InvoiceSearchView.as_view(), name="invoice_search"),
    path(
        "invoice/pay_full/<int:pk>",
        views.InvoicePayFullView.as_view(),
        name="invoice_pay_full",
    ),
    path(
        "invoice/pay_part/<int:pk>",
        views.InvoicePayPartView.as_view(),
        name="invoice_pay_part",
    ),
    path(
        "invoice/pay_part/<int:pk>/<int:member_id>",
        views.InvoicePayPartView.as_view(),
        name="invoice_pay_part",
    ),
    path("invoice/send/", views.InvoiceSendView.as_view(), name="invoice_send"),
    path(
        "stripcard/create/<int:member_id>/",
        views.StripcardCreateView.as_view(),
        name="stripcard_create_for",
    ),
    path(
        "stripcard/delete/<int:pk>",
        views.StripcardDeleteView.as_view(),
        name="stripcard_delete",
    ),
    path("email/send/", views.EmailSendView.as_view(), name="email_send"),
    path("email/log/", views.EmailLogView.as_view(), name="email_log"),
    path("contact/", views.ContactView.as_view(), name="contact"),
    path(
        "contact/verzonden/",
        TemplateView.as_view(template_name="public/contact_sent.html"),
        name="contact_sent",
    ),
    path("aanmelden/", views.SignupView.as_view(), name="signup"),
    path(
        "aanmelden/verzonden/",
        TemplateView.as_view(template_name="public/signup_sent.html"),
        name="signup_sent",
    ),
    path("triage/", views.TriageView.as_view(), name="triage"),
    path("settings/", views.SettingsView.as_view(), name="settings"),
    path("api/v1/smoelenboek/", api.ApiV1Smoelenboek.as_view()),
    path(
        "api/v1/smoelenboek/<int:pk>/<int:expiry>/",
        api.ApiV1SmoelenboekSigned.as_view(),
        name="smoelenboek_signed",
    ),
    path("api/v1/smoelenboek/<int:pk>/", api.ApiV1SmoelenboekUser.as_view()),
    path("api/v1/member/details", api.ApiV1UserDetails.as_view()),
    path("o/", include((oauth2_patterns, "oauth2_provider"))),
    path("logged_in/", views.LoggedInView.as_view(), name="logged_in"),
    path("profile/", views.Profile.as_view(), name="profile"),
    path("", include(tf_urls)),
    path("", LoginView.as_view(), name="login"),
]
