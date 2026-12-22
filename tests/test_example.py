"""The example feed behaves as a normal Flask app and as a fragment client."""

from __future__ import annotations

from conftest import csrf_token, load_example


def _client():
    module = load_example()
    app = module.create_app({"TESTING": True})
    return app.test_client()


def test_home_full_page_and_fragment_slice():
    client = _client()
    full = client.get("/")
    assert full.status_code == 200
    html = full.get_data(as_text=True)
    assert html.count('class="meme-card"') == 5
    assert "Load more" in html
    assert "fx.min.js" in html or "fx.js" in html
    assert 'name="csrf-token"' in html

    part = client.get("/", headers={"X-FX-Request": "true", "X-FX-Current-URL": "/"})
    body = part.get_data(as_text=True)
    assert "<title>" not in body
    assert body.count('class="meme-card"') == 5
    assert 'data-fx-trigger="revealed"' in body

    more = client.get(
        "/?last_id=8",
        headers={"X-FX-Request": "true", "X-FX-Current-URL": "/"},
    )
    more_body = more.get_data(as_text=True)
    assert 'data-id="8"' not in more_body
    assert 'data-id="7"' in more_body
    assert 'data-id="4"' in more_body


def test_bad_cursor_renders_message_fragment():
    client = _client()
    response = client.get("/?last_id=nope", headers={"X-FX-Request": "true"})
    assert response.status_code == 400
    assert response.headers["X-FX-Retarget"] == "#messages-container"
    assert b"Bad Request" in response.data


def test_like_requires_login_then_toggles_and_rejects_missing_csrf():
    client = _client()
    home = client.get("/")
    token = csrf_token(home.get_data(as_text=True))
    headers = {
        "X-FX-Request": "true",
        "X-FX-Current-URL": "/",
        "X-CSRFToken": token,
    }
    denied = client.post("/like", data={"id": "12"}, headers=headers)
    assert denied.status_code == 401
    assert denied.headers["X-FX-Redirect"].startswith("/login")
    assert "next=" in denied.headers["X-FX-Redirect"]

    login = client.get(denied.headers["X-FX-Redirect"])
    assert b"Please log in to start liking memes!" in login.data
    login_token = csrf_token(login.get_data(as_text=True))
    signed_in = client.post(
        "/login",
        data={"name": "Ada", "csrf_token": login_token, "next": "/"},
    )
    assert signed_in.status_code == 302

    missing_token = client.post("/like", data={"id": "12"}, headers={"X-FX-Request": "true"})
    assert missing_token.status_code == 400

    liked = client.post("/like", data={"id": "12"}, headers=headers)
    assert liked.status_code == 200
    text = liked.get_data(as_text=True)
    assert "9 likes" in text
    assert 'data-fx-oob="inner:#total-likes"' in text
    assert ">1</template>" in text
    assert "meme:liked" in liked.headers["X-FX-Trigger"]

    again = client.post("/like", data={"id": "12"}, headers=headers)
    assert "8 likes" in again.get_data(as_text=True)
    assert ">0</template>" in again.get_data(as_text=True)


def test_missing_meme_and_plain_post_redirect():
    client = _client()
    token = csrf_token(client.get("/").get_data(as_text=True))
    client.post("/login", data={"name": "Ada", "csrf_token": token, "next": "/"})
    headers = {"X-FX-Request": "true", "X-FX-Current-URL": "/", "X-CSRFToken": token}
    missing = client.post("/like", data={"id": "99999"}, headers=headers)
    assert missing.status_code == 404
    assert b"Unable to locate meme" in missing.data
    assert missing.get_data(as_text=True).count("Unable to locate meme") == 1

    browser = client.post(
        "/like",
        data={"id": "11", "csrf_token": token},
        headers={"Referer": "http://localhost/"},
    )
    assert browser.status_code == 302
    assert browser.headers["Location"].endswith("/")


def test_search_fragment_filters():
    client = _client()
    response = client.get(
        "/search?q=cat",
        headers={"X-FX-Request": "true", "X-FX-Current-URL": "/search?q=cat"},
    )
    body = response.get_data(as_text=True)
    assert body.count('class="meme-card"') == 3
    assert "cat" in body.lower()
    assert "semicolon" not in body.lower()
