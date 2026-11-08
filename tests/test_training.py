"""Formations (module M7) : construction dans l'espace, parcours de l'apprenant, certificat."""

import pytest
from django.urls import reverse

from apps.members.models import Role
from apps.training.models import (
    Attempt,
    Certificate,
    Choice,
    Course,
    CourseModule,
    Enrollment,
    Question,
    Quiz,
    Sequence,
)

pytestmark = pytest.mark.django_db


def add_question(quiz, text, answers, kind=Question.Kind.SINGLE):
    """`answers` : [(texte, juste ?)]."""
    question = Question.objects.create(quiz=quiz, text_en=text, kind=kind)
    for answer, correct in answers:
        Choice.objects.create(question=question, text_en=answer, is_correct=correct)
    return question


@pytest.fixture
def course(db):
    """Formation publiée : un module de deux séquences, un test de module et un test final."""
    course = Course.objects.create(
        title_en="Speech recognition",
        slug="asr",
        summary_en="Build a speech recognizer for Wolof.",
        status=Course.Status.PUBLISHED,
    )
    module = CourseModule.objects.create(course=course, title_en="Foundations", order=1)
    Sequence.objects.create(module=module, title_en="Sound", body_en="Waves.", order=1)
    Sequence.objects.create(module=module, title_en="Features", body_en="MFCC.", order=2)
    module_quiz = Quiz.objects.create(course=course, module=module, title_en="Foundations test")
    add_question(module_quiz, "Unit of frequency?", [("Hertz", True), ("Volt", False)])
    final = Quiz.objects.create(course=course, title_en="Final test", pass_mark=50)
    add_question(final, "MFCC are…", [("Features", True), ("Models", False)])
    add_question(
        final,
        "Pick the audio formats",
        [("WAV", True), ("FLAC", True), ("CSV", False)],
        kind=Question.Kind.MULTIPLE,
    )
    return course


def answer(quiz, right=True):
    """Données du formulaire d'un test : toutes les réponses justes, ou toutes fausses."""
    data = {}
    for question in quiz.questions.all():
        choices = question.choices.filter(is_correct=right) or question.choices.all()[:1]
        values = [choice.pk for choice in choices]
        data[f"question_{question.pk}"] = values if question.kind == "multiple" else values[0]
    return data


def test_catalogue_lists_published_courses_only(client, course):
    Course.objects.create(title_en="Draft", slug="draft", summary_en="…")
    html = client.get("/en/training/").content.decode()
    assert "Speech recognition" in html and "Draft" not in html
    assert client.get("/en/training/draft/").status_code == 404
    assert client.get("/en/training/asr/").status_code == 200


def test_sequences_require_an_enrolment(client, make_user, course):
    sequence = course.sequences().first()
    url = sequence.get_absolute_url()
    response = client.get(url)
    assert response.status_code == 302 and "/account/login/" in response["Location"]
    client.force_login(make_user("awa"))
    assert client.get(url)["Location"] == course.get_absolute_url()


def test_learner_follows_the_course_up_to_the_certificate(client, make_user, course):
    user = make_user("awa", first_name="Awa", last_name="Sarr")
    client.force_login(user)
    response = client.post(reverse("training:enroll", args=["asr"]))
    first, second = course.sequences()
    assert response["Location"] == first.get_absolute_url()
    enrollment = Enrollment.objects.get(user=user, course=course)

    module_quiz, final = course.quizzes.get(module__isnull=False), course.final_quiz
    # Le test final reste fermé tant que le test du module n'est pas réussi.
    assert "opens once you have passed" in client.get(final.get_absolute_url()).content.decode()
    client.post(final.get_absolute_url(), answer(final))
    assert not Attempt.objects.filter(quiz=final).exists()

    client.get(first.get_absolute_url())
    client.get(second.get_absolute_url())
    client.post(module_quiz.get_absolute_url(), answer(module_quiz, right=False))
    assert enrollment.attempts.get().passed is False
    response = client.post(module_quiz.get_absolute_url(), answer(module_quiz))
    attempt = enrollment.attempts.filter(passed=True).get()
    assert response["Location"] == attempt.get_absolute_url()
    assert not Certificate.objects.exists()

    client.post(final.get_absolute_url(), answer(final))
    enrollment.refresh_from_db()
    assert enrollment.progress() == 100 and enrollment.completed_at is not None
    certificate = Certificate.objects.get(enrollment=enrollment)
    assert certificate.holder_name == "Awa Sarr" and certificate.score == 100
    assert certificate.code.startswith("DAARA-")

    # Le certificat se vérifie publiquement, sans compte.
    client.logout()
    html = client.get(certificate.get_absolute_url()).content.decode()
    assert "Awa Sarr" in html and "Speech recognition" in html and certificate.code in html


def test_failed_answers_are_not_revealed_while_attempts_remain(client, make_user, course):
    client.force_login(make_user("awa"))
    client.post(reverse("training:enroll", args=["asr"]))
    quiz = course.quizzes.get(module__isnull=False)
    quiz.max_attempts = 2
    quiz.save()
    response = client.post(quiz.get_absolute_url(), answer(quiz, right=False), follow=True)
    assert response.context["reveal"] is False and response.context["can_retry"] is True
    response = client.post(quiz.get_absolute_url(), answer(quiz, right=False), follow=True)
    assert response.context["reveal"] is True and response.context["can_retry"] is False
    # Plus d'essai : une nouvelle soumission est refusée.
    client.post(quiz.get_absolute_url(), answer(quiz))
    assert Attempt.objects.count() == 2


def test_a_test_without_questions_does_not_block_the_certificate(make_user, course):
    enrollment = Enrollment.objects.create(user=make_user("awa"), course=course)
    Quiz.objects.create(course=course, sequence=course.sequences().first(), title_en="Empty")
    enrollment.seen.set(course.sequences())
    for quiz in course.active_quizzes():
        Attempt.objects.create(enrollment=enrollment, quiz=quiz, score=100, passed=True)
    assert enrollment.update_completion() is not None


def test_no_certificate_when_the_course_does_not_offer_one(make_user, course):
    Course.objects.filter(pk=course.pk).update(certificate_enabled=False)
    course.refresh_from_db()
    enrollment = Enrollment.objects.create(user=make_user("awa"), course=course)
    enrollment.seen.set(course.sequences())
    for quiz in course.active_quizzes():
        Attempt.objects.create(enrollment=enrollment, quiz=quiz, score=100, passed=True)
    assert enrollment.update_completion() is None
    enrollment.refresh_from_db()
    assert enrollment.completed_at is not None


def test_editors_preview_draft_courses_without_being_tracked(client, make_user, course):
    Course.objects.filter(pk=course.pk).update(status=Course.Status.DRAFT)
    client.force_login(make_user("editeur", Role.EDITOR))
    sequence = course.sequences().first()
    response = client.get(sequence.get_absolute_url())
    assert response.status_code == 200 and response.context["preview"] is True
    assert not Enrollment.objects.exists()
    html = client.get(course.final_quiz.get_absolute_url()).content.decode()
    assert "the correct answers are marked" in html


def test_closed_courses_refuse_new_learners(client, make_user, course):
    Course.objects.filter(pk=course.pk).update(is_open=False)
    client.force_login(make_user("awa"))
    client.post(reverse("training:enroll", args=["asr"]))
    assert not Enrollment.objects.exists()


# Construction d'une formation dans l'espace -------------------------------------------------


def add_url(key, **parent):
    query = "&".join(f"{name}={pk}" for name, pk in parent.items())
    return f"{reverse('dashboard:manage_add', args=[key])}?{query}"


def test_editor_builds_a_course_from_its_page(client, make_user):
    client.force_login(make_user("editeur", Role.EDITOR))
    response = client.post(
        reverse("dashboard:manage_add", args=["courses"]),
        {"title_en": "Data science", "summary_en": "Basics.", "level": "beginner",
         "status": "draft", "is_open": "on", "certificate_enabled": "on"},
    )  # fmt: skip
    course = Course.objects.get(slug="data-science")
    course_page = reverse("dashboard:manage_edit", args=["courses", course.pk])
    assert response["Location"] == reverse("dashboard:manage_list", args=["courses"])
    assert "Add a module" in client.get(course_page).content.decode()

    # Le module est rattaché par l'adresse, numéroté à la suite, et l'on revient à la formation.
    page = client.get(add_url("course-modules", course=course.pk))
    assert page.context["form"].initial["order"] == 1
    response = client.post(
        add_url("course-modules", course=course.pk), {"title_en": "Python", "order": 1}
    )
    module = CourseModule.objects.get(course=course)
    assert response["Location"] == course_page

    client.post(add_url("sequences", module=module.pk), {"title_en": "Variables", "order": 1})
    sequence = Sequence.objects.get(module=module)
    client.post(
        add_url("quizzes", course=course.pk, module=module.pk),
        {"title_en": "Python test", "module": module.pk, "pass_mark": 70},
    )
    quiz = Quiz.objects.get(module=module)
    assert quiz.course == course and not quiz.is_final

    def question(kind, correct):
        data = {
            "text_en": "Which are numbers?",
            "kind": kind,
            "order": 1,
            "choices-TOTAL_FORMS": 3,
            "choices-INITIAL_FORMS": 0,
        }
        for index, text in enumerate(("1", "2.5", "abc")):
            data[f"choices-{index}-text_en"] = text
            if index in correct:
                data[f"choices-{index}-is_correct"] = "on"
        return data

    # Deux bonnes réponses pour une question à réponse unique : refusé.
    response = client.post(add_url("questions", quiz=quiz.pk), question("single", {0, 1}))
    assert response.status_code == 200 and not Question.objects.exists()
    response = client.post(add_url("questions", quiz=quiz.pk), question("multiple", {0, 1}))
    assert response["Location"] == reverse("dashboard:manage_edit", args=["quizzes", quiz.pk])
    assert Question.objects.get().correct_ids() == set(
        Choice.objects.filter(text_en__in=["1", "2.5"]).values_list("pk", flat=True)
    )

    # Un second test au même endroit est refusé ; la séquence a le sien.
    response = client.post(
        add_url("quizzes", course=course.pk), {"title_en": "Final", "pass_mark": 70}
    )
    assert Quiz.objects.filter(module=None, sequence=None).count() == 1
    response = client.post(
        add_url("quizzes", course=course.pk), {"title_en": "Again", "pass_mark": 70}
    )
    assert response.status_code == 200
    assert "already has a test" in response.content.decode()
    client.post(
        add_url("quizzes", course=course.pk),
        {"title_en": "Sequence test", "sequence": sequence.pk, "pass_mark": 70},
    )
    assert Quiz.objects.filter(sequence=sequence).exists()


def test_course_parts_need_their_parent(client, make_user):
    client.force_login(make_user("editeur", Role.EDITOR))
    assert client.get(reverse("dashboard:manage_add", args=["sequences"])).status_code == 404
    # Leur liste renvoie à celle des formations.
    response = client.get(reverse("dashboard:manage_list", args=["sequences"]))
    assert response["Location"] == reverse("dashboard:manage_list", args=["courses"])


def test_deleting_a_module_returns_to_its_course(client, make_user, course):
    client.force_login(make_user("editeur", Role.EDITOR))
    module = course.modules.get()
    response = client.post(reverse("dashboard:manage_delete", args=["course-modules", module.pk]))
    assert response["Location"] == reverse("dashboard:manage_edit", args=["courses", course.pk])
    assert not CourseModule.objects.exists()


def test_editors_read_enrolments_and_administrators_correct_them(client, make_user, course):
    enrollment = Enrollment.objects.create(user=make_user("awa"), course=course)
    certificate = Certificate.objects.create(enrollment=enrollment, holder_name="Awa")
    client.force_login(make_user("editeur", Role.EDITOR))
    response = client.get(reverse("dashboard:manage_list", args=["enrolments"]))
    assert response.status_code == 200 and response.context["rows"][0]["url"] is None
    assert (
        client.get(reverse("dashboard:manage_edit", args=["certificates", certificate.pk]))
    ).status_code == 403
    client.force_login(make_user("admin", Role.ADMIN))
    assert client.get(reverse("dashboard:manage_add", args=["certificates"])).status_code == 403
    client.post(
        reverse("dashboard:manage_edit", args=["certificates", certificate.pk]),
        {"holder_name": "Awa Sarr"},
    )
    certificate.refresh_from_db()
    assert certificate.holder_name == "Awa Sarr"


def test_my_courses_shows_progress(client, make_user, course):
    user = make_user("awa")
    enrollment = Enrollment.objects.create(user=user, course=course)
    enrollment.seen.add(course.sequences().first())
    client.force_login(user)
    response = client.get(reverse("dashboard:my_courses"))
    assert response.context["enrollments"][0]["progress"] == 25


def test_course_parts_light_up_their_course_in_the_sidebar(client, make_user, course):
    client.force_login(make_user("editeur", Role.EDITOR))
    module = course.modules.get()
    response = client.get(reverse("dashboard:manage_edit", args=["course-modules", module.pk]))
    current = [
        str(link["label"])
        for section in response.context["sidebar"]
        for link in section["links"]
        if link["current"]
    ]
    assert current == ["Training courses"]
    assert [label for label, _url in response.context["trail"]] == [
        "Training courses",
        "Speech recognition",
    ]
