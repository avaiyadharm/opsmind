from backend.tests.helpers import auth, register_and_login


async def test_register_login_me(app_ctx):
    _, client = app_ctx
    tokens = await register_and_login(client)
    r = await client.get("/api/v1/auth/me", headers=auth(tokens))
    assert r.status_code == 200
    assert r.json()["role"] == "admin"
    assert "password_hash" not in r.text


async def test_duplicate_email_and_weak_password(app_ctx):
    _, client = app_ctx
    await register_and_login(client)
    r = await client.post("/api/v1/auth/register", json={"name": "X", "email": "admin@example.com", "password": "supersecret123",
                                                         "organization_name": "Other"})
    assert r.status_code == 409
    r = await client.post("/api/v1/auth/register", json={"name": "X", "email": "y@example.com", "password": "short"})
    assert r.status_code == 422


async def test_wrong_password_and_unauthorized(app_ctx):
    _, client = app_ctx
    await register_and_login(client)
    r = await client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "wrongpassword1"})
    assert r.status_code == 401
    assert (await client.get("/api/v1/servers")).status_code == 401
    assert (await client.get("/api/v1/servers", headers={"Authorization": "Bearer not-a-jwt"})).status_code == 401


async def test_refresh_rotation_and_reuse_detection(app_ctx):
    _, client = app_ctx
    tokens = await register_and_login(client)
    r1 = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r1.status_code == 200
    new = r1.json()
    assert new["refresh_token"] != tokens["refresh_token"]
    # replaying the old (rotated) token revokes the whole family
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})).status_code == 401
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": new["refresh_token"]})).status_code == 401


async def test_logout_revokes_refresh(app_ctx):
    _, client = app_ctx
    tokens = await register_and_login(client)
    assert (await client.post("/api/v1/auth/logout", json={"refresh_token": tokens["refresh_token"]})).status_code == 204
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})).status_code == 401


async def test_rbac_viewer_cannot_mutate(app_ctx):
    _, client = app_ctx
    admin = await register_and_login(client)
    r = await client.post("/api/v1/users", headers=auth(admin), json={"name": "V", "email": "viewer@example.com",
                                                                       "password": "viewerpass123", "role": "viewer"})
    assert r.status_code == 201
    viewer = (await client.post("/api/v1/auth/login", json={"email": "viewer@example.com", "password": "viewerpass123"})).json()
    assert (await client.get("/api/v1/servers", headers=auth(viewer))).status_code == 200
    r = await client.post("/api/v1/alert-rules", headers=auth(viewer), json={"name": "x", "metric": "cpu_usage",
                                                                              "condition": ">", "threshold": 90})
    assert r.status_code == 403
    assert (await client.get("/api/v1/audit-logs", headers=auth(viewer))).status_code == 403


async def test_security_headers_and_request_id(app_ctx):
    _, client = app_ctx
    r = await client.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-request-id"]
