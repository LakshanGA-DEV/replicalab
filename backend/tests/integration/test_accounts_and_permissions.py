"""Authentication, roles and isolation, checked over HTTP."""

import pytest
from fastapi.testclient import TestClient

from replicalab.core.config import get_settings
from tests.conftest import HEADERS, PASSWORD


def test_register_login_logout(app, new_user):
    c = new_user(email="Mira@Example.org")
    assert c.user["email"] == "mira@example.org"
    c.ok("GET", "/me")
    c.ok("POST", "/auth/logout", 204)
    c.ok("GET", "/me", 401)
    c.ok(
        "POST", "/auth/login", 401, json={"email": "mira@example.org", "password": "wrong-password"}
    )
    r = c.post("/api/v1/auth/login", json={"email": "mira@example.org", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert PASSWORD not in r.text and "hash" not in r.text


def test_same_answer_for_unknown_and_wrong_password(client):
    a = client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.org", "password": "x"}
    ).json()
    b = client.post(
        "/api/v1/auth/login", json={"email": client.user["email"], "password": "x"}
    ).json()
    assert a["error"]["message"] == b["error"]["message"]


def test_weak_input(client):
    for body in (
        {"email": "bad", "name": "A", "password": PASSWORD},
        {"email": "a@b.org", "name": "A", "password": "short"},
    ):
        client.ok("POST", "/auth/register", 422, json=body)
    client.ok(
        "POST",
        "/auth/register",
        409,
        json={"email": client.user["email"], "name": "A", "password": PASSWORD},
    )


def test_password_change_signs_out_other_devices(app, client):
    other = TestClient(app, headers=HEADERS)
    other.post("/api/v1/auth/login", json={"email": client.user["email"], "password": PASSWORD})
    assert other.get("/api/v1/me").status_code == 200
    client.ok(
        "POST",
        "/me/password",
        403,
        json={"current_password": "nope", "new_password": "another-long-one"},
    )
    client.ok(
        "POST",
        "/me/password",
        json={"current_password": PASSWORD, "new_password": "another-long-one"},
    )
    assert other.get("/api/v1/me").status_code == 401
    client.ok("GET", "/me")


def test_login_attempts_are_limited(client, monkeypatch):
    monkeypatch.setitem(get_settings().__dict__, "auth_rate_limit_per_minute", 3)
    codes = [
        client.post(
            "/api/v1/auth/login", json={"email": "v@example.org", "password": "x"}
        ).status_code
        for _ in range(5)
    ]
    assert codes == [401, 401, 401, 429, 429]


def test_cross_site_requests_are_refused(app, client):
    cookies = dict(client.cookies)
    plain = TestClient(app, cookies=cookies)
    assert plain.post("/api/v1/projects", json={"name": "x"}).status_code == 403
    evil = plain.post(
        "/api/v1/projects", json={"name": "x"}, headers=HEADERS | {"Origin": "https://evil.example"}
    )
    assert evil.status_code == 403
    good = plain.post(
        "/api/v1/projects",
        json={"name": "x"},
        headers=HEADERS | {"Origin": "http://localhost:3000"},
    )
    assert good.status_code == 201


def test_every_project_route_hides_other_peoples_projects(app, lab, new_user):
    """Walks the API description, so a new route cannot be forgotten."""
    lab.paper()
    stranger, anonymous = new_user("Stranger"), TestClient(app, headers=HEADERS)
    paths = app.openapi()["paths"]
    checked = 0
    for path, methods in paths.items():
        if "{project_id}" not in path:
            continue
        url = path.replace("{project_id}", lab.id)
        for name in ("kind", "answer"):
            url = url.replace("{" + name + "}", "html")
        while "{" in url:
            url = url[: url.index("{")] + "0" * 32 + url[url.index("}") + 1 :]
        for method in methods:
            query = {"confirm": "Pump study", "path": "x", "run_id": "0"}
            assert (
                anonymous.request(method.upper(), url, params=query, json={}).status_code == 401
            ), (method, path)
            r = stranger.request(method.upper(), url, params=query, json=_body(path), files=None)
            if "/upload" in path:
                r = stranger.request(
                    method.upper(), url, files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}
                )
            assert r.status_code == 404, (method, path, r.status_code, r.text[:200])
            checked += 1
    assert checked > 45


def _body(path):
    zero = "0" * 32
    table = {
        "reference": {"reference": "10.1000/xyz"}, "revise": {"base_id": zero}, "import": {"provider": "url", "reference": "https://a.org/x.csv"},
        "target": {"target": "y"}, "github": {"url": "https://github.com/a/b"}, "draft": {"dataset_version_id": zero},
        "experiments": {"config": {}, "dataset_version_id": zero}, "approve": {"protocol_id": zero}, "compare": {"experiment_ids": [zero, "1" * 32]},
        "protocols": {"definition": {}}, "reports": {"verification_id": zero}, "invitations": {"email": "a@b.org", "role": "VIEWER"},
        "{user_id}": {"role": "VIEWER"}, "comments": {"subject_type": "project", "subject_id": zero, "body": "x"},
        "reviews": {"reviewer_id": zero, "subject_type": "experiment", "subject_id": zero}, "{review_id}": {"decision": "APPROVED"},
        "{project_id}": {"name": "x"}, "adopt": {"keys": ["seeds"]},
        "runs": {"metrics": [{"metric": "accuracy", "published_metric": "accuracy", "published_value": 0.9, "tolerance": 0.1}]},
    }  # fmt: skip
    return table.get(path.rsplit("/", 1)[-1], {})


def share(owner, lab, person, role):
    lab.ok("POST", "/invitations", 201, json={"email": person.user["email"], "role": role})
    i = person.ok("GET", "/invitations")[0]
    person.ok("POST", f"/invitations/{i['id']}/accept")


@pytest.mark.parametrize(("role", "allowed"), [
    ("VIEWER", {"view"}), ("REVIEWER", {"view", "comment"}), ("RESEARCHER", {"view", "comment", "edit"}),
    ("ADMINISTRATOR", {"view", "comment", "edit", "manage"})])  # fmt: skip
def test_roles(lab, new_user, role, allowed):
    person = new_user("Person")
    share(lab.c, lab, person, role)
    attempts = {
        "view": ("GET", "/overview", {}),
        "comment": (
            "POST",
            "/comments",
            {"json": {"subject_type": "project", "subject_id": lab.id, "body": "Hi"}},
        ),
        "edit": ("POST", "/methodologies", {}),
        "manage": ("PATCH", "", {"json": {"domain": "X"}}),
        "delete": ("DELETE", "", {"params": {"confirm": "Pump study"}}),
    }
    for name, (method, path, kw) in attempts.items():
        code = person.request(method, f"/api/v1{lab.root}{path}", **kw).status_code
        assert (code < 300) if name in allowed else code == 403, (role, name, code)


def test_nobody_can_raise_their_own_or_anyone_elses_role_above_theirs(lab, new_user):
    admin, viewer = new_user("Admin"), new_user("Viewer")
    share(lab.c, lab, admin, "ADMINISTRATOR")
    share(lab.c, lab, viewer, "VIEWER")
    me, owner = admin.user["id"], lab.c.user["id"]
    admin.ok("PATCH", f"{lab.root}/members/{me}", 403, json={"role": "OWNER"})
    admin.ok("PATCH", f"{lab.root}/members/{owner}", 403, json={"role": "VIEWER"})
    admin.ok("DELETE", f"{lab.root}/members/{owner}", 403)
    viewer.ok("PATCH", f"{lab.root}/members/{viewer.user['id']}", 403, json={"role": "RESEARCHER"})
    admin.ok(
        "POST", f"{lab.root}/invitations", 403, json={"email": "x@example.org", "role": "OWNER"}
    )
    admin.ok("PATCH", f"{lab.root}/members/{viewer.user['id']}", json={"role": "RESEARCHER"})


def test_the_last_owner_stays(lab):
    me = lab.c.user["id"]
    lab.ok("DELETE", f"/members/{me}", 409)
    lab.ok("PATCH", f"/members/{me}", 409, json={"role": "VIEWER"})


def test_removed_members_lose_access_at_once(lab, new_user):
    p = new_user("Person")
    share(lab.c, lab, p, "RESEARCHER")
    p.ok("GET", lab.root)
    lab.ok("DELETE", f"/members/{p.user['id']}", 204)
    p.ok("GET", lab.root, 404)


def test_invitations_belong_to_their_address(lab, new_user):
    lab.ok("POST", "/invitations", 201, json={"email": "guest@example.org", "role": "VIEWER"})
    i = lab.ok("GET", "/invitations")[0]
    new_user("Other").ok("POST", f"/invitations/{i['id']}/accept", 404)
    guest = new_user("Guest", "guest@example.org")
    guest.ok("POST", f"/invitations/{i['id']}/decline")
    guest.ok("GET", lab.root, 404)


def test_closed_registration_admits_only_invited_people(lab, new_user, app, monkeypatch):
    monkeypatch.setitem(get_settings().__dict__, "registration_open", False)
    lab.ok("POST", "/invitations", 201, json={"email": "guest@example.org", "role": "VIEWER"})
    body = {"email": "stranger@example.org", "name": "Stranger", "password": PASSWORD}
    r = TestClient(app).post("/api/v1/auth/register", json=body, headers=HEADERS)
    assert r.status_code == 403 and "invitation" in r.json()["error"]["message"]
    assert new_user("Guest", "guest@example.org").user["email"] == "guest@example.org"


def test_organization_membership(client, new_user):
    org = client.ok("GET", "/me")["organizations"][0]["id"]
    person = new_user("Person")
    person.ok("GET", f"/organizations/{org}/members", 404)
    client.ok(
        "POST",
        f"/organizations/{org}/members",
        201,
        json={"email": person.user["email"], "role": "RESEARCHER"},
    )
    person.ok("PATCH", f"/organizations/{org}", 403, json={"name": "Mine"})
    person.ok("POST", "/projects", 201, json={"name": "In the shared lab", "organization_id": org})
    client.ok("DELETE", f"/organizations/{org}/members/{client.user['id']}", 409)


def test_files_reports_and_artifacts_of_another_project_are_not_served(lab, new_user):
    data = lab.ready()
    exp = lab.run(lab.experiment(data["id"]), lab.protocol())
    other = new_user("Other")
    mine = other.ok("POST", "/projects", 201, json={"name": "Mine"})["id"]
    artifact = exp["runs"][0]["artifacts"][0]["id"]
    v = lab.ok("GET", "/verifications")[0]["id"]
    report = lab.ok("POST", "/reports", 201, json={"verification_id": v})["id"]
    # A valid project of one's own must not open the door to someone else's records.
    for path in (
        f"/artifacts/{artifact}",
        f"/experiments/{exp['id']}",
        f"/verifications/{v}/manifest",
        f"/reports/{report}/pdf",
    ):
        other.ok("GET", f"/projects/{mine}{path}", 404)
        lab.ok("GET", path)
    other.ok(
        "POST", f"/projects/{mine}/experiments/draft", 409, json={"dataset_version_id": data["id"]}
    )


def test_delete_account(client, lab):
    body = {"email": client.user["email"], "password": PASSWORD}
    client.ok("DELETE", "/me", 403, json=body | {"password": "wrong"})
    client.ok("DELETE", "/me", 204, json=body)
    client.ok("GET", "/me", 401)
    client.ok("POST", "/auth/login", 401, json=body)


def test_errors_share_one_shape(client):
    for path, status in (("/projects/none", 404), ("/nothing", 404), ("/projects?limit=9999", 422)):
        body = client.ok("GET", path, status)
        assert (
            set(body["error"]) == {"code", "message", "details", "trace_id"}
            and body["error"]["trace_id"]
        )


def test_large_requests_and_headers(client):
    r = client.post(
        "/api/v1/projects",
        content=b"{" + b" " * (3 << 20),
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 413
    r = client.get("/api/v1/me")
    assert (
        r.headers["x-content-type-options"] == "nosniff"
        and "default-src 'none'" in r.headers["content-security-policy"]
    )
    assert (
        client.get("/api/v1/me", headers={"X-Request-Id": "trace-12345678"}).headers["x-request-id"]
        == "trace-12345678"
    )
