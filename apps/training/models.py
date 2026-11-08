"""Formations et webinaires (module M7).

Une formation (`Course`) se découpe en modules, chaque module en séquences. Un test (`Quiz`) se
rattache à une séquence, à un module ou à la formation elle-même : c'est alors le test final,
ouvert quand tous les autres tests sont réussis. Un apprenant inscrit (`Enrollment`) suit les
séquences et passe les tests ; quand il a vu toutes les séquences et réussi tous les tests, il
reçoit un certificat (`Certificate`) vérifiable en ligne par son code.
"""

import datetime
import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.fields import HttpsURLField
from apps.core.images import generate_renditions, validate_image_size
from apps.core.models import TimeStampedModel
from apps.members.models import Axis, Member


class Course(TimeStampedModel):
    """Formation : présentation, programme (modules et séquences), tests et certificat."""

    class Status(models.TextChoices):
        DRAFT = "draft", _("Draft")
        PENDING = "pending", _("Pending review")
        PUBLISHED = "published", _("Published")
        ARCHIVED = "archived", _("Archived")

    class Level(models.TextChoices):
        BEGINNER = "beginner", _("Beginner")
        INTERMEDIATE = "intermediate", _("Intermediate")
        ADVANCED = "advanced", _("Advanced")

    title = models.CharField(_("title"), max_length=200)
    slug = models.SlugField(_("slug"), max_length=120, unique=True)
    summary = models.CharField(_("summary"), max_length=300, help_text=_("One or two sentences."))
    description = models.TextField(_("description"), blank=True, help_text=_("Markdown."))
    objectives = models.TextField(
        _("learning objectives"), blank=True, help_text=_("One objective per line.")
    )
    prerequisites = models.TextField(_("prerequisites"), blank=True)
    level = models.CharField(_("level"), max_length=12, choices=Level, default=Level.BEGINNER)
    language = models.CharField(
        _("teaching language"), max_length=8, blank=True, help_text=_("E.g. fr, en.")
    )
    duration_hours = models.PositiveSmallIntegerField(_("duration (hours)"), null=True, blank=True)
    axis = models.ForeignKey(
        Axis,
        verbose_name=_("research axis"),
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="courses",
    )
    instructors = models.ManyToManyField(
        Member, verbose_name=_("instructors"), related_name="courses_taught", blank=True
    )
    status = models.CharField(_("status"), max_length=10, choices=Status, default=Status.DRAFT)
    is_open = models.BooleanField(
        _("open for enrolment"),
        default=True,
        help_text=_("Untick to close enrolment; enrolled learners keep their access."),
    )
    certificate_enabled = models.BooleanField(
        _("certificate on completion"),
        default=True,
        help_text=_("Issued when every sequence has been viewed and every test passed."),
    )
    image = models.ImageField(
        _("cover image"),
        upload_to="courses/",
        blank=True,
        width_field="image_width",
        height_field="image_height",
        validators=[validate_image_size],
        help_text=_("Optional photo. Converted to WebP."),
    )
    image_alt = models.CharField(
        _("image description"),
        max_length=200,
        blank=True,
        help_text=_("Describe the photo for people who cannot see it."),
    )
    image_width = models.PositiveIntegerField(null=True, blank=True, editable=False)
    image_height = models.PositiveIntegerField(null=True, blank=True, editable=False)

    IMAGE_WIDTHS = (480, 960)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("training course")
        verbose_name_plural = _("training courses")

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        generate_renditions(self.image, self.IMAGE_WIDTHS)

    def get_absolute_url(self):
        return reverse("training:course", args=[self.slug])

    def objective_list(self):
        return [line.strip(" -•*\t") for line in self.objectives.splitlines() if line.strip()]

    def outline(self):
        """Modules dans l'ordre, avec leurs séquences et leurs tests préchargés."""
        return self.modules.prefetch_related("sequences__quizzes", "quizzes")

    def sequences(self):
        """Toutes les séquences, dans l'ordre du programme."""
        return Sequence.objects.filter(module__course=self).order_by(
            "module__order", "module__pk", "order", "pk"
        )

    @property
    def final_quiz(self):
        return self.quizzes.filter(module=None, sequence=None).first()

    def active_quizzes(self):
        """Tests qui comptent pour l'apprenant : ceux qui ont au moins une question. Un test
        en préparation ne bloque ni l'avancement ni le certificat."""
        return self.quizzes.filter(questions__isnull=False).distinct()


class CourseModule(TimeStampedModel):
    """Module d'une formation : un ensemble de séquences, avec un test facultatif."""

    course = models.ForeignKey(
        Course, verbose_name=_("training course"), on_delete=models.CASCADE, related_name="modules"
    )
    title = models.CharField(_("title"), max_length=200)
    summary = models.TextField(_("summary"), blank=True)
    order = models.PositiveSmallIntegerField(_("order"), default=0)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = _("module")
        verbose_name_plural = _("modules")

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return f"{self.course.get_absolute_url()}#module-{self.pk}"


class Sequence(TimeStampedModel):
    """Séquence d'un module : un contenu à lire, une vidéo ou une ressource à consulter.

    La vidéo et la ressource sont des liens : la page reste légère, sans lecteur intégré
    (spec §7.5, connexions à 1 Mbit/s).
    """

    module = models.ForeignKey(
        CourseModule, verbose_name=_("module"), on_delete=models.CASCADE, related_name="sequences"
    )
    title = models.CharField(_("title"), max_length=200)
    body = models.TextField(_("content"), blank=True, help_text=_("Markdown."))
    video_url = HttpsURLField(
        _("video"), blank=True, help_text=_("YouTube, PeerTube or Zenodo link.")
    )
    resource_url = HttpsURLField(
        _("resource"), blank=True, help_text=_("Slides, notebook, dataset or reading.")
    )
    duration_minutes = models.PositiveSmallIntegerField(
        _("duration (minutes)"), null=True, blank=True
    )
    order = models.PositiveSmallIntegerField(_("order"), default=0)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = _("sequence")
        verbose_name_plural = _("sequences")

    def __str__(self):
        return self.title

    @property
    def course(self):
        return self.module.course

    def get_absolute_url(self):
        return reverse("training:sequence", args=[self.module.course.slug, self.pk])


PLACE_TAKEN = _("This place already has a test: edit that one instead.")


class Quiz(TimeStampedModel):
    """Test à choix multiples, rattaché à une séquence, à un module ou, sans l'un ni l'autre,
    à la formation : c'est le test final. Un seul test par emplacement."""

    course = models.ForeignKey(
        Course, verbose_name=_("training course"), on_delete=models.CASCADE, related_name="quizzes"
    )
    module = models.ForeignKey(
        CourseModule,
        verbose_name=_("module"),
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="quizzes",
        help_text=_("For a test at the end of a module."),
    )
    sequence = models.ForeignKey(
        Sequence,
        verbose_name=_("sequence"),
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="quizzes",
        help_text=_("For a test at the end of a sequence. Leave both empty for the final test."),
    )
    title = models.CharField(_("title"), max_length=200)
    instructions = models.TextField(_("instructions"), blank=True)
    pass_mark = models.PositiveSmallIntegerField(
        _("pass mark (%)"),
        default=70,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text=_("Minimum score to pass, in percent."),
    )
    max_attempts = models.PositiveSmallIntegerField(
        _("maximum attempts"),
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
        help_text=_("Leave empty for unlimited attempts."),
    )

    class Meta:
        ordering = ["pk"]
        verbose_name = _("test")
        verbose_name_plural = _("tests")
        constraints = [
            models.CheckConstraint(
                condition=Q(module__isnull=True) | Q(sequence__isnull=True),
                name="quiz_single_placement",
                violation_error_message=_("Choose a module or a sequence, not both."),
            ),
            models.UniqueConstraint(
                fields=["course"],
                condition=Q(module__isnull=True, sequence__isnull=True),
                name="one_final_quiz_per_course",
                violation_error_message=PLACE_TAKEN,
            ),
            models.UniqueConstraint(
                fields=["module"],
                condition=Q(module__isnull=False),
                name="one_quiz_per_module",
                violation_error_message=PLACE_TAKEN,
            ),
            models.UniqueConstraint(
                fields=["sequence"],
                condition=Q(sequence__isnull=False),
                name="one_quiz_per_sequence",
                violation_error_message=PLACE_TAKEN,
            ),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("training:quiz", args=[self.course.slug, self.pk])

    @property
    def is_final(self):
        return self.module_id is None and self.sequence_id is None

    def placement(self):
        if self.sequence_id:
            return _("Sequence test: %(name)s") % {"name": self.sequence}
        if self.module_id:
            return _("Module test: %(name)s") % {"name": self.module}
        return _("Final test")

    def clean(self):
        if self.module_id and self.module.course_id != self.course_id:
            raise ValidationError({"module": _("This module belongs to another course.")})
        if self.sequence_id and self.sequence.module.course_id != self.course_id:
            raise ValidationError({"sequence": _("This sequence belongs to another course.")})
        # La formation n'est pas un champ du formulaire : la contrainte du test final ne serait
        # pas vérifiée avant l'enregistrement.
        finals = Quiz.objects.filter(course_id=self.course_id, module=None, sequence=None)
        if self.is_final and finals.exclude(pk=self.pk).exists():
            raise ValidationError(PLACE_TAKEN)

    def grade(self, answers):
        """Score en pour cent des réponses `answers` ({id de question: [id de choix]})."""
        questions = list(self.questions.prefetch_related("choices"))
        if not questions:
            return 0
        right = sum(question.is_right(answers.get(str(question.pk), [])) for question in questions)
        return round(100 * right / len(questions))


class Question(models.Model):
    class Kind(models.TextChoices):
        SINGLE = "single", _("One correct answer")
        MULTIPLE = "multiple", _("Several correct answers")

    quiz = models.ForeignKey(
        Quiz, verbose_name=_("test"), on_delete=models.CASCADE, related_name="questions"
    )
    text = models.TextField(_("question"))
    kind = models.CharField(_("type"), max_length=10, choices=Kind, default=Kind.SINGLE)
    explanation = models.TextField(
        _("explanation"),
        blank=True,
        help_text=_("Shown with the correction, once the test is passed or the attempts used up."),
    )
    order = models.PositiveSmallIntegerField(_("order"), default=0)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = _("question")
        verbose_name_plural = _("questions")

    def __str__(self):
        return self.text if len(self.text) <= 80 else f"{self.text[:79]}…"

    def correct_ids(self):
        return {choice.pk for choice in self.choices.all() if choice.is_correct}

    def is_right(self, selected):
        """Juste si les choix cochés sont exactement les bonnes réponses."""
        return {int(pk) for pk in selected} == self.correct_ids()


class Choice(models.Model):
    question = models.ForeignKey(
        Question, verbose_name=_("question"), on_delete=models.CASCADE, related_name="choices"
    )
    text = models.CharField(_("answer"), max_length=300)
    is_correct = models.BooleanField(_("correct answer"), default=False)

    class Meta:
        ordering = ["pk"]
        verbose_name = _("answer")
        verbose_name_plural = _("answers")

    def __str__(self):
        return self.text


class Enrollment(models.Model):
    """Inscription d'un compte à une formation : séquences vues, tentatives, certificat."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("account"),
        on_delete=models.CASCADE,
        related_name="enrollments",
    )
    course = models.ForeignKey(
        Course,
        verbose_name=_("training course"),
        on_delete=models.PROTECT,
        related_name="enrollments",
    )
    enrolled_at = models.DateTimeField(_("enrolled on"), auto_now_add=True)
    completed_at = models.DateTimeField(_("completed on"), null=True, blank=True)
    seen = models.ManyToManyField(
        Sequence, verbose_name=_("sequences viewed"), related_name="+", blank=True
    )

    class Meta:
        ordering = ["-enrolled_at"]
        verbose_name = _("enrolment")
        verbose_name_plural = _("enrolments")
        constraints = [models.UniqueConstraint(fields=["user", "course"], name="unique_enrollment")]

    def __str__(self):
        name = self.user.get_full_name() or self.user.get_username()
        return f"{name} — {self.course}"

    def passed_quiz_ids(self):
        return set(self.attempts.filter(passed=True).values_list("quiz_id", flat=True))

    def progress(self):
        """Avancement en pour cent : séquences vues et tests réussis, à parts égales par étape."""
        sequences = set(self.course.sequences().values_list("pk", flat=True))
        quizzes = set(self.course.active_quizzes().values_list("pk", flat=True))
        total = len(sequences) + len(quizzes)
        if not total:
            return 0
        seen = sequences & set(self.seen.values_list("pk", flat=True))
        done = len(seen) + len(quizzes & self.passed_quiz_ids())
        return round(100 * done / total)

    def attempts_left(self, quiz):
        if quiz.max_attempts is None:
            return None
        return max(quiz.max_attempts - self.attempts.filter(quiz=quiz).count(), 0)

    def final_quiz_locked(self, quiz):
        """Le test final s'ouvre quand tous les autres tests de la formation sont réussis."""
        if not quiz.is_final:
            return False
        others = set(self.course.active_quizzes().exclude(pk=quiz.pk).values_list("pk", flat=True))
        return not others <= self.passed_quiz_ids()

    @transaction.atomic
    def update_completion(self):
        """Note l'achèvement et délivre le certificat dès que tout est vu et réussi."""
        if self.completed_at is None:
            if self.progress() < 100:
                return None
            self.completed_at = timezone.now()
            self.save(update_fields=["completed_at"])
        if not self.course.certificate_enabled:
            return None
        certificate = Certificate.objects.filter(enrollment=self).first()
        if certificate is None:
            final = self.course.final_quiz
            best = self.attempts.filter(quiz=final).order_by("-score").first() if final else None
            certificate = Certificate.objects.create(
                enrollment=self,
                holder_name=self.user.get_full_name() or self.user.get_username(),
                score=best.score if best else None,
            )
        return certificate


class Attempt(models.Model):
    enrollment = models.ForeignKey(
        Enrollment, verbose_name=_("enrolment"), on_delete=models.CASCADE, related_name="attempts"
    )
    quiz = models.ForeignKey(
        Quiz, verbose_name=_("test"), on_delete=models.CASCADE, related_name="attempts"
    )
    answers = models.JSONField(_("answers"), default=dict)
    score = models.PositiveSmallIntegerField(_("score (%)"))
    passed = models.BooleanField(_("passed"))
    submitted_at = models.DateTimeField(_("submitted on"), auto_now_add=True)

    class Meta:
        ordering = ["-submitted_at"]
        verbose_name = _("attempt")
        verbose_name_plural = _("attempts")

    def __str__(self):
        return f"{self.quiz} — {self.score} %"

    def get_absolute_url(self):
        return reverse("training:attempt", args=[self.quiz.course.slug, self.quiz_id, self.pk])


# Alphabet des codes de certificat : sans 0/O ni 1/I, faciles à confondre en recopiant.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_certificate_code():
    while True:
        raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(10))
        code = f"DAARA-{raw[:5]}-{raw[5:]}"
        if not Certificate.objects.filter(code=code).exists():
            return code


class Certificate(models.Model):
    """Certificat de réussite. Son code permet à quiconque d'en vérifier l'authenticité."""

    enrollment = models.OneToOneField(
        Enrollment,
        verbose_name=_("enrolment"),
        on_delete=models.CASCADE,
        related_name="certificate",
    )
    code = models.CharField(_("verification code"), max_length=20, unique=True, editable=False)
    holder_name = models.CharField(
        _("holder's name"), max_length=300, help_text=_("As printed on the certificate.")
    )
    score = models.PositiveSmallIntegerField(_("final test score (%)"), null=True, blank=True)
    issued_at = models.DateTimeField(_("issued on"), default=timezone.now)

    class Meta:
        ordering = ["-issued_at"]
        verbose_name = _("certificate")
        verbose_name_plural = _("certificates")

    def __str__(self):
        return self.code

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = new_certificate_code()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("training:certificate", args=[self.code])

    @property
    def course(self):
        return self.enrollment.course


class Webinar(TimeStampedModel):
    """Webinaire : date, intervenants, lien de connexion, inscriptions et rediffusion."""

    class Status(models.TextChoices):
        DRAFT = "draft", _("Draft")
        PENDING = "pending", _("Pending review")
        PUBLISHED = "published", _("Published")
        CANCELLED = "cancelled", _("Cancelled")

    title = models.CharField(_("title"), max_length=200)
    slug = models.SlugField(_("slug"), max_length=120, unique=True)
    summary = models.CharField(_("summary"), max_length=300, help_text=_("One or two sentences."))
    description = models.TextField(_("description"), blank=True, help_text=_("Markdown."))
    starts_at = models.DateTimeField(_("date and time"), help_text=_("Dakar time (GMT)."))
    duration_minutes = models.PositiveSmallIntegerField(_("duration (minutes)"), default=60)
    language = models.CharField(
        _("language"), max_length=8, blank=True, help_text=_("Language of the talk, e.g. fr.")
    )
    axis = models.ForeignKey(
        Axis,
        verbose_name=_("research axis"),
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="webinars",
    )
    speakers = models.ManyToManyField(
        Member, verbose_name=_("speakers"), related_name="webinars", blank=True
    )
    guest_speakers = models.CharField(
        _("guest speakers"),
        max_length=300,
        blank=True,
        help_text=_("Speakers from outside DAARA, separated by commas."),
    )
    registration_required = models.BooleanField(_("registration required"), default=True)
    capacity = models.PositiveIntegerField(
        _("capacity"), null=True, blank=True, help_text=_("Leave empty for no limit.")
    )
    join_url = HttpsURLField(
        _("connection link"),
        blank=True,
        help_text=_(
            "Video-conference link. Shown to registered participants, or to everyone when "
            "registration is not required."
        ),
    )
    recording_url = HttpsURLField(_("recording"), blank=True)
    slides_url = HttpsURLField(_("slides"), blank=True)
    doi = models.CharField(
        _("DOI"),
        max_length=255,
        blank=True,
        help_text=_("DOI of the recording, e.g. 10.5281/zenodo.123."),
    )
    status = models.CharField(_("status"), max_length=10, choices=Status, default=Status.DRAFT)
    image = models.ImageField(
        _("cover image"),
        upload_to="webinars/",
        blank=True,
        width_field="image_width",
        height_field="image_height",
        validators=[validate_image_size],
        help_text=_("Optional photo. Converted to WebP."),
    )
    image_alt = models.CharField(
        _("image description"),
        max_length=200,
        blank=True,
        help_text=_("Describe the photo for people who cannot see it."),
    )
    image_width = models.PositiveIntegerField(null=True, blank=True, editable=False)
    image_height = models.PositiveIntegerField(null=True, blank=True, editable=False)

    IMAGE_WIDTHS = (480, 960)

    class Meta:
        ordering = ["-starts_at"]
        verbose_name = _("webinar")
        verbose_name_plural = _("webinars")

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        generate_renditions(self.image, self.IMAGE_WIDTHS)

    def get_absolute_url(self):
        return reverse("training:webinar", args=[self.slug])

    @property
    def ends_at(self):
        return self.starts_at + datetime.timedelta(minutes=self.duration_minutes)

    @property
    def is_past(self):
        return self.ends_at < timezone.now()

    def registration_count(self):
        return self.registrations.count()

    def is_full(self):
        return self.capacity is not None and self.registration_count() >= self.capacity

    def registration_open(self):
        return (
            self.status == self.Status.PUBLISHED
            and self.registration_required
            and not self.is_past
            and not self.is_full()
        )

    def guest_speaker_list(self):
        return [name.strip() for name in self.guest_speakers.split(",") if name.strip()]

    @property
    def doi_url(self):
        return f"https://doi.org/{self.doi}" if self.doi else ""


class WebinarRegistration(models.Model):
    """Inscription d'une personne à un webinaire, avec ou sans compte DAARA."""

    webinar = models.ForeignKey(
        Webinar, verbose_name=_("webinar"), on_delete=models.CASCADE, related_name="registrations"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("account"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="webinar_registrations",
    )
    first_name = models.CharField(_("first name"), max_length=150)
    last_name = models.CharField(_("last name"), max_length=150)
    email = models.EmailField(_("email address"))
    institution = models.CharField(_("institution"), max_length=200, blank=True)
    created_at = models.DateTimeField(_("registered on"), auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("webinar registration")
        verbose_name_plural = _("webinar registrations")
        constraints = [
            models.UniqueConstraint(fields=["webinar", "email"], name="unique_webinar_registration")
        ]

    def __str__(self):
        return f"{self.first_name} {self.last_name}"
