"""Matrice des droits (spec §3.2) et droits d'un utilisateur aux rôles cumulés.

Lettres : L lire · C créer · M modifier ses contenus · P publier sans validation ·
V valider les contenus d'autrui · A administrer (vaut toutes les autres).

Les droits d'un utilisateur sont l'union de la colonne « visiteur » et des colonnes de ses
rôles actifs. Exemple : un chercheur également responsable d'axe obtient L C M P (chercheur)
plus V (responsable d'axe) sur les publications.
"""

from enum import StrEnum

from .models import Member, Role

ALL = frozenset("LCMPVA")
WRITE = frozenset("CMPV")
VISITOR = "visitor"


class Module(StrEnum):
    EDITORIAL_PAGES = "editorial_pages"
    PROFILES = "profiles"
    PUBLICATIONS = "publications"
    DATASETS = "datasets"
    MODELS = "models"
    PROJECTS = "projects"
    TRAININGS = "trainings"
    REGISTRATIONS = "registrations"
    NEWS = "news"
    DASHBOARD = "dashboard"
    ADMINISTRATION = "administration"


# Recopie du tableau de la spec §3.2, colonne par colonne. Un écart, à la demande du porteur
# de projet : le doctorant n'a pas accès aux indicateurs (ligne DASHBOARD).
_COLUMNS = (
    VISITOR,
    Role.LEARNER,
    Role.PHD_STUDENT,
    Role.RESEARCHER,
    Role.AXIS_LEAD,
    Role.EDITOR,
    Role.EXTERNAL,
    Role.OBSERVER,
    Role.ADMIN,
)
# fmt: off
_ROWS = {
    #                         visit. apprenant doctorant chercheur resp.axe éditeur externe observ. admin
    Module.EDITORIAL_PAGES: ("L",   "L",      "L",      "L",      "L",     "LCMP",  "L",    "L",    "A"),
    Module.PROFILES:        ("L",   "L",      "LCM",    "LCM",    "LCMV",  "LM",    "LM",   "L",    "A"),
    Module.PUBLICATIONS:    ("L",   "L",      "LCM",    "LCMP",   "V",     "LM",    "LCM",  "L",    "A"),
    Module.DATASETS:        ("L",   "L",      "LCM",    "LCMP",   "V",     "LM",    "LCM",  "L",    "A"),
    Module.MODELS:          ("L",   "L",      "LCM",    "LCMP",   "V",     "L",     "LCM",  "L",    "A"),
    Module.PROJECTS:        ("L",   "L",      "L",      "LCMP",   "V",     "LM",    "L",    "L",    "A"),
    Module.TRAININGS:       ("L",   "L",      "L",      "LCM",    "V",     "LCMP",  "",     "L",    "A"),
    Module.REGISTRATIONS:   ("C",   "LM",     "L",      "L",      "L",     "L",     "",     "L",    "A"),
    Module.NEWS:            ("L",   "L",      "CM",     "CM",     "V",     "LCMP",  "",     "L",    "A"),
    Module.DASHBOARD:       ("",    "",       "",       "L",      "L",     "L",     "",     "L",    "A"),
    Module.ADMINISTRATION:  ("",    "",       "",       "",       "",      "",      "",     "",     "A"),
}
# fmt: on
MATRIX = {module: dict(zip(_COLUMNS, row, strict=True)) for module, row in _ROWS.items()}


def active_assignments(user):
    """Affectations actives de `user`, gardées sur l'objet le temps de la requête."""
    cached = getattr(user, "_active_assignments", None)
    if cached is None:
        cached = list(user.role_assignments.active().select_related("axis"))
        user._active_assignments = cached
    return cached


def granted(user, module, *, axis=None):
    """Lettres accordées à `user` sur `module`.

    `axis` limite les droits de responsable d'axe aux contenus de cet axe. Un alumni perd
    ses droits d'écriture mais garde la lecture (spec §3.3).
    """
    letters = set(MATRIX[module][VISITOR])
    if not user.is_authenticated:
        return frozenset(letters)
    for assignment in active_assignments(user):
        if assignment.role == Role.AXIS_LEAD and axis is not None and assignment.axis_id != axis.pk:
            continue
        letters.update(MATRIX[module][assignment.role])
    if user.is_superuser or "A" in letters:
        return ALL
    member = getattr(user, "member", None)
    if member is not None and member.status == Member.Status.ALUMNI:
        letters -= WRITE
    return frozenset(letters)


def can(user, letter, module, *, axis=None):
    return letter in granted(user, module, axis=axis)


def can_any(user, letter, *modules):
    return any(can(user, letter, module) for module in modules)


# Pages « Gérer » de l'espace : le back-office des éditeurs et des administrateurs. Chaque
# contenu relève d'un module de la matrice ; le voir ou le modifier demande M, en ajouter C,
# en supprimer A, sauf exception ci-dessous.
MANAGE_LETTERS = {"view": "M", "add": "C", "change": "M", "delete": "A"}
MANAGE_RULES = {
    # Vitrine : l'éditeur en rédige les textes ; seul l'administrateur crée ou retire une page.
    "core.sitesettings": (Module.EDITORIAL_PAGES, {}),
    "core.homefeature": (Module.EDITORIAL_PAGES, {"delete": "P"}),
    "core.standard": (Module.EDITORIAL_PAGES, {"delete": "P"}),
    "core.partnershipstep": (Module.EDITORIAL_PAGES, {"delete": "P"}),
    "core.page": (Module.EDITORIAL_PAGES, {"add": "A"}),
    # Les axes sont créés par l'administrateur, leurs textes traduits par l'éditeur.
    "members.axis": (Module.EDITORIAL_PAGES, {"add": "A"}),
    "members.member": (Module.PROFILES, {"add": "A"}),
    "research.publication": (Module.PUBLICATIONS, {}),
    "research.dataset": (Module.DATASETS, {}),
    "research.aimodel": (Module.MODELS, {}),
    "projects.project": (Module.PROJECTS, {}),
    # Une formation se supprime comme une production (A) ; ses modules, séquences, tests et
    # questions se retirent en la construisant (P).
    "training.course": (Module.TRAININGS, {}),
    "training.coursemodule": (Module.TRAININGS, {"delete": "P"}),
    "training.sequence": (Module.TRAININGS, {"delete": "P"}),
    "training.quiz": (Module.TRAININGS, {"delete": "P"}),
    "training.question": (Module.TRAININGS, {"delete": "P"}),
    "training.webinar": (Module.TRAININGS, {}),
    # Inscriptions et certificats : l'éditeur les consulte (L) ; seul l'administrateur inscrit
    # quelqu'un ou corrige. Un certificat ne s'ajoute pas à la main (« - » : personne).
    "training.enrollment": (Module.REGISTRATIONS, {"view": "L", "add": "A", "change": "A"}),
    "training.webinarregistration": (
        Module.REGISTRATIONS,
        {"view": "L", "add": "A", "change": "A"},
    ),
    "training.certificate": (Module.REGISTRATIONS, {"view": "L", "add": "-", "change": "A"}),
    "news.newsitem": (Module.NEWS, {}),
    "members.institution": (Module.ADMINISTRATION, {}),
    "members.grade": (Module.ADMINISTRATION, {}),
    "members.user": (Module.ADMINISTRATION, {}),
    "members.roleassignment": (Module.ADMINISTRATION, {}),
    "admin.logentry": (Module.ADMINISTRATION, {}),
}


def is_back_office(user):
    """Éditeur ou administrateur : les seuls à gérer les contenus des autres."""
    return user.is_authenticated and can(user, "P", Module.EDITORIAL_PAGES)


# Équipe de recherche : doctorants, chercheurs et responsables d'axe ne sont pas des visiteurs.
# Dans leur espace, ils voient tous les contenus de l'équipe (L), en ajoutent selon la matrice
# (C) et modifient les leurs (M) ; le responsable d'axe valide (V) et, pour les profils,
# modifie (M) dans son axe seulement. Supprimer reste réservé à l'administrateur.
TEAM_ROLES = frozenset({Role.PHD_STUDENT, Role.RESEARCHER, Role.AXIS_LEAD})
CONTRIBUTOR_ROLES = frozenset({Role.PHD_STUDENT, Role.RESEARCHER})
BACK_OFFICE_ROLES = frozenset({Role.EDITOR, Role.ADMIN})
TEAM_CONTENTS = frozenset(
    {
        "research.publication",
        "research.dataset",
        "research.aimodel",
        "projects.project",
        "training.course",
        "training.webinar",
        "news.newsitem",
        "members.member",
    }
)
# Éléments d'une formation : construire une formation, c'est la modifier. Chemin vers elle.
COURSE_PARTS = {
    "training.coursemodule": ("course",),
    "training.sequence": ("module", "course"),
    "training.quiz": ("course",),
    "training.question": ("quiz", "course"),
}
# Ce qui fait d'un contenu celui d'un membre, en plus de l'avoir créé : auteurs, porteur,
# formateurs, intervenants. Son propre profil se modifie dans « Mon profil ».
OWNERS = {
    "research.publication": "members",
    "research.dataset": "members",
    "research.aimodel": "members",
    "projects.project": "lead",
    "training.course": "instructors",
    "training.webinar": "speakers",
}


def _role_letters(user, module, roles, axes=None):
    """Lettres données par les rôles actifs de `user` parmi `roles`. Un rôle de responsable
    d'axe ne compte que si son axe est dans `axes` (None : n'importe lequel)."""
    letters = set()
    for assignment in active_assignments(user):
        if assignment.role not in roles:
            continue
        if assignment.role == Role.AXIS_LEAD and axes is not None:
            if assignment.axis_id not in axes:
                continue
        letters.update(MATRIX[module][assignment.role])
    if "A" in letters:
        return set(ALL)
    member = getattr(user, "member", None)
    if member is not None and member.status == Member.Status.ALUMNI:
        letters -= WRITE
    return letters


def back_office_letters(user, module):
    if user.is_superuser:
        return set(ALL)
    return _role_letters(user, module, BACK_OFFICE_ROLES)


def is_team(user):
    return any(assignment.role in TEAM_ROLES for assignment in active_assignments(user))


def axes_of(obj):
    """Axes d'un contenu : son axe, ou ceux d'un profil."""
    if getattr(obj, "axis_id", None):
        return {obj.axis_id}
    if isinstance(obj, Member) and obj.pk:
        return set(obj.axes.values_list("pk", flat=True))
    return set()


def owns(user, obj):
    """`obj` est un contenu de `user` : il l'a créé, ou en est auteur, porteur, formateur…"""
    if obj.pk is None:
        return True  # contenu en cours de création
    if getattr(obj, "created_by_id", None) == user.pk:
        return True
    member = getattr(user, "member", None)
    relation = OWNERS.get(obj._meta.label_lower)
    if member is None or relation is None:
        return False
    if relation == "lead":
        return obj.lead_id == member.pk
    return getattr(obj, relation).filter(pk=member.pk).exists()


def _course_of(obj):
    for name in COURSE_PARTS[obj._meta.label_lower]:
        obj = getattr(obj, name)
    return obj


def may(user, action, model, obj=None):
    """`action` (view, add, change, delete) permise à `user` sur `model` dans l'espace, ou
    sur le contenu `obj` (en cours de création pour un ajout)."""
    if not user.is_authenticated:
        return False
    label = model._meta.label_lower
    module, exceptions = MANAGE_RULES[label]
    letter = exceptions.get(action, MANAGE_LETTERS[action])
    if letter in back_office_letters(user, module):
        return True
    if label in COURSE_PARTS:
        if obj is None:
            return False
        course = _course_of(obj)
        return may(user, "change", type(course), course)
    if label not in TEAM_CONTENTS or not is_team(user):
        return False
    own = _role_letters(user, module, CONTRIBUTOR_ROLES)
    if action == "view":
        return "L" in granted(user, module)
    if action == "add":
        return letter in own | _role_letters(user, module, {Role.AXIS_LEAD})
    if action == "change":
        if obj is None:  # au moins un contenu de ce type
            return bool({"M", "V"} & (own | _role_letters(user, module, {Role.AXIS_LEAD})))
        if "M" in own and owns(user, obj):
            return True
        return bool({"M", "V"} & _role_letters(user, module, {Role.AXIS_LEAD}, axes_of(obj)))
    return False


def may_publish(user, obj):
    """`user` peut rendre `obj` public sans passer par la validation : l'éditeur ou
    l'administrateur (P), le responsable de son axe (V), ou son auteur s'il a P (chercheur)."""
    module = MANAGE_RULES[obj._meta.label_lower][0]
    if "P" in back_office_letters(user, module):
        return True
    if "V" in _role_letters(user, module, {Role.AXIS_LEAD}, axes_of(obj)):
        return True
    return "P" in _role_letters(user, module, CONTRIBUTOR_ROLES) and owns(user, obj)


def publishes_somewhere(user, model):
    """`user` peut publier au moins un contenu de ce type (choix de statut proposés)."""
    module = MANAGE_RULES[model._meta.label_lower][0]
    letters = back_office_letters(user, module) | _role_letters(
        user, module, CONTRIBUTOR_ROLES | {Role.AXIS_LEAD}
    )
    return bool({"P", "V"} & letters)
