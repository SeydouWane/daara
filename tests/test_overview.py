"""Vue d'ensemble et indicateurs : chiffres clés, courbes et graphiques de l'espace."""

import pytest
from django.utils import timezone
from django.utils.translation import override

from apps.dashboard import charts, indicators
from apps.members.models import Role
from apps.research.models import Authorship, Publication
from apps.training.models import Certificate, Course, Enrollment

pytestmark = pytest.mark.django_db


def test_axis_ticks_are_round_numbers():
    assert charts.axis(0) == (1, [0, 1])
    assert charts.axis(7) == (8, [0, 2, 4, 6, 8])
    assert charts.axis(74) == (80, [0, 20, 40, 60, 80])
    assert charts.axis(30) == (30, [0, 10, 20, 30])


def test_chart_geometry_never_uses_a_decimal_comma():
    with override("fr"):
        chart = charts.columns([(2024, 1), (2025, 3)])
    assert chart["columns"][0]["height"] == "33.33"
    assert chart["ticks"][1]["bottom"] == "33.33"
    # Seules la dernière et la plus haute colonne portent leur valeur.
    assert [column["labelled"] for column in chart["columns"]] == [False, True]


def test_line_end_labels_give_way_when_they_collide():
    close = charts.lines(["a", "b"], [("x", "chart-1", [0, 10]), ("y", "chart-2", [0, 9])])
    apart = charts.lines(["a", "b"], [("x", "chart-1", [0, 10]), ("y", "chart-2", [0, 1])])
    assert close["end_labels"] is False and apart["end_labels"] is True
    assert close["rows"] == [("a", [0, 0]), ("b", [10, 9])]


def test_team_indicators_count_published_outputs(make_user):
    year = timezone.localdate().year
    Publication.objects.create(title="A", year=year, status="published", open_access=True)
    Publication.objects.create(title="A bis", year=year, status="published")
    Publication.objects.create(title="B", year=year - 1, status="published")
    Publication.objects.create(title="Draft", year=year, status="draft")
    course = Course.objects.create(title_en="C", slug="c", summary_en="…", status="published")
    enrollment = Enrollment.objects.create(user=make_user("awa"), course=course)
    Certificate.objects.create(enrollment=enrollment, holder_name="Awa")

    team = indicators.team()
    assert team["tiles"]["publications"]["value"] == 3
    # Deux publications la même année font une colonne de 2 (le tri du modèle ne s'en mêle pas).
    assert [c["value"] for c in team["publications_per_year"]["columns"][-2:]] == [1, 2]
    assert team["open_access"]["share"] == 33
    assert team["tiles"]["training"] == {
        "courses": 1,
        "enrollments": 1,
        "certificates": 1,
        "sparkline": team["tiles"]["training"]["sparkline"],
    }
    series = team["training_activity"]["series"]
    assert [serie["values"][-1] for serie in series] == [1, 1]


def test_researchers_see_the_team_figures_on_their_overview(client, make_user):
    client.force_login(make_user("moussa", Role.RESEARCHER, member=True))
    response = client.get("/en/dashboard/")
    assert response.context["team"]["tiles"]["publications"]["value"] == 0
    html = response.content.decode()
    assert "Publications per year" in html and "Training activity" in html
    assert 'src="/static/js/charts.js"' in html


def test_phd_students_see_their_own_activity_but_not_the_indicators(client, make_user):
    user = make_user("awa", Role.PHD_STUDENT, member=True)
    paper = Publication.objects.create(
        title="Mine", year=timezone.localdate().year, status="published"
    )
    Authorship.objects.create(production=paper, position=1, name="Awa", member=user.member)
    Publication.objects.create(title="Mine too", status="pending", created_by=user)
    client.force_login(user)
    response = client.get("/en/dashboard/")
    assert "team" not in response.context
    mine = response.context["mine"]
    assert mine["publications"]["value"] == 1 and mine["submissions"] == 1


def test_reviewers_and_editors_get_their_tasks(client, make_user, axis):
    Publication.objects.create(title="To check", axis=axis, status="pending")
    client.force_login(make_user("lead", Role.AXIS_LEAD, axis=axis))
    todo = client.get("/en/dashboard/").context["todo"]
    assert [(str(item["label"]), item["count"]) for item in todo] == [("Contents to review", 1)]
    client.force_login(make_user("admin", Role.ADMIN))
    labels = [str(item["label"]) for item in client.get("/en/dashboard/").context["todo"]]
    assert labels == [
        "Contents to review",
        "Contents to translate",
        "Roles expiring within 30 days",
    ]


def test_indicators_page_draws_every_chart(client, make_user):
    client.force_login(make_user("fatou", Role.OBSERVER))
    html = client.get("/en/dashboard/indicators/").content.decode()
    for title in (
        "Publications per year",
        "Publications by type",
        "Open science",
        "Training activity",
        "Active members by institution",
    ):
        assert title in html
