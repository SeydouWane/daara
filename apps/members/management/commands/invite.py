from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction
from django.urls import reverse
from django.utils import translation
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.members.models import Member, Role, RoleAssignment, User

# Rôles attribuables ici : ceux qui n'exigent ni axe ni date de fin (le responsable d'axe et
# l'observateur se règlent dans l'espace, page « Rôles »).
SIMPLE_ROLES = [role for role in Role.values if role not in (Role.AXIS_LEAD, Role.OBSERVER)]


class Command(BaseCommand):
    help = (
        "Crée ou met à jour des comptes par adresse électronique, leur attribue des rôles et "
        "affiche pour chacun un lien personnel pour choisir son mot de passe. "
        "L'identifiant de connexion est l'adresse électronique."
    )

    def add_arguments(self, parser):
        parser.add_argument("emails", nargs="+", metavar="EMAIL")
        parser.add_argument(
            "--role",
            action="append",
            choices=SIMPLE_ROLES,
            default=[],
            help="Rôle à attribuer (répétable), par exemple --role admin.",
        )
        parser.add_argument(
            "--member",
            help=(
                "Slug d'un profil public existant : son compte reçoit l'adresse et les rôles "
                "(une seule adresse)."
            ),
        )
        parser.add_argument(
            "--base-url",
            default=settings.DAARA_BASE_URL,
            help="Adresse du site dans les liens (défaut : DAARA_BASE_URL).",
        )
        parser.add_argument(
            "--language",
            default="fr",
            choices=[code for code, _ in settings.LANGUAGES],
            help="Langue de la page du lien.",
        )
        parser.add_argument(
            "--new-link",
            action="store_true",
            help="Donne aussi un lien aux comptes qui ont déjà un mot de passe.",
        )

    def handle(self, *args, emails, role, member, base_url, language, new_link, **options):
        if member and len(emails) > 1:
            raise CommandError("--member ne s'utilise qu'avec une seule adresse.")
        for email in emails:
            try:
                validate_email(email)
            except ValidationError as error:
                raise CommandError(f"Adresse invalide : {email}") from error
        profile = None
        if member:
            profile = Member.objects.filter(slug=member).first()
            if profile is None:
                raise CommandError(f"Aucun profil « {member} ».")

        with transaction.atomic():
            accounts = [self.account(email.strip().lower(), role, profile) for email in emails]

        days = settings.PASSWORD_RESET_TIMEOUT // 86400
        for user, created in accounts:
            roles = ", ".join(sorted(user.role_assignments.active().values_list("role", flat=True)))
            state = "créé" if created else "mis à jour"
            self.stdout.write(f"\n{user.email} — compte {state} ; rôles : {roles or 'aucun'}")
            if user.has_usable_password() and not new_link:
                self.stdout.write("  a déjà un mot de passe (--new-link pour un nouveau lien)")
                continue
            self.stdout.write(f"  lien (valable {days} jours, une seule fois) :")
            self.stdout.write(f"  {self.link(user, base_url, language)}")

    def account(self, email, roles, profile):
        user = User.objects.filter(email__iexact=email).first()
        created = False
        if profile is not None:
            # Chaque profil a déjà son compte : il devient celui de cette adresse.
            if user is not None and user.pk != profile.user_id:
                raise CommandError(f"{email} appartient déjà à un autre compte.")
            user = profile.user
            if user.email.lower() != email:
                user.username = user.email = email
                user.save(update_fields=["username", "email"])
        elif user is None:
            created = True
            user = User(username=email, email=email)
            user.set_unusable_password()
            user.save()
        for code in roles:
            assignment = RoleAssignment.objects.filter(user=user, role=code, axis=None).first()
            if assignment is None:
                assignment = RoleAssignment(user=user, role=code)
                assignment.full_clean()
                assignment.save()
        return user, created

    def link(self, user, base_url, language):
        with translation.override(language):
            path = reverse(
                "members:password_set",
                kwargs={
                    "uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
                    "token": default_token_generator.make_token(user),
                },
            )
        return base_url.rstrip("/") + path
