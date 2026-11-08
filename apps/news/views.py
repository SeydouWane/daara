from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.generic import DetailView, ListView

from apps.core.i18n import fallback_notice
from apps.members.permissions import may

from .models import NewsItem


def visible_news():
    """Actualités et appels publiés, à partir de leur date de publication."""
    return NewsItem.objects.filter(
        status=NewsItem.Status.PUBLISHED, published_on__lte=timezone.localdate()
    ).select_related("axis")


def open_calls():
    today = timezone.localdate()
    return (
        visible_news()
        .filter(kind__in=NewsItem.CALLS)
        .filter(Q(deadline__isnull=True) | Q(deadline__gte=today))
        .order_by("deadline")
    )


class NewsListView(ListView):
    """Actualités et appels (module M8) : filtre « actualités » ou « appels », recherche ;
    avec HTMX, seule la liste est renvoyée."""

    template_name = "news/news_list.html"
    context_object_name = "items"
    paginate_by = 12
    KINDS = {
        "news": (NewsItem.Kind.NEWS, NewsItem.Kind.EVENT),
        "calls": NewsItem.CALLS,
    }

    def get_queryset(self):
        params = self.request.GET
        items = visible_news()
        if params.get("kind") in self.KINDS:
            items = items.filter(kind__in=self.KINDS[params["kind"]])
        if query := params.get("q", "").strip():
            items = items.filter(Q(title__icontains=query) | Q(summary__icontains=query))
        return items

    def get_template_names(self):
        if self.request.headers.get("HX-Request"):
            return ["news/_news_results.html"]
        return [self.template_name]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET
        context["filters"] = params
        context["open_calls"] = (
            open_calls()[:3]
            if not (params.get("kind") or params.get("q") or params.get("page"))
            else []
        )
        query = params.copy()
        query.pop("page", None)
        context["query_string"] = query.urlencode()
        context["edit_targets"] = [NewsItem]
        return context


class NewsDetailView(DetailView):
    template_name = "news/news_detail.html"
    context_object_name = "item"

    def get_object(self, queryset=None):
        """Publié, ou pas encore pour qui peut le modifier (relecture avant publication)."""
        item = get_object_or_404(NewsItem.objects.select_related("axis"), slug=self.kwargs["slug"])
        if not visible_news().filter(pk=item.pk).exists():
            if not may(self.request.user, "change", NewsItem, item):
                raise Http404
        return item

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        item = self.object
        context["fallback"] = fallback_notice(item, "body") if item.body else None
        context["more"] = visible_news().exclude(pk=item.pk)[:3]
        context["edit_targets"] = [item]
        return context
