# apps.news

Actualités et appels (module M8).

- `NewsItem` : actualité, événement, ou appel (à candidatures, à communications, à projets). Statut brouillon, en attente de relecture ou publié ; un contenu publié n'apparaît qu'à partir de sa date de publication, ce qui permet de le préparer à l'avance. Un appel a une date limite et se ferme seul le lendemain.
- `/{langue}/news/` : liste filtrable (actualités et événements, ou appels) et recherche, avec HTMX ; les appels ouverts sont mis en avant en tête de la première page.
- `/{langue}/news/<slug>/` : contenu en Markdown, date limite, lien vers l'appel ou l'événement.

La lettre d'information viendra plus tard.
