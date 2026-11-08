"""Chiffres de l'espace : indicateurs de l'équipe (tableau de bord du module M9), chiffres
personnels et tâches en attente de la vue d'ensemble. Tout se calcule à la demande."""

import datetime

from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from apps.members.models import Institution, Member, RoleAssignment
from apps.members.permissions import may_publish
from apps.news.models import NewsItem
from apps.projects.models import Project
from apps.research.models import AIModel, Dataset, Production, Publication
from apps.training.models import (
    Certificate,
    Course,
    Enrollment,
    Webinar,
    WebinarRegistration,
)

from . import charts

YEARS = 10
MONTHS = 12
# Contenus soumis à relecture : la file de validation et les soumissions de chacun.
REVIEWED = (Publication, Dataset, AIModel, Course, Webinar, NewsItem)


def per_year(queryset, years=YEARS):
    """[(année, nombre)] des `years` dernières années, années sans rien comprises."""
    current = timezone.localdate().year
    first = current - years + 1
    # order_by() vide : le tri du modèle (année, titre) se glisserait dans le GROUP BY et
    # compterait chaque titre à part.
    counts = dict(
        queryset.filter(year__gte=first, year__lte=current)
        .order_by()
        .values("year")
        .annotate(n=Count("pk", distinct=True))
        .values_list("year", "n")
    )
    return [(year, counts.get(year, 0)) for year in range(first, current + 1)]


def month_starts(months=MONTHS):
    """Premier jour des `months` derniers mois, du plus ancien au mois en cours."""
    day = timezone.localdate().replace(day=1)
    starts = []
    for _month in range(months):
        starts.append(day)
        day = (day - datetime.timedelta(days=1)).replace(day=1)
    return starts[::-1]


def per_month(queryset, field, months=MONTHS):
    """[(premier du mois, nombre)] des `months` derniers mois, selon le champ date `field`."""
    starts = month_starts(months)
    since = timezone.make_aware(datetime.datetime.combine(starts[0], datetime.time()))
    rows = (
        queryset.filter(**{f"{field}__gte": since})
        .order_by()
        .annotate(month=TruncMonth(field))
        .values("month")
        .annotate(n=Count("pk"))
        .values_list("month", "n")
    )
    counts = {
        timezone.localdate(month) if hasattr(month, "hour") else month: n for month, n in rows
    }
    return [(start, counts.get(start, 0)) for start in starts]


def team():
    """Indicateurs de l'équipe : tuiles de chiffres clés et graphiques."""
    published = Production.Status.PUBLISHED
    publications = Publication.objects.filter(status=published)
    years = per_year(publications)
    total = publications.count()
    open_access = publications.filter(open_access=True).count()
    kinds = dict(Publication.Kind.choices)
    by_kind = (
        publications.order_by().values("kind").annotate(n=Count("pk")).values_list("kind", "n")
    )

    active = Member.objects.filter(status=Member.Status.ACTIVE)
    primary = Q(affiliations__is_primary=True, affiliations__member__status=Member.Status.ACTIVE)
    institutions = Institution.objects.annotate(n=Count("affiliations", filter=primary))

    enrollments = per_month(Enrollment.objects.all(), "enrolled_at")
    certificates = per_month(Certificate.objects.all(), "issued_at")
    now, today = timezone.now(), timezone.localdate()
    open_calls = NewsItem.objects.filter(
        status=NewsItem.Status.PUBLISHED, kind__in=NewsItem.CALLS, published_on__lte=today
    ).filter(Q(deadline__isnull=True) | Q(deadline__gte=today))

    return {
        "tiles": {
            "publications": {
                "value": total,
                "this_year": years[-1][1],
                "year": years[-1][0],
                "sparkline": charts.sparkline([n for _y, n in years]),
            },
            "members": {
                "value": active.count(),
                "institutions": institutions.filter(n__gt=0).count(),
            },
            "outputs": {
                "datasets": Dataset.objects.filter(status=published).count(),
                "models": AIModel.objects.filter(status=published).count(),
            },
            "projects": {
                "ongoing": Project.objects.filter(status=Project.Status.ONGOING).count(),
                "completed": Project.objects.filter(status=Project.Status.COMPLETED).count(),
            },
            "training": {
                "courses": Course.objects.filter(status=Course.Status.PUBLISHED).count(),
                "enrollments": Enrollment.objects.count(),
                "certificates": Certificate.objects.count(),
                "sparkline": charts.sparkline([n for _m, n in enrollments]),
            },
            "events": {
                "upcoming": Webinar.objects.filter(
                    status=Webinar.Status.PUBLISHED, starts_at__gte=now
                ).count(),
                "registrations": WebinarRegistration.objects.count(),
                "open_calls": open_calls.count(),
            },
        },
        "publications_per_year": charts.columns(years),
        "publication_kinds": charts.ranked([(kinds.get(k, k), n) for k, n in by_kind]),
        "open_access": {
            "count": open_access,
            "total": total,
            "share": round(100 * open_access / total) if total else 0,
        },
        "institutions": charts.ranked(
            [
                (institution.acronym or institution.name, institution.n)
                for institution in institutions
                if institution.n
            ]
        ),
        "training_activity": charts.lines(
            [date_format(start, "M") for start, _n in enrollments],
            [
                (_("Enrolments"), "chart-1", [n for _m, n in enrollments]),
                (_("Certificates issued"), "chart-2", [n for _m, n in certificates]),
            ],
            long_labels=[date_format(start, "F Y") for start, _n in enrollments],
        ),
    }


def pending_reviews(user):
    """Contenus « à relire » que `user` peut publier : la file de validation."""
    items = []
    for model in REVIEWED:
        pending = model.objects.filter(status="pending").select_related("axis", "created_by")
        items += [obj for obj in pending if may_publish(user, obj)]
    return sorted(items, key=lambda obj: obj.updated_at)


def personal(user):
    """Chiffres de `user` : ses publications, ses soumissions, ses formations."""
    member = getattr(user, "member", None)
    data = {
        "submissions": sum(
            model.objects.filter(status="pending", created_by=user).count() for model in REVIEWED
        ),
        "drafts": sum(
            model.objects.filter(status="draft", created_by=user).count() for model in REVIEWED
        ),
    }
    if member is not None:
        mine = Publication.objects.filter(
            status=Production.Status.PUBLISHED, authorships__member=member
        ).distinct()
        years = per_year(mine)
        data["publications"] = {
            "value": mine.count(),
            "this_year": years[-1][1],
            "year": years[-1][0],
            "sparkline": charts.sparkline([n for _y, n in years]),
        }
    enrollments = list(user.enrollments.select_related("course"))
    data["courses"] = {
        "enrolled": len(enrollments),
        "completed": sum(1 for e in enrollments if e.completed_at),
        "certificates": Certificate.objects.filter(enrollment__user=user).count(),
        "in_progress": [
            {"enrollment": e, "progress": e.progress()} for e in enrollments if not e.completed_at
        ][:3],
    }
    return data


def expiring_roles(days=30):
    """Rôles actifs qui expirent dans les `days` jours : à prolonger ou à laisser finir."""
    today = timezone.localdate()
    return (
        RoleAssignment.objects.active()
        .filter(expires_on__isnull=False, expires_on__lte=today + datetime.timedelta(days=days))
        .select_related("user")
        .order_by("expires_on")
    )
