"""Sidebar de l'espace : un seul menu, construit à partir de l'ensemble des rôles actifs.

Chaque lien déclare la condition qui l'affiche ; la même condition protège la vue
(voir DashboardMixin et ManageMixin), si bien que le menu et les accès ne peuvent pas
diverger.
"""

from collections.abc import Callable
from dataclasses import dataclass

from django.contrib.admin.models import LogEntry
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from apps.members.permissions import Module, back_office_letters, can, can_any, may

from . import manage

REVIEWED_MODULES = (
    Module.PROFILES,
    Module.PUBLICATIONS,
    Module.DATASETS,
    Module.MODELS,
    Module.PROJECTS,
    Module.TRAININGS,
    Module.NEWS,
)


def _everyone(user):
    return True


def _has_profile(user):
    return hasattr(user, "member")


def _reviewer(user):
    """Publie les contenus d'autrui : responsable d'axe (V), éditeur ou administrateur (P)."""
    return can_any(user, "V", *REVIEWED_MODULES) or any(
        "P" in back_office_letters(user, module) for module in REVIEWED_MODULES
    )


def _editor(user):
    return can(user, "P", Module.EDITORIAL_PAGES)


def _monitoring(user):
    return can(user, "L", Module.DASHBOARD)


def _action_log(user):
    return may(user, "view", LogEntry)


@dataclass(frozen=True)
class Link:
    label: str
    url_name: str
    allowed: Callable
    args: tuple = ()


def _manage(label, key):
    """Lien vers une page « Gérer », affiché si l'utilisateur peut voir ce contenu."""
    model = manage.REGISTRY[key].model

    def allowed(user):
        return may(user, "view", model)

    return Link(label, "dashboard:manage_list", allowed, (key,))


@dataclass(frozen=True)
class Section:
    title: str
    links: tuple[Link, ...]
    # Section repliée sauf si elle contient la page affichée : les longues listes de gestion
    # ne noient pas les liens de tous les jours.
    collapsible: bool = False


SECTIONS = (
    Section(
        _("My space"),
        (
            Link(_("Overview"), "dashboard:home", _everyone),
            Link(_("My profile"), "dashboard:profile", _has_profile),
            Link(_("My courses"), "dashboard:my_courses", _everyone),
            Link(_("Password"), "dashboard:password", _everyone),
        ),
    ),
    Section(
        _("Follow-up"),
        (
            Link(_("Validation queue"), "dashboard:validation", _reviewer),
            Link(_("Translations"), "dashboard:translations", _editor),
            Link(_("Indicators"), "dashboard:indicators", _monitoring),
        ),
    ),
    # Les sections suivantes suivent les menus de la vitrine.
    Section(
        _("Training and news"),
        (
            _manage(_("Training courses"), "courses"),
            _manage(_("Enrolments"), "enrolments"),
            _manage(_("Certificates"), "certificates"),
            _manage(_("Webinars"), "webinars"),
            _manage(_("Webinar registrations"), "webinar-registrations"),
            _manage(_("News and calls"), "news"),
        ),
        collapsible=True,
    ),
    Section(
        _("Research"),
        (
            _manage(_("Research axes"), "axes"),
            _manage(_("Publications"), "publications"),
            _manage(_("Datasets"), "datasets"),
            _manage(_("Models and code"), "models"),
            _manage(_("Projects"), "projects"),
        ),
        collapsible=True,
    ),
    Section(
        _("Members and partners"),
        (_manage(_("Members"), "members"), _manage(_("Institutions"), "institutions")),
        collapsible=True,
    ),
    Section(
        _("Public site"),
        (
            _manage(_("Home page and footer"), "site"),
            _manage(_("Home page cards"), "home-cards"),
            _manage(_("Pages"), "pages"),
            _manage(_("Open standards"), "standards"),
            _manage(_("Partnership steps"), "partnership-steps"),
        ),
        collapsible=True,
    ),
    Section(
        _("Administration"),
        (
            _manage(_("Accounts"), "accounts"),
            _manage(_("Roles"), "roles"),
            _manage(_("Grades"), "grades"),
            Link(_("Action log"), "dashboard:action_log", _action_log),
        ),
        collapsible=True,
    ),
)

# Vues propres de l'espace (sans paramètre) : leur condition d'accès, par nom d'URL.
_LINKS = {link.url_name: link for section in SECTIONS for link in section.links if not link.args}


def is_allowed(user, url_name):
    return _LINKS[url_name].allowed(user)


def sidebar(user, path="", current=None):
    """Sections visibles pour `user` : une section sans lien autorisé n'apparaît pas.

    Le lien courant est celui dont l'adresse est le plus long début de la page affichée
    (ajout, modification…). `current` remplace cette page : un module de formation éclaire
    ainsi le lien de sa formation. Une section repliable s'ouvre si elle contient ce lien.
    """
    target = current or path
    home = reverse("dashboard:home")
    sections = []
    for section in SECTIONS:
        links = [
            {"label": link.label, "url": reverse(link.url_name, args=link.args)}
            for link in section.links
            if link.allowed(user)
        ]
        if links:
            sections.append(
                {"title": section.title, "links": links, "collapsible": section.collapsible}
            )
    matches = [
        link
        for section in sections
        for link in section["links"]
        if target == link["url"] or (link["url"] != home and target.startswith(link["url"]))
    ]
    best = max(matches, key=lambda link: len(link["url"]), default=None)
    for section in sections:
        for link in section["links"]:
            link["current"] = link is best
        section["open"] = not section["collapsible"] or any(
            link["current"] for link in section["links"]
        )
    return sections
