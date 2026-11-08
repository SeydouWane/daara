# apps.members

Comptes, institutions partenaires, axes thématiques, profils de membres et rôles (module M2 et spec §3).

## Modèles

- `User` : modèle d'utilisateur personnalisé (`AUTH_USER_MODEL = "members.User"`).
- `Institution` : université ou organisme partenaire (nom traduit, sigle, ville, pays ISO, identifiant ROR normalisé, logo). Aucune institution n'est codée en dur. La migration `0004_senegalese_universities` ajoute les huit universités publiques du Sénégal. Le logo se téléverse dans l'administration à partir du fichier officiel fourni par l'université ; sans logo, le sigle s'affiche en monogramme.
- `Axis` : axe thématique ; nom obligatoire dans chaque langue éditoriale (`DAARA_EDITORIAL_LANGUAGES`).
- `Grade` : table de grades, ordonnée du plus élevé au moins élevé (les grades varient selon les pays).
- `Member` : profil public, relié à un `User` ; rattachements multiples via `Affiliation` (un seul principal), ORCID normalisé et vérifié (clé ISO 7064), statut actif ou alumni.
- `RoleAssignment` : un rôle attribué à un utilisateur, avec dates de début et d'expiration. Contraintes : un responsable d'axe est rattaché à un axe et un seul responsable actif par axe ; un observateur a une expiration de 12 mois au plus.

## Droits : `permissions.py`

La matrice de la spec §3.2 y est recopiée telle quelle. Les droits d'un utilisateur sont l'**union** de la colonne visiteur et de ses rôles actifs : les rôles se cumulent.

```python
from apps.members.permissions import Module, can

can(user, "V", Module.PUBLICATIONS, axis=publication.axis)  # valider dans cet axe ?
```

Un alumni garde la lecture mais perd l'écriture (spec §3.3).

Dans l'espace, `may(user, action, model, obj)` décide de chaque action sur chaque contenu :

- éditeur et administrateur : les lettres de `MANAGE_RULES`, sur tous les contenus ;
- équipe (doctorant, chercheur, responsable d'axe), sur les contenus de `TEAM_CONTENTS` : lecture de tout ; ajout si C ; modification de ses contenus si M (`owns` : créé par lui, ou auteur, porteur, formateur, intervenant) ; le responsable d'axe modifie et valide dans son axe (`axes_of`) ;
- les éléments d'une formation (modules, séquences, tests, questions) suivent les droits de la formation ;
- `may_publish(user, obj)` : rendre public demande P (éditeur, administrateur, ou chercheur pour ses contenus) ou V dans l'axe du contenu. Sans ce droit, on enregistre en brouillon ou on soumet à relecture : le contenu arrive dans la file de validation de ceux qui peuvent le publier.

Le rôle d'observateur (lecture seule et indicateurs, 12 mois au plus) n'a pas de page « Gérer ». Le rôle de collaborateur externe sera limité à un projet quand le module Projets existera (phase 3).

## Annuaire public : `views.py`

- `/{langue}/members/` : membres actifs (ou alumni sur demande), filtres par nom, institution, axe et grade, tri alphabétique ou par grade, 20 par page. Avec HTMX, seule la liste est rechargée (`_directory_results.html`) ; sans JavaScript, le bouton « Filtrer » suffit.
- `/{langue}/members/<slug>/` : profil public (grade, rattachements, axes, biographie avec bandeau de repli, liens ORCID, Google Scholar, HAL, GitHub, Hugging Face, LinkedIn). Les productions rattachées arriveront avec le module Publications.

## Démonstration

`python manage.py seed_demo` (développement seulement) crée trois institutions, trois axes, des grades et quatre comptes aux rôles combinés, mot de passe `daara-demo-2026`.
