from datetime import date

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone
from django.utils.text import get_valid_filename
from tinymce.widgets import TinyMCE

from LedenAdministratie import recaptcha
from LedenAdministratie.models import Member, MemberType, Note, Invoice, Stripcard
from LedenAdministratie.invoice import INVOICE_TYPES


class MemberForm(forms.ModelForm):
    foto = forms.ImageField(required=False)
    gebdat = forms.DateField(
        widget=forms.DateInput(format="%d-%m-%Y"),
        input_formats=settings.DATETIME_INPUT_FORMATS,
    )
    aanmeld_datum = forms.DateField(
        widget=forms.DateInput(format="%d-%m-%Y"),
        input_formats=settings.DATETIME_INPUT_FORMATS,
        initial=date.today(),
    )
    afmeld_datum = forms.DateField(
        widget=forms.DateInput(format="%d-%m-%Y"),
        input_formats=settings.DATETIME_INPUT_FORMATS,
        required=False,
    )

    class Meta:
        model = Member
        # pylint: disable-next=modelform-uses-exclude
        exclude = ["thumbnail", "user", "pending"]

    def save(self, commit=True):
        if "foto" in self.changed_data:
            data = self.cleaned_data["foto"]
            if isinstance(data, UploadedFile):
                data = data.file.read()
            self.instance.foto = data
            # Force re-gen of thumbnail
            self.instance.thumbnail = None
        return super().save(commit)


class ExportForm(forms.Form):
    filter_slug = forms.ModelChoiceField(
        label="Filter",
        required=False,
        empty_label="Alles",
        queryset=MemberType.objects.all(),
    )


class LidNoteForm(forms.ModelForm):
    attachment = forms.FileField(required=False)

    class Meta:
        model = Note
        fields = ["text", "done", "attachment"]

    def save(self, commit=True):
        uploaded_attachment = self.cleaned_data.get("attachment")
        if isinstance(uploaded_attachment, UploadedFile):
            self.instance.attachment = uploaded_attachment.read()
            self.instance.attachment_name = (
                get_valid_filename(uploaded_attachment.name)[:255] or "attachment"
            )
        return super().save(commit)


class InvoiceCreateForm(forms.Form):
    invoice_types = forms.ChoiceField(choices=INVOICE_TYPES)
    members = forms.ModelMultipleChoiceField(
        queryset=Member.objects.all(), widget=forms.CheckboxSelectMultiple
    )


class InvoiceLineForm(forms.Form):
    description = forms.CharField(max_length=200, required=False)
    count = forms.IntegerField()
    amount = forms.DecimalField(max_digits=7, decimal_places=2)


class InvoicePartialPaymentForm(forms.ModelForm):
    class Meta:
        model = Invoice
        fields = ["amount_payed"]


class InvoiceSelectionForm(forms.Form):
    invoices = forms.ModelMultipleChoiceField(
        queryset=Invoice.objects.all(), widget=forms.CheckboxSelectMultiple
    )


class InvoiceSearchForm(forms.Form):
    invoice_number = forms.CharField(required=True, help_text="Factuur nummer")

    def clean_invoice_number(self):
        invoice_number = self.cleaned_data["invoice_number"]
        if not Invoice.objects.filter(pk__contains=invoice_number).exists():
            raise ValidationError("Factuur niet gevonden")
        return self.cleaned_data["invoice_number"]


class EmailSendForm(forms.Form):
    VALID_RECIPIENTS = (
        ("members", "Leden"),
        ("parents", "Ouders"),
        ("begeleiders", "Begeleiders"),
        ("ondersteuning", "Ondersteuning"),
        ("self", "Mezelf"),
    )
    REPLY_TO = (
        ("info", settings.EMAIL_SENDER),
        ("lanparty", settings.EMAIL_LANPARTY),
        ("personal", "Persoonlijke Mail"),
    )
    reply_to = forms.ChoiceField(choices=REPLY_TO)
    recipients = forms.MultipleChoiceField(
        choices=VALID_RECIPIENTS, widget=forms.CheckboxSelectMultiple
    )
    subject = forms.CharField(max_length=255)
    body = forms.CharField(widget=TinyMCE(mce_attrs={"cols": 80, "height": 500}))
    attachment = forms.FileField(required=False)


class SettingsForm(forms.Form):
    oauth_2fa_required_roles = forms.MultipleChoiceField(
        choices=(),
        required=False,
        label="Rollen waarvoor 2FA verplicht is bij OAuth2",
        widget=forms.CheckboxSelectMultiple,
    )
    invoice_amount_year = forms.DecimalField(
        max_digits=7,
        decimal_places=2,
        required=True,
        initial=175.00,
        label="Factuurbedrag voor 1 jaar",
    )
    invoice_amount_year_senior = forms.DecimalField(
        max_digits=7,
        decimal_places=2,
        required=True,
        initial=215.00,
        label="Factuurbedrag voor 1 jaar, Senior lid",
    )
    invoice_amount_day = forms.DecimalField(
        max_digits=7,
        decimal_places=2,
        required=True,
        initial=6.00,
        label="Factuurbedrag per dag (strippenkaart)",
    )
    invoice_amount_month = forms.DecimalField(
        max_digits=7,
        decimal_places=2,
        required=True,
        initial=14.50,
        label="Kortingsbedrag per maand na 1 maart",
    )
    invoice_amount_sponsor = forms.DecimalField(
        max_digits=7,
        decimal_places=2,
        required=True,
        initial=150.00,
        label="Factuurbedrag voor 1 jaar, Sponsor",
    )
    welcome_pdf_location = forms.CharField(
        max_length=1024,
        required=True,
        label="Locatie van DJO Welkom PDF",
        initial="https://",
    )
    contact_form_email = forms.EmailField(
        max_length=254,
        required=False,
        label="Ontvanger van contactberichten en nieuwe aanmeldingen",
        help_text=f"Indien leeg: {settings.EMAIL_SENDER}",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["oauth_2fa_required_roles"].choices = (
            MemberType.objects.values_list("slug", "display_name")
        )


class PublicForm(forms.Form):
    """Base for forms which can be used without an account"""

    recaptcha_action = ""
    recaptcha = forms.CharField(required=False, widget=forms.HiddenInput)

    def clean_first_name(self):
        # Used in the subject, which can't contain newlines
        return " ".join(self.cleaned_data["first_name"].split())

    def clean_last_name(self):
        return " ".join(self.cleaned_data["last_name"].split())

    def clean(self):
        super().clean()
        # Only verify complete forms, a token can be verified just once
        if not self.errors and not recaptcha.verify(
            self.cleaned_data["recaptcha"], self.recaptcha_action
        ):
            raise ValidationError(
                "We konden niet controleren of u een mens bent. Probeer het nog eens, "
                "of mail ons via info@djoamersfoort.nl."
            )
        return self.cleaned_data


class ContactForm(PublicForm):
    recaptcha_action = "contact"
    first_name = forms.CharField(
        max_length=40,
        label="Voornaam",
        widget=forms.TextInput(attrs={"autocomplete": "given-name"}),
    )
    last_name = forms.CharField(
        max_length=100,
        label="Achternaam",
        widget=forms.TextInput(attrs={"autocomplete": "family-name"}),
    )
    email = forms.EmailField(
        max_length=254,
        label="Email adres",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )
    message = forms.CharField(
        max_length=5000, label="Uw bericht", widget=forms.Textarea(attrs={"rows": 8})
    )
    consent = forms.BooleanField(
        label="Ik stem ermee in dat DJO mijn ingediende informatie opslaat "
        "zodat zij op mijn vraag kunnen reageren."
    )


# PublicForm has to come first: ModelForm.clean() doesn't call super()
class SignupForm(PublicForm, forms.ModelForm):
    recaptcha_action = "aanmelden"

    membership = forms.ChoiceField(
        label="Soort lidmaatschap",
        choices=(
            ("member", "Regulier abonnement (per jaar)"),
            ("strippenkaart", "Strippenkaart (10 keer, 2 jaar geldig)"),
        ),
        widget=forms.RadioSelect,
    )
    days = forms.TypedChoiceField(
        label="Aantal dagen",
        choices=((1, "Alleen vrijdag of zaterdag"), (2, "Zowel vrijdag als zaterdag")),
        coerce=int,
        widget=forms.RadioSelect,
    )
    media_toestemming = forms.TypedChoiceField(
        label="Media toestemming",
        help_text="We maken voor DJO graag promotiemateriaal "
        "(waaronder social media, flyers en de website).",
        choices=(
            (
                1,
                "Ik heb geen bezwaar dat beeldmateriaal van mijn kind hiervoor gebruikt wordt.",
            ),
            (3, "Wel bezwaar"),
        ),
        coerce=int,
        widget=forms.RadioSelect,
    )
    gebdat = forms.DateField(
        label="Geboortedatum",
        widget=forms.DateInput(
            format="%Y-%m-%d", attrs={"type": "date", "autocomplete": "off"}
        ),
        input_formats=["%Y-%m-%d", "%d-%m-%Y"],
    )
    # The address also becomes the username, which is limited to 150 characters
    email_address = forms.EmailField(max_length=150, label="E-mailadres lid")
    email_ouders = forms.EmailField(
        max_length=200,
        label="E-mailadres ouders",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )
    remarks = forms.CharField(
        max_length=5000,
        required=False,
        label="Overige opmerkingen",
        widget=forms.Textarea(attrs={"rows": 4}),
    )
    consent = forms.BooleanField(
        label="Ik stem ermee in dat DJO mijn ingediende informatie opslaat "
        "zodat zij mijn aanmelding kunnen verwerken."
    )

    class Meta:
        model = Member
        fields = [
            "first_name",
            "last_name",
            "email_address",
            "email_ouders",
            "telnr_ouders",
            "gebdat",
            "straat",
            "postcode",
            "woonplaats",
            "days",
            "hoe_gevonden",
            "media_toestemming",
        ]
        labels = {
            "first_name": "Voornaam",
            "last_name": "Achternaam",
            "telnr_ouders": "Telefoonnummer ouders",
            "straat": "Straat en huisnummer",
            "hoe_gevonden": "Hoe heeft u DJO Amersfoort gevonden?",
        }
        widgets = {
            "telnr_ouders": forms.TelInput(attrs={"autocomplete": "tel"}),
            "straat": forms.TextInput(attrs={"autocomplete": "street-address"}),
            "postcode": forms.TextInput(attrs={"autocomplete": "postal-code"}),
            "woonplaats": forms.TextInput(attrs={"autocomplete": "address-level2"}),
        }

    def clean_gebdat(self):
        gebdat = self.cleaned_data["gebdat"]
        if not date(1900, 1, 1) <= gebdat <= date.today():
            raise ValidationError("Vul een geldige geboortedatum in.")
        return gebdat


class StripcardForm(forms.ModelForm):
    class Meta:
        model = Stripcard
        fields = ["issue_date", "expiration_date", "count", "create_invoice"]

    create_invoice = forms.BooleanField(required=False, initial=True)

    def get_initial_for_field(self, field, field_name):
        if field_name == "issue_date":
            return timezone.now()
        if field_name == "expiration_date":
            return timezone.now() + timezone.timedelta(days=2 * 365)
        return super().get_initial_for_field(field, field_name)
