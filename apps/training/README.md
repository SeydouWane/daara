# apps.training

Formations, webinaires et inscriptions (module M7).

## Formations

- `Course` : la formation (présentation, objectifs, prérequis, niveau, durée, formateurs, axe). `is_open` ferme les inscriptions sans couper l'accès des inscrits ; `certificate_enabled` décide s'il y a un certificat.
- `CourseModule` → `Sequence` : le programme. Une séquence a un contenu en Markdown, et un lien vers une vidéo et une ressource (pas de lecteur intégré : les pages restent légères, spec §7.5).
- `Quiz` : un test à choix multiples, rattaché à une séquence, à un module, ou à la formation elle-même (test final). Un seul test par emplacement (contraintes de la base). Seuil de réussite en pour cent, nombre de tentatives facultatif.
- `Question` (une ou plusieurs bonnes réponses) → `Choice`. Une question est juste quand exactement les bonnes réponses sont cochées ; chaque question vaut un point.
- `Enrollment` : l'inscription d'un compte. Elle garde les séquences vues et les tentatives (`Attempt`).
- `Certificate` : délivré automatiquement quand toutes les séquences sont vues et tous les tests réussis (`Enrollment.update_completion`). Un test sans question ne compte pas : il ne bloque personne pendant sa rédaction. Le code (`DAARA-XXXXX-XXXXX`) donne l'adresse publique de vérification ; la page s'imprime en A4 à l'italienne (ou s'enregistre en PDF depuis le navigateur).

Parcours de l'apprenant :

1. `/{langue}/training/` : catalogue (recherche, niveau, axe) ; `/{langue}/training/<slug>/` : présentation et programme.
2. Inscription (compte nécessaire), puis séquences `/training/<slug>/sequences/<id>/` : ouvrir une séquence la marque comme vue.
3. Tests `/training/<slug>/tests/<id>/` : score immédiat. Les bonnes réponses et les explications ne s'affichent qu'une fois le test réussi ou les tentatives épuisées. Le test final s'ouvre quand tous les autres tests sont réussis.
4. Certificat `/{langue}/certificates/<code>/`, aussi listé dans « Mes formations » de l'espace.

Les éditeurs et les administrateurs voient les formations en brouillon et parcourent les séquences en aperçu, sans inscription ni suivi ; en aperçu, un test montre ses bonnes réponses.

## Webinaires

- `Webinar` : date (heure de Dakar), durée, intervenants (membres et invités), lien de connexion, nombre de places, rediffusion, diaporama, DOI.
- `WebinarRegistration` : nom, adresse, institution, consentement. Une adresse ne s'inscrit qu'une fois. Le lien de connexion n'apparaît qu'aux inscrits (ou à tous si l'inscription n'est pas obligatoire) et part dans le courriel de confirmation (`EMAIL_URL`).
- `/{langue}/webinars/` : à venir, puis passés avec leur rediffusion ; `/webinars/<slug>/calendar.ics` ajoute le webinaire à un agenda.

## Gestion

Tout se gère dans l'espace (« Formation et actualités » du sidebar). Les modules, séquences, tests et questions se créent depuis la page de leur formation (voir apps/dashboard/README.md). L'éditeur consulte les inscriptions et les certificats ; seul l'administrateur inscrit quelqu'un, corrige le nom imprimé ou retire un certificat.
