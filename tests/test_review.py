from tests.test_admin_links import add_link, ids


def review(admin, link_id, decision):
    return admin.post(f"/api/admin/links/{link_id}/review", json={"review": decision})


def counts(client, **params):
    return client.get("/api/links/review-counts", params=params).json()


def test_new_links_are_pending(user, admin):
    add_link(user, "alpha")
    [link] = admin.get("/api/links").json()
    assert (link["review"], link["reviewed_at"]) == ("pending", None)


def test_accept_reject_and_back_to_pending(user, admin):
    link_id = add_link(user, "alpha")
    r = review(admin, link_id, "accepted")
    assert r.status_code == 200 and r.json()["review"] == "accepted" and r.json()["reviewed_at"].endswith("Z")
    assert review(admin, link_id, "rejected").json()["review"] == "rejected"
    r = review(admin, link_id, "pending")
    assert (r.json()["review"], r.json()["reviewed_at"]) == ("pending", None)
    assert review(admin, link_id, "maybe").status_code == 422


def test_counts(user, other_user, admin):
    a = add_link(user, "alpha")
    b = add_link(other_user, "beta")
    assert counts(admin) == {"pending": 2, "accepted": 0, "rejected": 0}
    review(admin, a, "accepted")
    assert counts(admin) == {"pending": 1, "accepted": 1, "rejected": 0}
    review(admin, b, "rejected")
    assert counts(admin) == {"pending": 0, "accepted": 1, "rejected": 1}


def test_counts_follow_the_other_filters(user, other_user, admin):
    a = add_link(user, "alpha")
    add_link(other_user, "beta")
    review(admin, a, "accepted")
    submitter = admin.get("/api/links").json()[1]["register_account"]["id"]  # newest first: alpha is second
    assert counts(admin, submitter_id=submitter) == {"pending": 0, "accepted": 1, "rejected": 0}
    assert counts(admin, q="beta") == {"pending": 1, "accepted": 0, "rejected": 0}
    admin.delete(f"/api/admin/links/{a}")
    assert counts(admin) == {"pending": 1, "accepted": 0, "rejected": 0}  # deleted links are left out by default
    assert counts(admin, deletion="all") == {"pending": 1, "accepted": 1, "rejected": 0}


def test_filter_by_review(user, admin):
    a = add_link(user, "alpha")
    b = add_link(user, "beta")
    review(admin, a, "accepted")
    assert ids(admin, review="accepted") == [a]
    assert ids(admin, review="pending") == [b]
    assert ids(admin, review="rejected") == []
    assert set(ids(admin)) == {a, b}


def test_review_is_admin_only(client, user, admin):
    link_id = add_link(user, "alpha")
    assert review(client, link_id, "accepted").status_code == 401
    assert review(user, link_id, "accepted").status_code == 403
    assert user.get("/api/links/review-counts").status_code == 403
    assert user.get("/api/links", params={"review": "accepted"}).status_code == 403
    [own] = user.get("/api/links").json()
    assert "review" not in own and "reviewed_at" not in own  # users don't see review decisions


def test_deleted_or_missing_links_cannot_be_reviewed(user, admin):
    link_id = add_link(user, "alpha")
    admin.delete(f"/api/admin/links/{link_id}")
    assert review(admin, link_id, "accepted").status_code == 404
    assert review(admin, 999999, "accepted").status_code == 404


def test_page_shows_counts_to_admins_only(user, admin):
    page = admin.get("/").text
    assert 'id="review-counts"' in page and 'name="review"' in page and ">Review</th>" in page
    page = user.get("/").text
    assert 'id="review-counts"' not in page and 'name="review"' not in page and ">Review</th>" not in page
