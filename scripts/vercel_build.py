"""Construction sur Vercel, lancée après l'installation des dépendances Python.

1. Ressources front-end (Tailwind, HTMX, polices) dans static/dist, comme l'étape « assets »
   du Dockerfile.
2. Traductions .po → .mo avec polib : l'image de build de Vercel n'a pas GNU gettext.
3. collectstatic, pour que le manifeste des fichiers statiques contienne static/dist quel que
   soit le moment où Vercel lance sa propre collecte.
4. En production seulement, migrations de la base. Les aperçus (branches) partagent la même
   base : ils ne migrent jamais, une branche ne peut donc pas modifier le schéma de la
   production. Connexion directe à Neon, sans le pooler.
"""

import os
import subprocess
import sys
from pathlib import Path

import polib

ROOT = Path(__file__).resolve().parent.parent


def run(*command, env=None):
    print("$", " ".join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True, env=env)


def compile_messages():
    for po_path in sorted((ROOT / "locale").glob("*/LC_MESSAGES/*.po")):
        polib.pofile(str(po_path)).save_as_mofile(str(po_path.with_suffix(".mo")))
        print(f"traductions : {po_path.relative_to(ROOT)} compilé", flush=True)


def main():
    run("npm", "ci", "--no-audit", "--no-fund")
    run("npm", "run", "build")
    compile_messages()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")
    os.environ.setdefault("SECRET_KEY", "build-only")
    run(sys.executable, "manage.py", "collectstatic", "--noinput")
    if os.environ.get("VERCEL_ENV") == "production":
        direct = os.environ.get("DATABASE_URL_UNPOOLED") or os.environ["DATABASE_URL"]
        run(
            sys.executable,
            "manage.py",
            "migrate",
            "--noinput",
            env={**os.environ, "DATABASE_URL": direct},
        )


if __name__ == "__main__":
    main()
