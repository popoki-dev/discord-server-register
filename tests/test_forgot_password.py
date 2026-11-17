from app.database import SessionLocal
from app.models import User
from app.ratelimit import LOGIN_FAILURES_PER_EMAIL
from tests.conftest import ADMIN, PASSWORD, _client, make_user

EMAIL = "user@example.com"
TEMP = "temporary-pass-1"
MINE = "my-own-new-password"


def forgot(c, email=EMAIL):
    return c.post("/api/auth/forgot-password", json={"email": email})


def sign_in(c, password, email=EMAIL):
    return c.post("/api/auth/login", json={"email": email, "password": password})


def user_id(email=EMAIL):
    with SessionLocal() as db:
        return db.query(User).filter_by(email=email).one().id


def reset(admin, password=TEMP, email=EMAIL):
    return admin.post(f"/api/admin/users/{user_id(email)}/password", json={"password": password})


def listed(admin, email=EMAIL):
    return next(u for u in admin.get("/api/admin/users").json() if u["email"] == email)


def test_request_is_flagged_for_admins(client, admin, user):
    r = forgot(client, " User@Example.com ")
    assert r.status_code == 200
    assert listed(admin)["reset_requested_at"] is not None
    assert user.get("/api/auth/me").status_code == 200  # a request alone changes nothing


def test_reply_does_not_reveal_whether_the_account_exists(client, user):
    assert forgot(client, "nobody@example.com").json() == forgot(client).json()


def test_requests_are_rate_limited(client):
    for _ in range(5):
        assert forgot(client, "nobody@example.com").status_code == 200
    assert forgot(client).status_code == 429


def test_reset_forces_a_new_password_at_next_sign_in(admin, user):
    forgot(user)
    r = reset(admin)
    assert r.status_code == 200
    assert r.json()["needs_setup"] is True and r.json()["reset_requested_at"] is None
    assert user.get("/api/auth/me").status_code == 401  # signed out everywhere

    with _client() as c:
        assert sign_in(c, PASSWORD).status_code == 401  # old password no longer works
        r = sign_in(c, TEMP)
        assert r.status_code == 200 and r.json()["needs_setup"] is True
        assert c.get("/api/links").status_code == 403  # nothing else until the password is replaced
        assert c.get("/setup").status_code == 200
        page = c.get("/setup").text
        assert "Choose a new password" in page and 'value="Uma User"' in page

        assert c.post("/api/auth/setup", json={"full_name": "Uma User", "password": TEMP}).status_code == 400
        r = c.post("/api/auth/setup", json={"full_name": "Uma User", "password": MINE})
        assert r.status_code == 200 and r.json()["needs_setup"] is False
        assert c.get("/api/links").status_code == 200
        assert c.post("/api/auth/setup", json={"full_name": "Uma User", "password": "another-one-1"}).status_code == 409

    with _client() as c:
        assert sign_in(c, TEMP).status_code == 401
        assert sign_in(c, MINE).json()["needs_setup"] is False


def test_reset_unlocks_a_locked_out_account(admin, user):
    with _client() as c:
        for _ in range(10):
            sign_in(c, "wrong-password")
        assert sign_in(c, PASSWORD).status_code == 429
        assert LOGIN_FAILURES_PER_EMAIL.retry_after(EMAIL)
        reset(admin)
        assert sign_in(c, TEMP).status_code == 200


def test_reset_rules(client, admin, user):
    assert client.post("/api/admin/users/1/password", json={"password": TEMP}).status_code == 401
    assert user.post(f"/api/admin/users/{user_id()}/password", json={"password": TEMP}).status_code == 403
    assert reset(admin, email=ADMIN["email"]).status_code == 400  # own password: use the account page
    assert admin.post("/api/admin/users/999999/password", json={"password": TEMP}).status_code == 404
    assert reset(admin, password="short").status_code == 422
    assert reset(admin, password="x" * 73).status_code == 422


def test_pending_and_rejected_accounts_are_not_flagged(client, admin):
    from app.models import UserStatus

    make_user("wait@example.com", status=UserStatus.pending)
    forgot(client, "wait@example.com")
    assert listed(admin, "wait@example.com")["reset_requested_at"] is None


def test_forgot_password_page(client, user):
    assert "Forgot password?" in client.get("/login").text
    assert client.get("/forgot-password").status_code == 200
    r = user.get("/forgot-password", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
