# Documentation technique

Ce dossier rassemble la documentation technique de DAARA et les notes de passation : toute passation de rôle donne lieu à une note écrite de deux pages déposée ici (spec §2.3).

## Écarts assumés par rapport à la spécification v1

| Sujet | Spécification | Choix retenu | Raison |
|---|---|---|---|
| Formatage | ruff **et** black | ruff seul (`ruff format`) | `ruff format` reproduit black ; deux outils feraient doublon. |
| Bascule de langue | sélecteur par cookie | lien GET `/i18n/<langue>/?next=…` | le formulaire POST de Django impose un jeton CSRF dans chaque page, incompatible avec le cache de 15 minutes des pages publiques (§7.5). |
| Logo animé | pas d'animation imposée | boucle continue de 12 s : trait qui se fixe en point, puis DAARA cède la place à sa signification (dans la langue de la page) et revient ; bouton « Mettre en pause les animations » en pied de page | demande du porteur de projet. Une animation automatique de plus de 5 s doit pouvoir être arrêtée (WCAG 2.1 critère 2.2.2, niveau A, exigé par §10.4) ; la préférence système « réduire les animations » coupe aussi la boucle. La largeur du nom complet est réservée pour que l'en-tête ne bouge pas. |
| Profils | un profil par utilisateur | rôles cumulables, droits = union des rôles actifs ; un seul sidebar qui réunit les sections de tous les rôles | demande du porteur de projet ; règle aussi le cas du responsable d'axe, qui n'a que « V » dans la matrice et cumule en pratique le rôle de chercheur. |
| Grades | liste fixe (PT, MC, CT…) | table modifiable dans l'administration | les grades diffèrent selon les pays des universités partenaires. |
| Menus de la vitrine | pages du module M1 | menus complets dès maintenant (à propos, recherche, membres, formation et actualités, contact) ; les modules à venir s'affichent « bientôt », sans lien | montrer l'arborescence finale sans lien cassé ; chaque entrée s'active seule quand son module existe. |
| Corps des pages éditoriales | non précisé | Markdown, nettoyé à l'affichage | lisible dans l'administration, sans éditeur riche à maintenir. |
| Logos des universités | non précisé | téléversés dans l'administration depuis les fichiers officiels, monogramme en attendant | un logo est une marque : il se récupère auprès du service communication de chaque université, avec son accord, plutôt que copié d'un site web. |
| Illustrations | images WebP (§7.5) | illustrations SVG dessinées pour DAARA ; photos de couverture facultatives, converties en WebP | quelques Ko au lieu de centaines, aucune question de droits, cohérence avec la charte. |
| Périmètre institutionnel | UNCHK et USSEIN | toutes les universités partenaires | correction du porteur de projet : les institutions seront une donnée, pas deux valeurs codées en dur. |
| Back-office | administration Django | pages « Gérer » dans l'espace, au design de DAARA ; droits tirés de la matrice des rôles (`MANAGE_RULES`) ; l'administration Django reste un recours technique réservé aux super-utilisateurs, liée nulle part | demande du porteur de projet : l'équipe ne voit pas l'administration Django. Un rôle suffit, sans case de permission à tenir à jour. |
| Formations | « supports de formation » parmi les productions | formations structurées : modules → séquences, tests de séquence, de module et test final, certificat de réussite vérifiable en ligne | demande du porteur de projet. Ordre retenu : formation → modules → séquences, celui de l'ingénierie pédagogique. Le certificat est une page imprimable (PDF par le navigateur) plutôt qu'un PDF généré : pas de dépendance lourde, et l'adresse de vérification fait foi. |
| Vidéos des séquences et des webinaires | non précisé | liens, pas de lecteur intégré | un lecteur YouTube pèse plus que la limite de 500 Ko par page (§7.5). |
| Menu « Recherche » | projets dans le menu Recherche | « Projets en cours » en lien direct avec icône dans la barre de menus ; menus complets à partir de 1 280 px, bouton « Menu » en dessous | demande du porteur de projet ; les libellés français ne tiennent pas sur une ligne plus étroite. |
| Doctorant et indicateurs | colonne doctorant : L sur le tableau de bord | pas d'accès aux indicateurs | demande du porteur de projet. |
| Équipe dans l'espace | pages « Gérer » réservées aux éditeurs et aux administrateurs | doctorants, chercheurs et responsables d'axe voient tous les contenus de l'équipe (publications, jeux de données, modèles, projets, formations, webinaires, actualités, profils), en ajoutent selon la matrice (C), modifient les leurs (M : créés par eux, ou dont ils sont auteurs, porteurs, formateurs, intervenants) ; sans P, ils enregistrent en brouillon ou soumettent à relecture. Le responsable d'axe valide (V), et modifie les profils, dans son axe seulement ; il ne peut pas en faire sortir un contenu. Supprimer reste à l'administrateur ; inscriptions et certificats (données personnelles) restent à l'éditeur et à l'administrateur | demande du porteur de projet : le doctorant fait partie de l'équipe, ce n'est pas un visiteur. La matrice §3.2 est appliquée telle quelle, lettre par lettre ; M est lu « ses contenus » pour les contributeurs, « tous » pour l'éditeur. |
| Contenus de la vitrine | textes des gabarits | accroche, appel, coordonnées, objectifs, cartes de l'accueil, standards et étapes de partenariat modifiables dans l'espace | demande du porteur de projet : le back-office agit sur tout ce que montre le site public. |

## Valeurs provisoires

La palette (vert `#0f5c4a`, ocre `#b45309`), les polices (Inter, Space Grotesk) et le favicon sont provisoires, en attendant la charte graphique du lot 0.
