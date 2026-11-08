"""L'équipe dans son espace : doctorants, chercheurs et responsables d'axe voient les contenus
de l'équipe, ajoutent selon la matrice, modifient les leurs ; le responsable d'axe valide dans
son axe seulement."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.members.models import Axis, Member, Role
from apps.news.models import NewsItem
from apps.research.models import Authorship, Publication
from apps.training.models import Course

pytestmark = pytest.mark.django_db


def sidebar_labels(response):
    return {
        str(link["label"]) for section in response.context["sidebar"] for link in section["links"]
    }


def list_url(key):
    return reverse("dashboard:manage_list", args=[key])


def edit_url(key, obj):
    return reverse("dashboard:manage_edit", args=[key, obj.pk])


@pytest.fixture
def health(db):
    return Axis.objects.create(name_fr="Santé", name_en="Health", slug="sante")


def publication(title, axis=None, status=Publication.Status.PUBLISHED, **fields):
    return Publication.objects.create(title=title, axis=axis, status=status, **fields)


NEW_PUBLICATION = {
    "title": "Wolof ASR",
    "kind": "journal_article",
    "status": "draft",
    "authors-TOTAL_FORMS": 0,
    "authors-INITIAL_FORMS": 0,
}


def test_phd_student_sees_the_team_contents_but_not_the_indicators(client, make_user):
    client.force_login(make_user("awa", Role.PHD_STUDENT, member=True))
    labels = sidebar_labels(client.get("/en/dashboard/"))
    assert {"Publications", "Datasets", "Models and code", "Projects", "Members"} <= labels
    assert {"Training courses", "Webinars", "News and calls"} <= labels
    assert not {"Indicators", "Validation queue", "Translations"} & labels
    # Données personnelles et structure du site : éditeur et administrateur seulement.
    assert not {"Enrolments", "Certificates", "Webinar registrations", "Institutions"} & labels
    assert not {"Pages", "Accounts", "Roles"} & labels
    assert client.get("/en/dashboard/indicators/").status_code == 403


def test_phd_student_adds_and_edits_their_own_contents_only(client, make_user):
    user = make_user("awa", Role.PHD_STUDENT, member=True)
    other = publication("Someone else's paper")
    client.force_login(user)

    response = client.get(list_url("publications"))
    rows = {row["object"].title: row["url"] for row in response.context["rows"]}
    assert rows["Someone else's paper"] is None  # lecture seule
    assert client.get(edit_url("publications", other)).status_code == 403

    # Pas de droit de publier : seuls « brouillon » et « à relire » sont proposés.
    form = client.get(reverse("dashboard:manage_add", args=["publications"])).context["form"]
    assert [value for value, _label in form.fields["status"].choices] == ["draft", "pending"]
    response = client.post(
        reverse("dashboard:manage_add", args=["publications"]),
        {**NEW_PUBLICATION, "status": "published"},
    )
    assert response.status_code == 200 and not Publication.objects.filter(title="Wolof ASR")
    client.post(
        reverse("dashboard:manage_add", args=["publications"]),
        {**NEW_PUBLICATION, "status": "pending"},
    )
    mine = Publication.objects.get(title="Wolof ASR")
    assert mine.created_by == user and mine.status == "pending"
    assert client.get(edit_url("publications", mine)).status_code == 200

    # Une publication importée dont elle est l'autrice est aussi la sienne.
    authored = publication("Imported paper")
    Authorship.objects.create(production=authored, position=1, name="Awa", member=user.member)
    assert client.get(edit_url("publications", authored)).status_code == 200
    # Supprimer reste réservé à l'administrateur.
    delete = reverse("dashboard:manage_delete", args=["publications", mine.pk])
    assert client.get(delete).status_code == 403


def test_phd_student_reads_courses_but_does_not_create_them(client, make_user):
    client.force_login(make_user("awa", Role.PHD_STUDENT, member=True))
    assert client.get(list_url("courses")).status_code == 200
    assert client.get(reverse("dashboard:manage_add", args=["courses"])).status_code == 403
    # Une actualité, oui (C M) : elle part en relecture.
    response = client.post(
        reverse("dashboard:manage_add", args=["news"]),
        {
            "kind": "news",
            "title_en": "Defence of my thesis",
            "summary_en": "On 12 May.",
            "status": "pending",
            "published_on": timezone.localdate().isoformat(),
        },
    )
    assert response.status_code == 302
    assert NewsItem.objects.get().status == "pending"


def test_researcher_builds_their_own_course_but_cannot_publish_it(client, make_user):
    user = make_user("moussa", Role.RESEARCHER, member=True)
    client.force_login(user)
    response = client.post(
        reverse("dashboard:manage_add", args=["courses"]),
        {"title_en": "Data science", "summary_en": "Basics.", "level": "beginner",
         "status": "published", "is_open": "on"},
    )  # fmt: skip
    assert response.status_code == 200 and not Course.objects.exists()
    client.post(
        reverse("dashboard:manage_add", args=["courses"]),
        {"title_en": "Data science", "summary_en": "Basics.", "level": "beginner",
         "status": "pending", "is_open": "on"},
    )  # fmt: skip
    course = Course.objects.get()
    add_module = reverse("dashboard:manage_add", args=["course-modules"])
    assert client.get(f"{add_module}?course={course.pk}").status_code == 200
    # Son aperçu public lui est ouvert, pas à un autre chercheur.
    assert client.get(course.get_absolute_url()).status_code == 200
    client.force_login(make_user("ali", Role.RESEARCHER, member=True))
    assert client.get(course.get_absolute_url()).status_code == 404
    assert client.get(edit_url("courses", course)).status_code == 403
    assert client.get(f"{add_module}?course={course.pk}").status_code == 403


def test_researcher_publishes_their_own_publications(client, make_user):
    client.force_login(make_user("moussa", Role.RESEARCHER, member=True))
    response = client.post(
        reverse("dashboard:manage_add", args=["publications"]),
        {**NEW_PUBLICATION, "status": "published"},
    )
    assert response.status_code == 302
    assert Publication.objects.get().status == "published"


def test_axis_lead_acts_on_their_axis_only(client, make_user, axis, health):
    lead = make_user("lead", Role.AXIS_LEAD, axis=axis)
    in_axis = publication("Wolof corpus", axis=axis, status=Publication.Status.PENDING)
    elsewhere = publication("Malaria detection", axis=health, status=Publication.Status.PENDING)
    client.force_login(lead)

    queue = client.get(reverse("dashboard:validation")).context["items"]
    assert [item["object"].title for item in queue] == ["Wolof corpus"]
    assert client.get(edit_url("publications", elsewhere)).status_code == 403

    data = {**NEW_PUBLICATION, "title": "Wolof corpus", "axis": axis.pk, "status": "published"}
    # Il ne publie pas un contenu en le déplaçant vers un autre axe…
    response = client.post(edit_url("publications", in_axis), {**data, "axis": health.pk})
    assert response.status_code == 200
    response = client.post(edit_url("publications", in_axis), data)
    assert response.status_code == 302
    in_axis.refresh_from_db()
    assert in_axis.status == "published"
    # … et ne fait pas sortir de son axe un contenu déjà publié.
    response = client.post(edit_url("publications", in_axis), {**data, "axis": health.pk})
    assert response.status_code == 200
    in_axis.refresh_from_db()
    assert in_axis.axis == axis

    # Profils : ceux des membres de son axe seulement ; il n'en crée pas.
    colleague = make_user("awa", Role.PHD_STUDENT, member=True).member
    colleague.axes.add(axis)
    stranger = make_user("ali", Role.PHD_STUDENT, member=True).member
    stranger.axes.add(health)
    assert client.get(edit_url("members", colleague)).status_code == 200
    assert client.get(edit_url("members", stranger)).status_code == 403
    assert client.get(reverse("dashboard:manage_add", args=["members"])).status_code == 403


def test_editor_reviews_pending_news(client, make_user):
    NewsItem.objects.create(
        kind="news", title_en="Pending", slug="pending", summary_en="…", status="pending"
    )
    client.force_login(make_user("editeur", Role.EDITOR))
    assert "Validation queue" in sidebar_labels(client.get("/en/dashboard/"))
    queue = client.get(reverse("dashboard:validation")).context["items"]
    assert [item["object"].slug for item in queue] == ["pending"]


def test_observers_and_learners_have_no_management_page(client, make_user):
    for user in (make_user("fatou", Role.OBSERVER), make_user("eleve", Role.LEARNER)):
        client.force_login(user)
        assert client.get(list_url("publications")).status_code == 403


def test_alumni_lose_their_write_rights(client, make_user):
    user = make_user("ancien", Role.PHD_STUDENT, member=True)
    Member.objects.filter(user=user).update(status=Member.Status.ALUMNI)
    client.force_login(user)
    assert client.get(list_url("publications")).status_code == 200
    assert client.get(reverse("dashboard:manage_add", args=["publications"])).status_code == 403
