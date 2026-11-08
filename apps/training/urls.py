from django.urls import path

from . import views

app_name = "training"

urlpatterns = [
    path("training/", views.CourseListView.as_view(), name="list"),
    path("training/<slug:slug>/", views.CourseDetailView.as_view(), name="course"),
    path("training/<slug:slug>/enrol/", views.enroll, name="enroll"),
    path(
        "training/<slug:slug>/sequences/<int:pk>/",
        views.SequenceView.as_view(),
        name="sequence",
    ),
    path("training/<slug:slug>/tests/<int:pk>/", views.QuizView.as_view(), name="quiz"),
    path(
        "training/<slug:slug>/tests/<int:quiz>/results/<int:pk>/",
        views.AttemptView.as_view(),
        name="attempt",
    ),
    path("certificates/<str:code>/", views.CertificateView.as_view(), name="certificate"),
    path("webinars/", views.WebinarListView.as_view(), name="webinars"),
    path("webinars/<slug:slug>/", views.WebinarDetailView.as_view(), name="webinar"),
    path("webinars/<slug:slug>/calendar.ics", views.webinar_calendar, name="webinar_calendar"),
]
