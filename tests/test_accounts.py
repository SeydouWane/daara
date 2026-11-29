import io
import json
import re
from unittest import mock

import pytest
from django.core.files.base import ContentFile
from django.core.management import CommandError, call_command

from apps.core.storage import VercelBlobStorage
from apps.members.models import Member, Role, User

pytestmark = pytest.mark.django_db

EMAILS = ["papa@example.org", "abdou@example.org"]


def invite(*args):
    out = io.StringIO()
    call_command("invite", *args, "--base-url", "https://daara.example", stdout=out)
    return out.getvalue()


def links(output):
    return re.findall(r"https://daara\.example(\S+)", output)


def test_invite_creates_administrators_without_a_password():
    output = invite(*EMAILS, "--role", "admin")
    for email in EMAILS:
        user = User.objects.get(email=email)
        assert user.username == email
        assert not user.has_usable_password()
        assert list(user.role_assignments.values_list("role", flat=True)) == [Role.ADMIN]
    assert len(links(output)) == 2
    assert all(path.startswith("/fr/account/password/set/") for path in links(output))


def test_invite_is_idempotent_and_spares_existing_passwords():
    invite(EMAILS[0], "--role", "admin")
    user = User.objects.get(email=EMAILS[0])
    user.set_password("un-mot-de-passe-solide")
    user.save()
    output = invite(EMAILS[0].upper(), "--role", "admin", "--role", "editor")
    assert User.objects.count() == 1
    assert set(user.role_assignments.values_list("role", flat=True)) == {Role.ADMIN, Role.EDITOR}
    assert links(output) == []
    assert links(invite(EMAILS[0], "--new-link"))


def test_invite_gives_the_address_to_a_public_profile_account():
    account = User.objects.create(username="ousmane-sall")
    account.set_unusable_password()
    account.save()
    Member.objects.create(user=account, slug="ousmane-sall")
    output = invite(EMAILS[0], "--role", "admin", "--member", "ousmane-sall")
    account.refresh_from_db()
    assert (account.username, account.email) == (EMAILS[0], EMAILS[0])
    assert account.role_assignments.get().role == Role.ADMIN
    assert User.objects.count() == 1
    assert len(links(output)) == 1
    with pytest.raises(CommandError):
        invite(*EMAILS, "--member", "ousmane-sall")
    User.objects.create(username="autre", email=EMAILS[1])
    with pytest.raises(CommandError):
        invite(EMAILS[1], "--member", "ousmane-sall")


def test_invitation_link_sets_the_password_and_signs_in(client):
    path = links(invite(EMAILS[0], "--role", "admin"))[0]
    form_url = client.get(path)["Location"]  # Django retire le jeton de l'adresse
    page = client.get(form_url)
    assert page.status_code == 200
    assert EMAILS[0] in page.content.decode()
    password = "daara-un-mot-de-passe-solide"
    response = client.post(form_url, {"new_password1": password, "new_password2": password})
    assert response.status_code == 302
    assert response["Location"] == "/fr/dashboard/"
    assert client.get("/fr/dashboard/").status_code == 200
    assert User.objects.get(email=EMAILS[0]).check_password(password)
    # Le lien ne sert qu'une fois.
    client.logout()
    assert not client.get(path, follow=True).context["validlink"]


def test_member_changes_their_password(client, make_user):
    user = make_user("awa", Role.PHD_STUDENT)
    client.force_login(user)
    assert client.get("/en/dashboard/password/").status_code == 200
    new = "daara-nouveau-mot-de-passe"
    response = client.post(
        "/en/dashboard/password/",
        {"old_password": "motdepasse-test", "new_password1": new, "new_password2": new},
    )
    assert response.status_code == 302
    user.refresh_from_db()
    assert user.check_password(new)
    # La session reste ouverte après le changement.
    assert client.get("/en/dashboard/").status_code == 200


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


TOKEN = "vercel_blob_rw_AbCdStore123_secret"


def test_blob_storage_urls_need_no_request():
    storage = VercelBlobStorage(token=TOKEN)
    with mock.patch("apps.core.storage.urlopen") as urlopen:
        url = storage.url("members/photo été.jpg")
    urlopen.assert_not_called()
    assert (
        url
        == "https://AbCdStore123.public.blob.vercel-storage.com/members/photo%20%C3%A9t%C3%A9.jpg"
    )


def test_blob_storage_saves_with_a_stable_name():
    storage = VercelBlobStorage(token=TOKEN)
    calls = []

    def fake_urlopen(request, timeout):
        calls.append(request)
        if request.get_method() == "GET":  # exists() : le fichier n'existe pas encore
            from urllib.error import HTTPError

            raise HTTPError(request.full_url, 404, "Not found", {}, None)
        return FakeResponse(json.dumps({"url": "https://…"}).encode())

    with mock.patch("apps.core.storage.urlopen", fake_urlopen):
        name = storage.save("institutions/logo.png", ContentFile(b"PNG", name="logo.png"))
    assert name == "institutions/logo.png"
    put = calls[-1]
    assert put.get_method() == "PUT"
    assert put.full_url == "https://vercel.com/api/blob/?pathname=institutions%2Flogo.png"
    assert put.headers["Authorization"] == f"Bearer {TOKEN}"
    assert put.headers["X-add-random-suffix"] == "0"
    assert put.headers["X-content-type"] == "image/png"
    assert put.data == b"PNG"


def test_blob_storage_sends_the_webp_type():
    storage = VercelBlobStorage(token=TOKEN)
    with mock.patch("apps.core.storage.urlopen", return_value=FakeResponse(b"{}")) as urlopen:
        storage._save("renditions/members/photo-384w.webp", ContentFile(b"RIFF"))
    assert urlopen.call_args.args[0].headers["X-content-type"] == "image/webp"
