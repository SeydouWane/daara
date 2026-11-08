from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Question, WebinarRegistration

FIELD_CLASSES = "mt-1 block w-full rounded border border-stone-300 px-3 py-2"


class QuizForm(forms.Form):
    """Un champ par question : boutons radio pour une seule bonne réponse, cases à cocher
    sinon. Les réponses sont rendues dans l'ordre de saisie."""

    def __init__(self, *args, quiz, **kwargs):
        super().__init__(*args, **kwargs)
        self.questions = list(quiz.questions.prefetch_related("choices"))
        for question in self.questions:
            choices = [(choice.pk, choice.text) for choice in question.choices.all()]
            if question.kind == Question.Kind.SINGLE:
                field = forms.TypedChoiceField(
                    choices=choices, coerce=int, widget=forms.RadioSelect
                )
            else:
                field = forms.TypedMultipleChoiceField(
                    choices=choices, coerce=int, widget=forms.CheckboxSelectMultiple
                )
            field.label = question.text
            field.error_messages["required"] = _("Answer this question.")
            self.fields[f"question_{question.pk}"] = field

    def answers(self):
        """Réponses au format enregistré : {id de question: [id de choix]}."""
        answers = {}
        for question in self.questions:
            value = self.cleaned_data[f"question_{question.pk}"]
            answers[str(question.pk)] = value if isinstance(value, list) else [value]
        return answers


class WebinarRegistrationForm(forms.ModelForm):
    consent = forms.BooleanField(
        label=_(
            "I agree that DAARA keeps these details to send me the connection link and "
            "news of this webinar."
        )
    )

    class Meta:
        model = WebinarRegistration
        fields = ["first_name", "last_name", "email", "institution"]

    def __init__(self, *args, webinar, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.webinar = webinar
        autocomplete = {
            "first_name": "given-name",
            "last_name": "family-name",
            "email": "email",
            "institution": "organization",
        }
        for name, field in self.fields.items():
            if name in autocomplete:
                field.widget.attrs["class"] = FIELD_CLASSES
                field.widget.attrs["autocomplete"] = autocomplete[name]
            else:
                field.widget.attrs["class"] = "size-4 rounded border-stone-300 accent-brand-700"

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if self.instance.webinar.registrations.filter(email__iexact=email).exists():
            raise forms.ValidationError(_("This address is already registered for this webinar."))
        return email
