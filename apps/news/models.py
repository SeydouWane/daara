from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.fields import HttpsURLField
from apps.core.images import generate_renditions, validate_image_size
from apps.core.models import TimeStampedModel
from apps.members.models import Axis


class NewsItem(TimeStampedModel):
    """Actualité ou appel (module M8) : candidatures, communications, projets.

    Un contenu publié n'apparaît qu'à partir de sa date de publication : on peut le préparer
    à l'avance. Un appel se ferme seul après sa date limite.
    """

    class Kind(models.TextChoices):
        NEWS = "news", _("News item")
        EVENT = "event", _("Event")
        CALL_FOR_APPLICATIONS = "applications", _("Call for applications")
        CALL_FOR_PAPERS = "papers", _("Call for papers")
        CALL_FOR_PROJECTS = "projects", _("Call for projects")

    CALLS = (Kind.CALL_FOR_APPLICATIONS, Kind.CALL_FOR_PAPERS, Kind.CALL_FOR_PROJECTS)

    class Status(models.TextChoices):
        DRAFT = "draft", _("Draft")
        PENDING = "pending", _("Pending review")
        PUBLISHED = "published", _("Published")

    kind = models.CharField(_("type"), max_length=12, choices=Kind, default=Kind.NEWS)
    title = models.CharField(_("title"), max_length=200)
    slug = models.SlugField(_("slug"), max_length=120, unique=True)
    summary = models.CharField(_("summary"), max_length=300, help_text=_("One or two sentences."))
    body = models.TextField(_("content"), blank=True, help_text=_("Markdown."))
    status = models.CharField(_("status"), max_length=10, choices=Status, default=Status.DRAFT)
    published_on = models.DateField(_("publication date"), default=timezone.localdate)
    deadline = models.DateField(
        _("deadline"), null=True, blank=True, help_text=_("Calls: last day to apply.")
    )
    link = HttpsURLField(
        _("link"),
        max_length=500,
        blank=True,
        help_text=_("Full call text, application form or event page."),
    )
    axis = models.ForeignKey(
        Axis,
        verbose_name=_("research axis"),
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="news",
    )
    image = models.ImageField(
        _("cover image"),
        upload_to="news/",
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
        ordering = ["-published_on", "-pk"]
        verbose_name = _("news item or call")
        verbose_name_plural = _("news and calls")

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        generate_renditions(self.image, self.IMAGE_WIDTHS)

    def get_absolute_url(self):
        return reverse("news:detail", args=[self.slug])

    @property
    def is_call(self):
        return self.kind in self.CALLS

    @property
    def is_open(self):
        """Un appel est ouvert jusqu'à sa date limite incluse."""
        return self.deadline is None or self.deadline >= timezone.localdate()
