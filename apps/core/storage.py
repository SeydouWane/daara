"""Stockage des fichiers téléversés sur Vercel Blob.

Sur Vercel, le disque des fonctions est éphémère : logos, photos et leurs déclinaisons WebP
vont dans un magasin Blob public. Les adresses publiques se calculent sans appel réseau
(`https://<magasin>.public.blob.vercel-storage.com/<chemin>`), si bien qu'afficher une page
ne coûte aucune requête au magasin ; seuls l'enregistrement, la lecture et la suppression
d'un fichier en font une.

API REST suivie : celle du SDK officiel @vercel/blob (PUT /?pathname=…, GET /?url=…,
POST /delete).
"""

import json
import mimetypes
import os
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible

API_URL = "https://vercel.com/api/blob"
API_VERSION = "13"
TIMEOUT = 30
# Un an de cache : un fichier remplacé garde le même nom seulement pour les déclinaisons,
# régénérées à l'identique.
CACHE_MAX_AGE = 60 * 60 * 24 * 365

# Absents de la table de Python 3.12 quand le système n'a pas de /etc/mime.types : sans eux,
# les déclinaisons WebP partiraient en application/octet-stream.
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/avif", ".avif")
mimetypes.add_type("image/svg+xml", ".svg")


@deconstructible
class VercelBlobStorage(Storage):
    def __init__(self, token=None):
        self.token = token or os.environ.get("BLOB_READ_WRITE_TOKEN", "")
        if not self.token:
            raise ImproperlyConfigured("BLOB_READ_WRITE_TOKEN est requis pour Vercel Blob.")
        # Jeton « vercel_blob_rw_<magasin>_<secret> » : le magasin donne le domaine public.
        parts = self.token.split("_")
        if len(parts) < 5:
            raise ImproperlyConfigured("BLOB_READ_WRITE_TOKEN n'a pas le format attendu.")
        self.store_id = parts[3]
        self.base_url = f"https://{self.store_id}.public.blob.vercel-storage.com/"

    # --- Appels à l'API

    def _request(self, path, method="GET", data=None, headers=None):
        request = Request(
            API_URL + path,
            data=data,
            method=method,
            headers={
                "authorization": f"Bearer {self.token}",
                "x-api-version": API_VERSION,
                **(headers or {}),
            },
        )
        with urlopen(request, timeout=TIMEOUT) as response:
            body = response.read()
        return json.loads(body) if body else {}

    def _head(self, name):
        try:
            return self._request("/?" + urlencode({"url": self.url(name)}))
        except HTTPError as error:
            if error.code == 404:
                return None
            raise

    # --- Interface Storage

    @staticmethod
    def _clean(name):
        return name.replace("\\", "/").lstrip("/")

    def _save(self, name, content):
        name = self._clean(name)
        content.seek(0)
        data = content.read()
        if isinstance(data, str):
            data = data.encode()
        content_type = (
            getattr(content, "content_type", None)
            or mimetypes.guess_type(name)[0]
            or "application/octet-stream"
        )
        self._request(
            "/?" + urlencode({"pathname": name}),
            method="PUT",
            data=data,
            headers={
                "x-vercel-blob-access": "public",
                "x-add-random-suffix": "0",
                "x-allow-overwrite": "1",
                "x-content-type": content_type,
                "x-cache-control-max-age": str(CACHE_MAX_AGE),
            },
        )
        return name

    def _open(self, name, mode="rb"):
        with urlopen(self.url(name), timeout=TIMEOUT) as response:
            return ContentFile(response.read(), name=name)

    def exists(self, name):
        return self._head(self._clean(name)) is not None

    def delete(self, name):
        if not name:
            return
        self._request(
            "/delete",
            method="POST",
            data=json.dumps({"urls": [self.url(name)]}).encode(),
            headers={"content-type": "application/json"},
        )

    def size(self, name):
        info = self._head(self._clean(name))
        if info is None:
            raise FileNotFoundError(name)
        return info["size"]

    def url(self, name):
        return self.base_url + quote(self._clean(name))
