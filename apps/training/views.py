"""Pages publiques des formations et des webinaires (module M7).

Le catalogue et la présentation d'une formation sont publics. Les séquences et les tests
demandent un compte inscrit à la formation ; qui peut modifier la formation (éditeur,
administrateur, formateur, responsable de son axe) y entre en aperçu, sans inscription, pour
la relire avant de la publier.
"""

import datetime
import logging

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.mail import send_mail
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, FormView, ListView

from apps.core.i18n import fallback_notice
from apps.members.models import Axis
from apps.members.permissions import may

from .forms import QuizForm, WebinarRegistrationForm
from .models import Attempt, Certificate, Course, Enrollment, Quiz, Sequence, Webinar

logger = logging.getLogger(__name__)


def visible_courses():
    return Course.objects.filter(status=Course.Status.PUBLISHED).select_related("axis")


def previews(user, course):
    """Qui peut modifier la formation la voit avant publication, séquences comprises."""
    return may(user, "change", Course, course)


def course_for(user, slug):
    """Formation publiée, ou non publiée pour qui peut la modifier ; sinon 404."""
    course = get_object_or_404(Course.objects.select_related("axis"), slug=slug)
    if course.status != Course.Status.PUBLISHED and not previews(user, course):
        raise Http404
    return course


def enrollment_for(user, course):
    if not user.is_authenticated:
        return None
    return Enrollment.objects.filter(user=user, course=course).first()


def complete(request, enrollment):
    """Met à jour l'achèvement et annonce le certificat la première fois qu'il est délivré."""
    had_certificate = Certificate.objects.filter(enrollment=enrollment).exists()
    certificate = enrollment.update_completion()
    if certificate and not had_certificate:
        messages.success(request, _("Congratulations! Your certificate has been issued."))
    return certificate


class CourseListView(ListView):
    """Catalogue des formations : recherche, niveau et axe ; avec HTMX, seule la liste."""

    template_name = "training/course_list.html"
    context_object_name = "courses"
    paginate_by = 12

    def get_queryset(self):
        params = self.request.GET
        courses = visible_courses().annotate(module_count=Count("modules"))
        if query := params.get("q", "").strip():
            courses = courses.filter(Q(title__icontains=query) | Q(summary__icontains=query))
        if params.get("level") in Course.Level.values:
            courses = courses.filter(level=params["level"])
        if params.get("axis"):
            courses = courses.filter(axis__slug=params["axis"])
        return courses

    def get_template_names(self):
        if self.request.headers.get("HX-Request"):
            return ["training/_course_results.html"]
        return [self.template_name]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["levels"] = Course.Level.choices
        context["axes"] = Axis.objects.filter(courses__in=visible_courses()).distinct()
        context["filters"] = self.request.GET
        query = self.request.GET.copy()
        query.pop("page", None)
        context["query_string"] = query.urlencode()
        context["edit_targets"] = [Course]
        return context


def _learning_state(enrollment):
    """Séquences vues et tests réussis, pour cocher le programme."""
    if enrollment is None:
        return {"seen": set(), "passed": set()}
    return {
        "seen": set(enrollment.seen.values_list("pk", flat=True)),
        "passed": enrollment.passed_quiz_ids(),
    }


class CourseDetailView(DetailView):
    template_name = "training/course_detail.html"
    context_object_name = "course"

    def get_object(self, queryset=None):
        return course_for(self.request.user, self.kwargs["slug"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        course = self.object
        enrollment = enrollment_for(self.request.user, course)
        context.update(_learning_state(enrollment))
        sequences = list(course.sequences())
        context.update(
            enrollment=enrollment,
            linkable=enrollment is not None or previews(self.request.user, course),
            modules=course.outline(),
            active_quizzes=set(course.active_quizzes().values_list("pk", flat=True)),
            final_quiz=course.active_quizzes().filter(module=None, sequence=None).first(),
            instructors=course.instructors.select_related("user"),
            sequence_count=len(sequences),
            first_sequence=sequences[0] if sequences else None,
            fallback=fallback_notice(course, "description") if course.description else None,
            edit_targets=[course],
        )
        if enrollment is not None:
            context["progress"] = enrollment.progress()
            context["next_sequence"] = next(
                (s for s in sequences if s.pk not in context["seen"]), None
            )
            context["certificate"] = Certificate.objects.filter(enrollment=enrollment).first()
        return context


@require_POST
def enroll(request, slug):
    course = get_object_or_404(visible_courses(), slug=slug)
    if not request.user.is_authenticated:
        return redirect_to_login(course.get_absolute_url())
    enrollment = enrollment_for(request.user, course)
    if enrollment is None:
        if not course.is_open:
            messages.error(request, _("Enrolment in this course is closed."))
            return redirect(course)
        enrollment = Enrollment.objects.create(user=request.user, course=course)
        messages.success(request, _("You are enrolled. Enjoy the course!"))
    first = course.sequences().first()
    return redirect(first.get_absolute_url() if first else course.get_absolute_url())


class LearningMixin:
    """Séquences, tests et résultats : réservés aux inscrits, ouverts en aperçu aux éditeurs."""

    def dispatch(self, request, *args, **kwargs):
        self.course = course_for(request.user, kwargs["slug"])
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        self.enrollment = enrollment_for(request.user, self.course)
        self.preview = self.enrollment is None
        if self.preview and not previews(request.user, self.course):
            messages.info(
                request, _("Enrol in the course to follow its sequences and take its tests.")
            )
            return redirect(self.course)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(_learning_state(self.enrollment))
        context.update(
            course=self.course,
            enrollment=self.enrollment,
            preview=self.preview,
            linkable=True,
            modules=self.course.outline(),
            active_quizzes=set(self.course.active_quizzes().values_list("pk", flat=True)),
            course_final_quiz=self.course.active_quizzes()
            .filter(module=None, sequence=None)
            .first(),
        )
        return context


class SequenceView(LearningMixin, DetailView):
    template_name = "training/sequence_detail.html"
    context_object_name = "sequence"

    def get_queryset(self):
        return Sequence.objects.filter(module__course=self.course).select_related("module")

    def get_context_data(self, **kwargs):
        sequence = self.object
        if self.enrollment is not None:
            self.enrollment.seen.add(sequence)
            complete(self.request, self.enrollment)
        context = super().get_context_data(**kwargs)
        sequences = list(self.course.sequences())
        index = sequences.index(sequence)
        module_sequences = [s for s in sequences if s.module_id == sequence.module_id]
        is_last_of_module = module_sequences[-1] == sequence
        context.update(
            previous=sequences[index - 1] if index else None,
            next=sequences[index + 1] if index + 1 < len(sequences) else None,
            position=index + 1,
            total=len(sequences),
            quiz=sequence.quizzes.filter(pk__in=context["active_quizzes"]).first(),
            module_quiz=(
                sequence.module.quizzes.filter(pk__in=context["active_quizzes"]).first()
                if is_last_of_module
                else None
            ),
            final_quiz=context["course_final_quiz"] if index + 1 == len(sequences) else None,
            fallback=fallback_notice(sequence, "body") if sequence.body else None,
            edit_targets=[sequence],
        )
        return context


class QuizView(LearningMixin, FormView):
    """Passer un test : le score s'affiche aussitôt, avec la correction quand le test est
    réussi ou les tentatives épuisées."""

    template_name = "training/quiz.html"
    form_class = QuizForm

    @cached_property
    def quiz(self):
        return get_object_or_404(Quiz.objects.filter(course=self.course), pk=self.kwargs["pk"])

    def blocked(self):
        """Raison pour laquelle le test ne peut pas être passé maintenant, ou None."""
        enrollment, quiz = self.enrollment, self.quiz
        if not quiz.questions.exists():
            return _("This test has no questions yet.")
        if enrollment is None:
            return _("Preview: enrol in the course to take this test.")
        if quiz.pk in enrollment.passed_quiz_ids():
            return _("You have passed this test.")
        if enrollment.final_quiz_locked(quiz):
            return _("The final test opens once you have passed every other test of the course.")
        if enrollment.attempts_left(quiz) == 0:
            return _("You have used all your attempts for this test.")
        return None

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "quiz": self.quiz}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        quiz, enrollment = self.quiz, self.enrollment
        # En aperçu, les bonnes réponses sont marquées pour la relecture.
        correct_ids = set()
        if self.preview:
            for question in context["form"].questions:
                correct_ids |= question.correct_ids()
        context.update(
            quiz=quiz,
            blocked=self.blocked(),
            attempts=enrollment.attempts.filter(quiz=quiz) if enrollment else [],
            attempts_left=enrollment.attempts_left(quiz) if enrollment else None,
            correct_ids=correct_ids,
            edit_targets=[quiz],
        )
        return context

    def post(self, request, *args, **kwargs):
        if reason := self.blocked():
            messages.error(request, reason)
            return redirect(self.quiz.get_absolute_url())
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        answers = form.answers()
        score = self.quiz.grade(answers)
        attempt = Attempt.objects.create(
            enrollment=self.enrollment,
            quiz=self.quiz,
            answers=answers,
            score=score,
            passed=score >= self.quiz.pass_mark,
        )
        complete(self.request, self.enrollment)
        return redirect(attempt.get_absolute_url())


class AttemptView(LearningMixin, DetailView):
    """Résultat d'une tentative : juste ou faux par question ; les bonnes réponses et les
    explications seulement quand le test est réussi ou qu'il ne reste plus d'essai."""

    template_name = "training/attempt.html"
    context_object_name = "attempt"

    def get_queryset(self):
        if self.enrollment is None:
            return Attempt.objects.none()
        return self.enrollment.attempts.filter(quiz_id=self.kwargs["quiz"]).select_related("quiz")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attempt, enrollment = self.object, self.enrollment
        quiz = attempt.quiz
        attempts_left = enrollment.attempts_left(quiz)
        reveal = attempt.passed or attempts_left == 0
        review = []
        for question in quiz.questions.prefetch_related("choices"):
            selected = {int(pk) for pk in attempt.answers.get(str(question.pk), [])}
            correct = question.correct_ids()
            review.append(
                {
                    "question": question,
                    "right": selected == correct,
                    "choices": [
                        {
                            "choice": choice,
                            "selected": choice.pk in selected,
                            "correct": reveal and choice.pk in correct,
                        }
                        for choice in question.choices.all()
                    ],
                }
            )
        context.update(
            quiz=quiz,
            review=review,
            reveal=reveal,
            attempts_left=attempts_left,
            can_retry=not attempt.passed and attempts_left != 0,
            certificate=Certificate.objects.filter(enrollment=enrollment).first(),
        )
        return context


class CertificateView(DetailView):
    """Certificat imprimable ; son adresse sert aussi de page de vérification publique."""

    template_name = "training/certificate.html"
    context_object_name = "certificate"
    slug_field = "code"
    slug_url_kwarg = "code"

    def get_queryset(self):
        return Certificate.objects.select_related("enrollment__course")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        certificate = self.object
        context["course"] = certificate.course
        context["instructors"] = certificate.course.instructors.select_related("user")
        context["verify_url"] = self.request.build_absolute_uri(certificate.get_absolute_url())
        context["is_holder"] = self.request.user == certificate.enrollment.user
        return context


# Webinaires --------------------------------------------------------------------------------


def visible_webinars():
    """Webinaires montrés au public : publiés ou annulés (pas les brouillons ni ceux à relire)."""
    return Webinar.objects.filter(
        status__in=[Webinar.Status.PUBLISHED, Webinar.Status.CANCELLED]
    ).prefetch_related("speakers__user")


class WebinarListView(ListView):
    """Webinaires à venir (du plus proche au plus lointain), puis rediffusions des passés."""

    template_name = "training/webinar_list.html"
    context_object_name = "past"
    paginate_by = 12

    @cached_property
    def upcoming(self):
        # Un webinaire en cours reste « à venir » jusqu'à sa fin.
        recent = timezone.now() - datetime.timedelta(days=1)
        candidates = visible_webinars().filter(starts_at__gte=recent).order_by("starts_at")
        return [webinar for webinar in candidates if not webinar.is_past]

    def get_queryset(self):
        return (
            visible_webinars()
            .filter(status=Webinar.Status.PUBLISHED, starts_at__lt=timezone.now())
            .exclude(pk__in=[webinar.pk for webinar in self.upcoming])
            .order_by("-starts_at")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["upcoming"] = self.upcoming
        context["query_string"] = ""
        context["edit_targets"] = [Webinar]
        return context


def _registered(request, webinar):
    if webinar.pk in request.session.get("webinar_registrations", []):
        return True
    user = request.user
    return user.is_authenticated and webinar.registrations.filter(user=user).exists()


def _initial_registration(user):
    if not user.is_authenticated:
        return {}
    return {"first_name": user.first_name, "last_name": user.last_name, "email": user.email}


def _send_confirmation(request, registration):
    """Courriel de confirmation avec le lien de connexion. Un échec d'envoi n'annule pas
    l'inscription : il est journalisé."""
    webinar = registration.webinar
    context = {
        "registration": registration,
        "webinar": webinar,
        "url": request.build_absolute_uri(webinar.get_absolute_url()),
    }
    try:
        send_mail(
            _("Registration confirmed: %(title)s") % {"title": webinar.title},
            render_to_string("training/email/webinar_registration.txt", context),
            None,
            [registration.email],
        )
    except Exception:
        logger.exception("Confirmation of webinar registration %s not sent", registration.pk)


class WebinarDetailView(DetailView):
    template_name = "training/webinar_detail.html"
    context_object_name = "webinar"

    def get_object(self, queryset=None):
        webinar = get_object_or_404(
            Webinar.objects.prefetch_related("speakers__user"), slug=self.kwargs["slug"]
        )
        hidden = webinar.status in (Webinar.Status.DRAFT, Webinar.Status.PENDING)
        if hidden and not may(self.request.user, "change", Webinar, webinar):
            raise Http404
        return webinar

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        webinar = self.object
        registered = _registered(self.request, webinar)
        context.update(
            registered=registered,
            show_join_link=bool(webinar.join_url)
            and webinar.status == Webinar.Status.PUBLISHED
            and not webinar.is_past
            and (registered or not webinar.registration_required),
            fallback=fallback_notice(webinar, "description") if webinar.description else None,
            edit_targets=[webinar],
        )
        if webinar.registration_open() and not registered:
            context.setdefault(
                "form",
                WebinarRegistrationForm(
                    webinar=webinar, initial=_initial_registration(self.request.user)
                ),
            )
        return context

    def post(self, request, *args, **kwargs):
        self.object = webinar = self.get_object()
        if not webinar.registration_open():
            messages.error(request, _("Registration for this webinar is closed."))
            return redirect(webinar)
        form = WebinarRegistrationForm(request.POST, webinar=webinar)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        registration = form.save(commit=False)
        if request.user.is_authenticated:
            registration.user = request.user
        registration.save()
        request.session["webinar_registrations"] = [
            *request.session.get("webinar_registrations", []),
            webinar.pk,
        ]
        _send_confirmation(request, registration)
        messages.success(
            request,
            _("You are registered. A confirmation has been sent to %(email)s.")
            % {"email": registration.email},
        )
        return redirect(webinar)


def _ics_text(value):
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _ics_fold(line):
    """Lignes de 75 octets au plus, la suite commençant par une espace (RFC 5545 §3.1)."""
    lines, current = [], ""
    for char in line:
        if len((current + char).encode()) > 75:
            lines.append(current)
            current = " "
        current += char
    lines.append(current)
    return "\r\n".join(lines)


def webinar_calendar(request, slug):
    """Fichier .ics à ajouter à son agenda."""
    webinar = get_object_or_404(visible_webinars(), slug=slug)

    def stamp(moment):
        return moment.astimezone(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//DAARA//Webinars//EN",
        "BEGIN:VEVENT",
        f"UID:webinar-{webinar.pk}@{request.get_host()}",
        f"DTSTAMP:{stamp(timezone.now())}",
        f"DTSTART:{stamp(webinar.starts_at)}",
        f"DTEND:{stamp(webinar.ends_at)}",
        f"SUMMARY:{_ics_text(webinar.title)}",
        f"DESCRIPTION:{_ics_text(webinar.summary)}",
        f"URL:{request.build_absolute_uri(webinar.get_absolute_url())}",
    ]
    if webinar.status == Webinar.Status.CANCELLED:
        lines.append("STATUS:CANCELLED")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    response = HttpResponse(
        "\r\n".join(_ics_fold(line) for line in lines) + "\r\n",
        content_type="text/calendar; charset=utf-8",
    )
    response["Content-Disposition"] = f'attachment; filename="{webinar.slug}.ics"'
    return response
