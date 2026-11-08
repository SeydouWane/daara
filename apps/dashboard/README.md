# apps.dashboard

Espace connecté (`/{langue}/dashboard/`) : un sidebar unique qui réunit les droits de tous les rôles actifs de l'utilisateur (module M9).

- `navigation.py` : registre des sections et des liens. Chaque lien porte la condition qui l'affiche, et `DashboardMixin` applique la même condition à la vue : le menu et les accès ne peuvent pas diverger. Pour ajouter une page, déclarer son lien ici, puis sa vue avec `url_name`.
  Les sections suivent les menus de la vitrine : « Mon espace » et « Suivi » restent ouvertes ; les sections de gestion (Formation et actualités, Recherche, Membres et partenaires, Site public, Administration) sont repliées et s'ouvrent quand elles contiennent la page affichée.
- `views.py` : vue d'ensemble, profil (modifiable par son titulaire), formations suivies (« Mes formations »), file de validation (contenus « à relire » que l'utilisateur peut publier ; ceux de son axe pour un responsable d'axe), traductions manquantes (du plus ancien au plus récent), premiers indicateurs (le tableau de bord observateur complet arrive au lot 4), journal des actions.

## Pages « Gérer »

Le back-office des éditeurs et des administrateurs, dans le design de l'espace : tout ce que montre le site public s'y modifie (accueil et pied de page, cartes de l'accueil, pages, standards, étapes de partenariat, formations, webinaires, actualités et appels, axes, publications, jeux de données, modèles et code, projets, membres, institutions), plus les comptes, les rôles et les grades, et la consultation des inscriptions et des certificats.

- `manage.py` : registre des contenus. Chacun déclare son formulaire, les colonnes de sa liste et ses champs de recherche ; quatre vues génériques servent la liste, l'ajout, la modification et la suppression (`/dashboard/manage/<clé>/…`). Pour rendre un nouveau contenu gérable : un formulaire dans `forms.py`, une entrée dans le registre, une règle dans `MANAGE_RULES`, un lien dans le sidebar.
- Droits : `permissions.may()` (apps/members/permissions.py), tirée de la matrice §3.2, juge chaque action sur chaque contenu. L'éditeur rédige les textes, seul l'administrateur touche à la structure (institutions, comptes, rôles) et supprime. Les membres de l'équipe voient les contenus de recherche, de formation et d'actualité, ajoutent selon leurs rôles et modifient les leurs ; un contenu qu'on ne peut pas modifier s'affiche dans la liste sans lien. Sans droit de publier, seuls les statuts « brouillon » et « à relire » sont proposés.
- `forms.py` : `ManageForm` met en forme les champs, passe les textes longs en zone de texte et place les versions FR / EN d'un champ côte à côte. Les adresses (slug) se construisent à partir du titre et ne changent plus ensuite. Ajouter un membre lui ouvre son compte ; les auteurs d'une production s'éditent avec elle.
- Chaque ajout, modification et suppression est inscrit au journal des actions (`LogEntry`), consultable par l'administrateur.
- Éléments d'un contenu (`Managed.parent`) : les modules, séquences, tests et questions d'une formation n'ont pas de liste propre. Ils se créent depuis la page de leur parent (`/manage/sequences/new/?module=12`), qui est aussi la page de retour après enregistrement ou suppression ; le fil d'Ariane remonte jusqu'à la formation et le sidebar éclaire « Formations ». `Managed.panel` affiche sous le formulaire le programme d'une formation ou les questions d'un test ; `formset_template` met en forme les réponses d'une question (au moins deux, une seule juste pour une question à réponse unique).
- Un contenu en lecture seule pour l'éditeur (inscriptions, certificats) s'affiche sans lien de modification.

## Vue d'ensemble et indicateurs

- `indicators.py` calcule les chiffres à la demande : `team()` (chiffres clés, publications par année et par type, accès ouvert, membres par institution, inscriptions et certificats par mois), `personal()` (ses publications, ses soumissions, ses formations), `pending_reviews()` (la file de validation), `expiring_roles()`. Les comptes regroupés vident le tri par défaut des modèles (`order_by()`), sinon il entrerait dans le GROUP BY.
- `charts.py` calcule la géométrie (axes ronds, hauteurs, courbes, petites courbes) ; les gabarits de `templates/dashboard/charts/` dessinent en HTML et SVG, sans bibliothèque. Toutes les coordonnées sont des chaînes à point décimal : la localisation française écrirait une virgule et casserait le SVG.
- `static/js/charts.js` ajoute les infobulles (colonnes, réticule des courbes, flèches du clavier) ; sans script, chaque graphique garde ses étiquettes et son tableau « Voir les données ».
- La vue d'ensemble montre à chacun ses tâches (à valider, à traduire, rôles qui expirent) et son activité ; « L'équipe en chiffres » n'apparaît qu'aux rôles qui ont accès aux indicateurs (pas au doctorant).
