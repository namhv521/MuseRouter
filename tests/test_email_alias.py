import re


def test_local_alias(client, settings, admin, auth):
    path = "/admin/email-alias"
    assert client.post(path, headers=auth).status_code == 401
    assert client.post(path, headers=admin).status_code == 400
    settings.alias_domain = "example.org"
    emails = {client.post(path, headers=admin).json()["email"] for _ in range(100)}
    assert len(emails) == 100
    assert all(re.fullmatch(r"[a-hj-km-np-z][a-hj-km-np-z2-9]{14}@example[.]org", s) for s in emails)
