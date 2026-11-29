import pytest

from apps.members.models import Member, Role

pytestmark = pytest.mark.django_db


def sidebar_labels(response):
    return {
        str(link["label"]) for section in response.context["sidebar"] for link in section["links"]
    }


def test_dashboard_requires_login(client):
    response = client.get("/en/dashboard/")
    assert response.status_code == 302
    assert response["Location"] == "/en/account/login/?next=/en/dashboard/"


def test_login_leads_to_the_dashboard(client, make_user):
    make_user("awa", Role.PHD_STUDENT)
    response = client.post("/en/account/login/", {"username": "awa", "password": "motdepasse-test"})
    assert response.status_code == 302
    assert response["Location"] == "/en/dashboard/"


def test_failed_login_does_not_echo_the_password(client, make_user):
    make_user("awa")
    response = client.post("/en/account/login/", {"username": "awa", "password": "mauvais-mdp"})
    assert response.status_code == 200
    assert "mauvais-mdp" not in response.content.decode()


def test_sidebar_merges_every_role(client, make_user, axis):
    user = make_user(
        "moussa", Role.RESEARCHER, Role.AXIS_LEAD, Role.PHD_STUDENT, axis=axis, member=True
    )
    client.force_login(user)
    labels = sidebar_labels(client.get("/en/dashboard/"))
    assert labels == {
        "Overview",
        "My profile",
        "My courses",
        "Password",
        "Validation queue",
        "Indicators",
        # Contenus de l'équipe, en lecture pour tous ses membres.
        "Training courses",
        "Webinars",
        "News and calls",
        "Publications",
        "Datasets",
        "Models and code",
        "Projects",
        "Members",
    }


def test_editor_sidebar_adds_the_public_site(client, make_user):
    client.force_login(make_user("editeur", Role.EDITOR))
    labels = sidebar_labels(client.get("/en/dashboard/"))
    assert {"Translations", "Home page and footer", "Pages", "Members", "Datasets"} <= labels
    # Structure du site et comptes : réservés à l'administrateur ; modèles : lecture seule.
    assert not {"Institutions", "Accounts", "Roles", "Models and code"} & labels


def test_phd_student_cannot_open_the_validation_queue(client, make_user):
    client.force_login(make_user("awa", Role.PHD_STUDENT, member=True))
    labels = sidebar_labels(client.get("/en/dashboard/"))
    assert "Validation queue" not in labels
    assert client.get("/en/dashboard/validation/").status_code == 403


def test_observer_sees_indicators_only(client, make_user):
    client.force_login(make_user("fatou", Role.OBSERVER))
    labels = sidebar_labels(client.get("/en/dashboard/"))
    assert labels == {"Overview", "My courses", "Password", "Indicators"}
    assert client.get("/en/dashboard/indicators/").status_code == 200


def test_administrator_reaches_accounts_roles_and_log(client, make_user):
    client.force_login(make_user("admin", Role.ADMIN))
    labels = sidebar_labels(client.get("/en/dashboard/"))
    assert {"Accounts", "Roles", "Grades", "Action log", "Institutions"} <= labels


def test_member_edits_their_own_profile(client, make_user):
    user = make_user("awa", Role.PHD_STUDENT, member=True)
    client.force_login(user)
    response = client.post(
        "/en/dashboard/profile/",
        {
            "bio_fr": "Doctorante en TAL.",
            "bio_en": "PhD student in NLP.",
            "orcid": "0000-0002-1825-0097",
        },
    )
    assert response.status_code == 302
    member = Member.objects.get(user=user)
    assert member.bio_en == "PhD student in NLP."
    assert member.orcid == "0000-0002-1825-0097"


def test_translations_list_contents_written_in_one_language(client, make_user):
    make_user("auteur", Role.RESEARCHER, member=True)
    Member.objects.filter(user__username="auteur").update(bio_fr="Biographie en français.")
    client.force_login(make_user("editeur", Role.EDITOR))
    response = client.get("/en/dashboard/translations/")
    assert response.status_code == 200
    assert [item["missing"] for item in response.context["items"]] == [["en"]]


def sidebar_sections(response):
    return {str(section["title"]): section for section in response.context["sidebar"]}


def test_management_sections_fold_until_one_of_their_pages_is_open(client, make_user):
    client.force_login(make_user("admin", Role.ADMIN))
    sections = sidebar_sections(client.get("/en/dashboard/"))
    assert sections["My space"]["open"] and not sections["My space"]["collapsible"]
    assert not sections["Training and news"]["open"] and not sections["Research"]["open"]
    sections = sidebar_sections(client.get("/en/dashboard/manage/webinars/"))
    assert sections["Training and news"]["open"] and not sections["Research"]["open"]
    current = [link["label"] for link in sections["Training and news"]["links"] if link["current"]]
    assert current == ["Webinars"]
