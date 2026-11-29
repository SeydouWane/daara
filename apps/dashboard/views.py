from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.admin.utils import construct_change_message
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import PasswordChangeView
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import ProtectedError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.views.generic import ListView, TemplateView, UpdateView

from apps.core.models import Page
from apps.members.models import Axis, Institution, Member, RoleAssignment
from apps.members.permissions import active_assignments, may, may_publish, publishes_somewhere
from apps.projects.models import Project

from . import indicators, manage, navigation
from .forms import INPUT_CLASSES, ProfileForm


def private_statuses(model):
    """Statuts qui gardent un contenu hors du site public (brouillon, à relire), ou None si le
    contenu n'a pas ce circuit de publication (un profil : actif ou alumni)."""
    status = getattr(model, "Status", None)
    if status is None or "draft" not in status.values:
        return None
    return [value for value in ("draft", "pending") if value in status.values]


class DashboardMixin(LoginRequiredMixin):
    """Vues de l'espace : connexion obligatoire, accès réglé par le registre du sidebar."""

    url_name = None

    def has_access(self, user):
        return navigation.is_allowed(user, self.url_name)

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not self.has_access(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def sidebar_current(self):
        """Adresse que le sidebar tient pour la page affichée ; par défaut, la page elle-même."""
        return None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["sidebar"] = navigation.sidebar(
            self.request.user, self.request.path, self.sidebar_current()
        )
        context["assignments"] = active_assignments(self.request.user)
        return context


class HomeView(DashboardMixin, TemplateView):
    """Vue d'ensemble : tâches en attente, activité personnelle et, pour qui suit les
    indicateurs (pas le doctorant), l'équipe en chiffres et ses courbes."""

    template_name = "dashboard/home.html"
    url_name = "dashboard:home"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user, todo = self.request.user, []
        if navigation.is_allowed(user, "dashboard:validation"):
            todo.append(
                {
                    "label": _("Contents to review"),
                    "count": len(indicators.pending_reviews(user)),
                    "url": reverse("dashboard:validation"),
                    "icon": "check",
                }
            )
        if navigation.is_allowed(user, "dashboard:translations"):
            todo.append(
                {
                    "label": _("Contents to translate"),
                    "count": len(missing_translations(user)),
                    "url": reverse("dashboard:translations"),
                    "icon": "globe",
                }
            )
        if may(user, "view", RoleAssignment):
            todo.append(
                {
                    "label": _("Roles expiring within 30 days"),
                    "count": indicators.expiring_roles().count(),
                    "url": reverse("dashboard:manage_list", args=["roles"]),
                    "icon": "clock",
                }
            )
        context["todo"] = todo
        context["mine"] = indicators.personal(user)
        if navigation.is_allowed(user, "dashboard:indicators"):
            context["team"] = indicators.team()
        return context


class PasswordView(DashboardMixin, PasswordChangeView):
    """Changement de mot de passe, pour tout compte connecté."""

    template_name = "dashboard/password.html"
    url_name = "dashboard:password"
    success_url = reverse_lazy("dashboard:password")

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        for name, field in form.fields.items():
            field.widget.attrs["class"] = INPUT_CLASSES
            field.widget.attrs["autocomplete"] = (
                "current-password" if name == "old_password" else "new-password"
            )
        return form

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, _("Your password has been changed."))
        return response


class MyCoursesView(DashboardMixin, TemplateView):
    """Formations suivies par l'utilisateur : avancement, reprise, certificats."""

    template_name = "dashboard/my_courses.html"
    url_name = "dashboard:my_courses"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        enrollments = self.request.user.enrollments.select_related("course", "certificate")
        context["enrollments"] = [
            {"enrollment": enrollment, "progress": enrollment.progress()}
            for enrollment in enrollments
        ]
        return context


class ProfileView(DashboardMixin, UpdateView):
    template_name = "dashboard/profile.html"
    url_name = "dashboard:profile"
    form_class = ProfileForm
    success_url = reverse_lazy("dashboard:profile")

    def get_object(self, queryset=None):
        return self.request.user.member

    def form_valid(self, form):
        messages.success(self.request, _("Your profile has been saved."))
        return super().form_valid(form)


class ValidationQueueView(DashboardMixin, TemplateView):
    """File de validation (module M9) : les contenus soumis à relecture que l'utilisateur peut
    publier. Un responsable d'axe n'y voit que ceux de son axe."""

    template_name = "dashboard/validation.html"
    url_name = "dashboard:validation"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["items"] = [
            {"object": obj, "url": manage.for_model(type(obj)).edit_url(obj)}
            for obj in indicators.pending_reviews(self.request.user)
        ]
        return context


def _missing_languages(obj, field):
    """Langues manquantes d'un champ traduit déjà renseigné dans au moins une langue."""
    values = {code: getattr(obj, f"{field}_{code}") for code in settings.DAARA_EDITORIAL_LANGUAGES}
    if not any(values.values()):
        return []
    return [code for code, value in values.items() if not value]


def missing_translations(user):
    """Contenus à traduire, du plus ancien au plus récent (spec §5.4)."""
    sources = [
        (_("Member biography"), Member.objects.select_related("user"), "bio"),
        (_("Axis description"), Axis.objects.all(), "description"),
        (_("Project description"), Project.objects.all(), "description"),
        (_("Editorial page"), Page.objects.all(), "body"),
    ]
    items = []
    for kind, queryset, field in sources:
        managed = manage.for_model(queryset.model)
        for obj in queryset:
            missing = _missing_languages(obj, field)
            if missing:
                editable = may(user, "change", queryset.model, obj)
                items.append(
                    {
                        "kind": kind,
                        "label": str(obj),
                        "missing": missing,
                        "updated_at": obj.updated_at,
                        "url": managed.edit_url(obj) if editable else None,
                    }
                )
    return sorted(items, key=lambda item: item["updated_at"])


class TranslationsView(DashboardMixin, TemplateView):
    template_name = "dashboard/translations.html"
    url_name = "dashboard:translations"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["items"] = missing_translations(self.request.user)
        return context


class IndicatorsView(DashboardMixin, TemplateView):
    """Tableau de bord de l'équipe : chiffres clés, publications, formation, équilibre entre
    les institutions partenaires. Le tableau de bord observateur complet arrive au lot 4."""

    template_name = "dashboard/indicators.html"
    url_name = "dashboard:indicators"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["team"] = indicators.team()
        context["counters"] = [
            (_("Alumni"), Member.objects.filter(status=Member.Status.ALUMNI).count()),
            (_("Partner institutions"), Institution.objects.filter(is_partner=True).count()),
            (_("Research axes"), Axis.objects.count()),
        ]
        return context


class ManageMixin(DashboardMixin):
    """Pages « Gérer » : le contenu vient du registre (manage.py), les droits des rôles."""

    action = "view"

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.managed = manage.REGISTRY.get(kwargs["key"])
        if self.managed is None:
            raise Http404

    def has_access(self, user):
        return may(user, self.action, self.managed.model)

    def sidebar_current(self):
        # Un module ou une question éclaire le lien de sa formation.
        return self.managed.root().list_url()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        model, singleton, user = self.managed.model, self.managed.singleton, self.request.user
        context["managed"] = self.managed
        context["can_add"] = not singleton and may(user, "add", model)
        return context


class ManageListView(ManageMixin, ListView):
    template_name = "dashboard/manage/list.html"
    paginate_by = 25

    def get(self, request, *args, **kwargs):
        if self.managed.singleton:
            return redirect(self.managed.edit_url(self.managed.model.load()))
        if self.managed.parent:  # les éléments d'une formation se gèrent depuis sa page
            return redirect(self.managed.root().list_url())
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        return self.managed.queryset(self.request.GET.get("q", "").strip())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["headers"] = self.managed.headers()
        # Un contenu qu'on ne peut pas modifier (celui d'un autre membre) se lit sans lien.
        user, model = self.request.user, self.managed.model
        context["rows"] = [
            {
                "object": obj,
                "url": self.managed.edit_url(obj) if may(user, "change", model, obj) else None,
                "cells": self.managed.cells(obj),
            }
            for obj in context["object_list"]
        ]
        context["query"] = query = self.request.GET.get("q", "")
        context["query_string"] = urlencode({"q": query}) if query else ""
        return context


class ManageEditView(ManageMixin, UpdateView):
    """Ajout (sans identifiant dans l'adresse) ou modification d'un contenu, avec ses auteurs
    pour une production. Chaque enregistrement est inscrit au journal des actions."""

    template_name = "dashboard/manage/form.html"

    def has_access(self, user):
        # Les droits portent sur le contenu lui-même : le sien, celui de son axe, une formation
        # que l'on anime… Un ajout est jugé sur le nouveau contenu, rattaché à son parent.
        self.object = self.get_object()
        action = "add" if self.object is None else "change"
        return may(user, action, self.managed.model, self.get_instance())

    def get_form_class(self):
        return self.managed.form

    def get_object(self, queryset=None):
        if "pk" not in self.kwargs:
            return None
        return get_object_or_404(self.managed.model, pk=self.kwargs["pk"])

    def get_instance(self):
        """Contenu modifié, ou nouveau contenu, rattaché à son parent s'il en a un : le
        formulaire et la liste des réponses (ou des auteurs) partagent cet objet."""
        if self.object is not None:
            return self.object
        if not hasattr(self, "_new"):
            self._new = self.managed.model()
            if self.managed.parent:
                pk = self.request.GET.get(self.managed.parent, "")
                if not pk.isdigit():
                    raise Http404
                parent = get_object_or_404(self.managed.parent_model, pk=pk)
                setattr(self._new, self.managed.parent, parent)
        return self._new

    def get_initial(self):
        """Valeurs passées dans l'adresse (?module=…), et rang suivant pour un élément."""
        initial = super().get_initial()
        if self.object is not None:
            return initial
        fields = self.managed.form.base_fields
        initial.update({name: value for name, value in self.request.GET.items() if name in fields})
        if self.managed.parent and "order" in fields:
            parent = getattr(self.get_instance(), self.managed.parent)
            siblings = self.managed.model.objects.filter(**{self.managed.parent: parent})
            initial["order"] = siblings.count() + 1
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.get_instance()
        return kwargs

    def get_form(self, form_class=None):
        """Sans droit de publier, seuls les statuts non publics sont proposés (brouillon, à
        relire), plus le statut actuel du contenu."""
        form = super().get_form(form_class)
        private = private_statuses(self.managed.model)
        field = form.fields.get("status")
        if field and private and not publishes_somewhere(self.request.user, self.managed.model):
            kept = {*private, self.get_instance().status}
            field.choices = [choice for choice in field.choices if choice[0] in kept]
        return form

    def check_scope(self, form):
        """Le contenu modifié doit rester dans ce que l'utilisateur peut gérer : un responsable
        d'axe ne le fait pas sortir de son axe."""
        user, model = self.request.user, self.managed.model
        if self.object is None or may(user, "change", model, form.instance):
            return True
        form.add_error(None, _("After this change you could no longer manage this content."))
        return False

    def check_publication(self, form):
        """Rendre un contenu public demande le droit de le publier (P), ou de le valider (V)
        dans son axe : l'axe choisi dans le formulaire compte."""
        private = private_statuses(self.managed.model)
        status = form.cleaned_data.get("status")
        if not private or status in private or "status" not in form.changed_data:
            return True
        if may_publish(self.request.user, form.instance):
            return True
        form.add_error(
            "status",
            _(
                "You cannot publish this content yourself: save it as a draft or submit it "
                "for review."
            ),
        )
        return False

    def get_formset(self):
        if self.managed.formset is None:
            return None
        data = (self.request.POST, self.request.FILES) if self.request.method == "POST" else ()
        return self.managed.formset(
            *data, instance=self.get_instance(), prefix=self.managed.formset_prefix
        )

    def get_context_data(self, **kwargs):
        instance = self.get_instance()
        kwargs.setdefault("formset", self.get_formset())
        kwargs["trail"] = self.managed.trail(instance)
        kwargs["return_url"] = (
            self.managed.return_url(instance) if not self.managed.singleton else None
        )
        context = super().get_context_data(**kwargs)
        context["can_delete"] = (
            self.object is not None
            and not self.managed.singleton
            and may(self.request.user, "delete", self.managed.model, self.object)
        )
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form, formset = self.get_form(), self.get_formset()
        valid = form.is_valid() and (formset is None or formset.is_valid())
        if valid and self.check_scope(form) and self.check_publication(form):
            return self.save(form, formset)
        return self.render_to_response(self.get_context_data(form=form, formset=formset))

    @transaction.atomic
    def save(self, form, formset):
        is_new = self.object is None
        if is_new and hasattr(form.instance, "created_by_id"):
            form.instance.created_by = self.request.user
        obj = form.save()
        if formset is not None:
            formset.instance = obj
            formset.save()
        LogEntry.objects.log_actions(
            self.request.user.pk,
            [obj],
            ADDITION if is_new else CHANGE,
            construct_change_message(form, [formset] if formset else [], is_new),
            single_object=True,
        )
        messages.success(self.request, _("“%(object)s” has been saved.") % {"object": obj})
        if self.managed.singleton or "continue" in self.request.POST:
            return redirect(self.managed.edit_url(obj))
        return redirect(self.managed.return_url(obj))


class ManageDeleteView(ManageMixin, TemplateView):
    template_name = "dashboard/manage/delete.html"
    action = "delete"

    def has_access(self, user):
        if self.managed.singleton:
            return False
        return may(user, "delete", self.managed.model, self.get_object())

    def get_object(self):
        return get_object_or_404(self.managed.model, pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        obj = self.get_object()
        return super().get_context_data(
            object=obj,
            trail=self.managed.trail(obj),
            return_url=self.managed.return_url(obj),
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        obj = self.get_object()
        label, return_url = str(obj), self.managed.return_url(obj)
        if obj == request.user:
            messages.error(request, _("You cannot delete your own account."))
            return redirect(self.managed.edit_url(obj))
        try:
            with transaction.atomic():
                LogEntry.objects.log_actions(request.user.pk, [obj], DELETION, single_object=True)
                obj.delete()
        except ProtectedError:
            messages.error(
                request,
                _("“%(object)s” is still used elsewhere and cannot be deleted.")
                % {"object": label},
            )
            return redirect(self.managed.edit_url(obj))
        messages.success(request, _("“%(object)s” has been deleted.") % {"object": label})
        return redirect(return_url)


class ActionLogView(DashboardMixin, ListView):
    """Journal des ajouts, modifications et suppressions faits dans l'espace (spec §3.3)."""

    template_name = "dashboard/action_log.html"
    url_name = "dashboard:action_log"
    paginate_by = 50

    def get_queryset(self):
        return LogEntry.objects.select_related("user", "content_type")
