"""Webinaires (module M7) et actualités et appels (module M8)."""

import datetime

import pytest
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from apps.members.models import Role
from apps.news.models import NewsItem
from apps.training.models import Webinar, WebinarRegistration

pytestmark = pytest.mark.django_db


def make_webinar(slug="nlp", days=7, **fields):
    return Webinar.objects.create(
        title_en=fields.pop("title", "Wolof NLP"),
        slug=slug,
        summary_en="Tools for Wolof.",
        starts_at=timezone.now() + datetime.timedelta(days=days),
        status=fields.pop("status", Webinar.Status.PUBLISHED),
        **fields,
    )


REGISTRATION = {
    "first_name": "Awa",
    "last_name": "Sarr",
    "email": "Awa@Example.org",
    "institution": "UN-CHK",
    "consent": "on",
}


def test_webinars_are_split_between_upcoming_and_past(client):
    make_webinar("next", title="Next one")
    make_webinar("old", days=-30, title="Old one", recording_url="https://youtu.be/x")
    make_webinar("hidden", status=Webinar.Status.DRAFT, title="Hidden one")
    response = client.get("/en/webinars/")
    assert [w.slug for w in response.context["upcoming"]] == ["next"]
    assert [w.slug for w in response.context["past"]] == ["old"]
    assert "Hidden one" not in response.content.decode()
    assert "Watch the replay" in client.get("/en/webinars/old/").content.decode()


def test_registration_reveals_the_link_and_sends_a_confirmation(client):
    webinar = make_webinar(join_url="https://meet.example.org/daara")
    page = client.get(webinar.get_absolute_url()).content.decode()
    assert "meet.example.org" not in page
    response = client.post(webinar.get_absolute_url(), REGISTRATION, follow=True)
    registration = WebinarRegistration.objects.get()
    assert registration.email == "awa@example.org"
    assert "meet.example.org" in response.content.decode()
    assert len(mail.outbox) == 1 and "meet.example.org" in mail.outbox[0].body
    # Une même adresse ne s'inscrit qu'une fois.
    client.cookies.clear()
    response = client.post(webinar.get_absolute_url(), REGISTRATION)
    assert response.status_code == 200 and WebinarRegistration.objects.count() == 1


def test_registration_needs_consent_and_closes_when_full(client):
    webinar = make_webinar(capacity=1)
    response = client.post(webinar.get_absolute_url(), {**REGISTRATION, "consent": ""})
    assert response.status_code == 200 and not WebinarRegistration.objects.exists()
    client.post(webinar.get_absolute_url(), REGISTRATION)
    client.cookies.clear()
    client.post(webinar.get_absolute_url(), {**REGISTRATION, "email": "ali@example.org"})
    assert WebinarRegistration.objects.count() == 1
    assert "Registration is closed" in client.get(webinar.get_absolute_url()).content.decode()


def test_open_webinar_shows_its_link_to_everyone(client):
    webinar = make_webinar(registration_required=False, join_url="https://meet.example.org/x")
    assert "meet.example.org" in client.get(webinar.get_absolute_url()).content.decode()


def test_calendar_file(client):
    webinar = make_webinar()
    response = client.get(reverse("training:webinar_calendar", args=["nlp"]))
    body = response.content.decode()
    assert response["Content-Type"].startswith("text/calendar")
    assert "BEGIN:VEVENT" in body and "SUMMARY:Wolof NLP" in body
    assert f"DTSTART:{webinar.starts_at.astimezone(datetime.UTC):%Y%m%dT%H%M%S}Z" in body
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))


def make_news(slug, kind=NewsItem.Kind.NEWS, **fields):
    return NewsItem.objects.create(
        kind=kind,
        title_en=fields.pop("title", slug.title()),
        slug=slug,
        summary_en="Summary.",
        status=fields.pop("status", NewsItem.Status.PUBLISHED),
        **fields,
    )


def test_news_shows_published_items_from_their_date(client):
    today = timezone.localdate()
    make_news("visible")
    make_news("draft", status=NewsItem.Status.DRAFT)
    make_news("scheduled", published_on=today + datetime.timedelta(days=3))
    response = client.get("/en/news/")
    assert [item.slug for item in response.context["items"]] == ["visible"]
    assert client.get("/en/news/draft/").status_code == 404
    assert client.get("/en/news/visible/").status_code == 200


def test_open_calls_are_highlighted_and_filterable(client):
    today = timezone.localdate()
    make_news("hello")
    make_news("phd", NewsItem.Kind.CALL_FOR_APPLICATIONS, deadline=today)
    make_news("closed", NewsItem.Kind.CALL_FOR_PAPERS, deadline=today - datetime.timedelta(1))
    response = client.get("/en/news/")
    assert [item.slug for item in response.context["open_calls"]] == ["phd"]
    calls = client.get("/en/news/?kind=calls").context["items"]
    assert {item.slug for item in calls} == {"phd", "closed"}
    assert "This call is closed" in client.get("/en/news/closed/").content.decode()


def test_editor_publishes_news_from_the_dashboard(client, make_user):
    client.force_login(make_user("editeur", Role.EDITOR))
    response = client.post(
        reverse("dashboard:manage_add", args=["news"]),
        {
            "kind": "news",
            "title_en": "DAARA joins a new partner",
            "summary_en": "A new university.",
            "status": "published",
            "published_on": timezone.localdate().isoformat(),
        },
    )
    assert response.status_code == 302
    assert client.get("/en/news/daara-joins-a-new-partner/").status_code == 200


def test_editor_schedules_a_webinar(client, make_user):
    client.force_login(make_user("editeur", Role.EDITOR))
    client.post(
        reverse("dashboard:manage_add", args=["webinars"]),
        {
            "title_en": "Speech for all",
            "summary_en": "Talk.",
            "status": "published",
            "starts_at": "2030-03-05T15:00",
            "duration_minutes": 90,
            "registration_required": "on",
        },
    )
    webinar = Webinar.objects.get(slug="speech-for-all")
    assert webinar.starts_at == datetime.datetime(2030, 3, 5, 15, 0, tzinfo=datetime.UTC)
