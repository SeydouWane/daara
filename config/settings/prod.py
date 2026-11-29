from .base import *  # noqa: F403
from .base import ALLOWED_HOSTS, DATABASES, STORAGES, env

DEBUG = False

# Caddy (ou Vercel) termine le TLS et transmet le schéma d'origine (spec §9.3, §9.5).
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_REDIRECT_EXEMPT = [r"^healthz$"]
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=60 * 60 * 24 * 365)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# --- Vercel : les adresses du déploiement viennent de l'environnement, jamais du code.
if env.bool("VERCEL", default=False):
    vercel_hosts = [
        host
        for host in (
            env("VERCEL_PROJECT_PRODUCTION_URL", default=""),
            env("VERCEL_BRANCH_URL", default=""),
            env("VERCEL_URL", default=""),
        )
        if host
    ]
    ALLOWED_HOSTS = [*ALLOWED_HOSTS, *vercel_hosts]
    CSRF_TRUSTED_ORIGINS = [
        *CSRF_TRUSTED_ORIGINS,
        *(f"https://{host}" for host in vercel_hosts),
    ]
    # Neon passe par un pooler en mode transaction : pas de curseurs côté serveur, et des
    # connexions courtes, les instances pouvant être gelées entre deux requêtes.
    DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=0)
    DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True

# Fichiers téléversés sur Vercel Blob quand un magasin est relié au projet.
if env("BLOB_READ_WRITE_TOKEN", default=""):
    STORAGES = {**STORAGES, "default": {"BACKEND": "apps.core.storage.VercelBlobStorage"}}
