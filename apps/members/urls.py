from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "members"

# Connexion par identifiant et mot de passe ; ORCID et double authentification
# (django-allauth) arrivent dans la tranche suivante de la phase 1.
urlpatterns = [
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="members/login.html", redirect_authenticated_user=True
        ),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # Lien personnel envoyé à un nouveau compte (commande `invite`) : la personne choisit
    # elle-même son mot de passe, qui ne circule jamais en clair.
    path(
        "password/set/<uidb64>/<token>/",
        views.SetPasswordView.as_view(),
        name="password_set",
    ),
]
