"""Server-side tests for the Flask extension and fragment protocol."""

from __future__ import annotations

import json

import pytest
from flask import flash, render_template, request
from flask_login import LoginManager, login_required
from flask_wtf.csrf import CSRFProtect
from werkzeug.exceptions import NotFound

from conftest import create_test_app, fragment_headers
from flask_fragments import Fragments, fx


def init_app(**config: object):
    app = create_test_app(**config)
    fragments = Fragments(app)

    @app.get("/")
    def home():
        cursor = fx.cursor("last_id", parse=int)
        memes = ["alpha", "beta", "gamma"]
        if cursor is not None:
            memes = memes[cursor:]
        return fx.render("page.html", block="meme_list", memes=memes, title="Home")

    @app.get("/partial")
    def partial():
        return fx.render("page.html", partial="partial.html", label="Hi")

    @app.get("/both")
    def both():
        return fx.render("page.html", block="meme_list", partial="partial.html", memes=["a"])

    @app.post("/like")
    def like():
        if request.form.get("missing"):
            flash("Unable to locate meme, it may have been deleted.", "error")
            return fx.error(404)
        if request.form.get("login"):
            flash("Please log in", "error")
            return fx.redirect("/login", status=401)
        return fx.response(
            "<button>9 likes</button>",
            oob=[fx.oob("#total-likes", "4", swap="inner")],
            trigger={"meme:liked": {"id": 3}},
            swap="replace",
        )

    @app.get("/headers")
    def headers():
        flag = "yes" if fx.is_fragment else "no"
        return fx.response(f"{fx.target}|{fx.trigger}|{fx.current_url}|{flag}")

    @app.get("/boom")
    def boom():
        raise RuntimeError("boom-secret")

    @app.get("/plain-404")
    def plain_404():
        raise NotFound()

    @app.get("/skip")
    @fragments.passthrough_errors
    def skip():
        raise NotFound()

    @app.get("/login/")
    def login_slash():
        return "login"

    @app.get("/decorated")
    @fragments.view("page.html", block="meme_list")
    def decorated():
        return {"memes": ["zeta"], "title": "Decorated"}

    @app.get("/flash")
    def flash_view():
        flash("Saved", "success")
        return fx.render("page.html", block="meme_list", memes=["alpha"], title="Home")

    @app.get("/flash-redirect")
    def flash_redirect():
        flash("Go log in", "error")
        return fx.redirect("/login", status=401)

    @app.get("/title")
    def title():
        return fx.response("ok", title="Hello\r\nX-Evil: 1", refresh=True, push_url="/memes")

    @app.get("/script")
    def script():
        return fx.response("<p>ok</p><script>bad()</script>")

    return app, fragments


def test_full_page_and_block_fragment():
    app, _fragments = init_app()
    client = app.test_client()
    full = client.get("/")
    assert full.status_code == 200
    assert b"<title>Home</title>" in full.data
    assert b"alpha" in full.data
    assert full.headers["Vary"].lower().count("x-fx-request") == 1

    part = client.get("/", headers=fragment_headers())
    assert part.status_code == 200
    assert b"<title>" not in part.data
    assert b"<p>alpha</p>" in part.data
    assert b"<p>gamma</p>" in part.data
    assert part.headers["Vary"].lower().count("x-fx-request") == 1


def test_cursor_and_bad_cursor():
    app, _fragments = init_app()
    client = app.test_client()
    page = client.get("/?last_id=1", headers=fragment_headers())
    assert b"alpha" not in page.data
    assert b"beta" in page.data
    blank = client.get("/?last_id=", headers=fragment_headers())
    assert b"alpha" in blank.data
    bad = client.get("/?last_id=nope", headers=fragment_headers())
    assert bad.status_code == 400
    assert bad.headers["X-FX-Retarget"] == "#messages-container"
    assert bad.headers["X-FX-Swap"] == "append"
    assert b"Bad Request" in bad.data
    assert b"<title>" not in bad.data


def test_partial_and_mutually_exclusive_modes():
    app, _fragments = init_app()
    client = app.test_client()
    part = client.get("/partial", headers=fragment_headers())
    assert b'<span class="partial">Hi</span>' in part.data
    assert b"<title>" not in part.data
    full = client.get("/partial")
    assert b"<title>" in full.data
    with pytest.raises(ValueError, match="either block or partial"):
        client.get("/both", headers=fragment_headers())


def test_response_headers_oob_and_injection():
    app, _fragments = init_app()
    client = app.test_client()
    liked = client.post("/like", headers=fragment_headers())
    body = liked.get_data(as_text=True)
    assert '<template data-fx-oob="inner:#total-likes">4</template>' in body
    assert liked.headers["X-FX-Swap"] == "replace"
    payload = json.loads(liked.headers["X-FX-Trigger"])
    assert payload["meme:liked"]["id"] == 3

    titled = client.get("/title", headers=fragment_headers())
    assert "\n" not in titled.headers["X-FX-Title"]
    assert "\r" not in titled.headers["X-FX-Title"]
    assert "X-Evil" not in titled.headers
    assert titled.headers["X-FX-Refresh"] == "true"
    assert titled.headers["X-FX-Push-URL"] == "/memes"
    assert b"<script>" in client.get("/script").data


def test_oob_template_cannot_break_out():
    app, _fragments = init_app()

    @app.get("/oob")
    def oob():
        return fx.response("ok", oob=[fx.oob("#t", "before</template><b>x</b>")])

    body = app.test_client().get("/oob").get_data(as_text=True)
    inner = body.split(">", 1)[1].rsplit("</template>", 1)[0]
    assert "</template" not in inner
    assert "\u200d" in inner


def test_redirects_and_unsafe_target():
    app, _fragments = init_app()

    @app.get("/away")
    def away():
        return fx.redirect("https://evil.example/phish")

    client = app.test_client()
    normal = client.post("/like", data={"login": "1"})
    assert normal.status_code == 302
    assert normal.headers["Location"].endswith("/login")
    assert "X-FX-Redirect" not in normal.headers

    fragment = client.post("/like", data={"login": "1"}, headers=fragment_headers())
    assert fragment.status_code == 401
    assert fragment.headers["X-FX-Redirect"] == "/login"
    assert "Location" not in fragment.headers

    refused = client.get("/away", headers=fragment_headers())
    assert refused.status_code == 400
    assert b"cross-origin" in refused.data


def test_flash_oob_is_consumed_and_skipped_on_redirect():
    app, _fragments = init_app()
    client = app.test_client()
    fragment = client.get("/flash", headers=fragment_headers())
    text = fragment.get_data(as_text=True)
    assert "data-fx-oob" in text
    assert "Saved" in text
    assert text.count("Saved") == 1
    follow = client.get("/")
    assert b"Saved" not in follow.data

    client.get("/flash-redirect", headers=fragment_headers())
    login = client.get("/")
    assert b"Go log in" in login.data


def test_auto_flash_can_be_disabled_and_custom_template():
    app, _fragments = init_app(FRAGMENTS_AUTO_FLASH=False)
    client = app.test_client()
    body = client.get("/flash", headers=fragment_headers()).get_data(as_text=True)
    assert "data-fx-oob" not in body

    custom, _fragments = init_app(FRAGMENTS_FLASH_TEMPLATE="flash_items.html")
    rendered = custom.test_client().get("/flash", headers=fragment_headers()).get_data(as_text=True)
    assert "custom-flash" in rendered
    assert "Saved" in rendered


def test_error_template_login_redirect_and_opt_out():
    app, _fragments = init_app()

    @app.get("/raw-401")
    def raw_401():
        from werkzeug.exceptions import Unauthorized

        raise Unauthorized()

    client = app.test_client()
    missing = client.get("/plain-404", headers=fragment_headers())
    assert missing.status_code == 404
    assert missing.headers["X-FX-Retarget"] == "#messages-container"
    assert b"Not Found" in missing.data

    full = client.get("/plain-404")
    assert b"<title>" in full.data or b"Not Found" in full.data
    assert "X-FX-Retarget" not in full.headers

    skipped = client.get("/skip", headers=fragment_headers())
    assert skipped.status_code == 404
    assert "X-FX-Retarget" not in skipped.headers
    assert b"flash-error" not in skipped.data

    denied = client.get(
        "/raw-401",
        headers=fragment_headers(**{"X-FX-Current-URL": "/memes?page=2"}),
    )
    assert denied.status_code == 401
    location = denied.headers["X-FX-Redirect"]
    assert location.startswith("/login?")
    assert "next=" in location
    assert "%2Fmemes" in location or "/memes" in location


def test_errors_disabled_and_unhandled_exception():
    app, _fragments = init_app(FRAGMENTS_HANDLE_ERRORS=False)
    client = app.test_client()
    raw = client.get("/plain-404", headers=fragment_headers())
    assert raw.status_code == 404
    assert "X-FX-Retarget" not in raw.headers

    app, _fragments = init_app()
    app.config.update(TESTING=False, PROPAGATE_EXCEPTIONS=False)
    broken = app.test_client().get("/boom", headers=fragment_headers())
    assert broken.status_code == 500
    assert b"boom-secret" not in broken.data
    assert b"internal error" in broken.data.lower() or b"Internal Server Error" in broken.data
    assert broken.headers["X-FX-Retarget"] == "#messages-container"


def test_slash_redirect_is_not_rewritten():
    app, _fragments = init_app()
    response = app.test_client().get("/login", headers=fragment_headers())
    assert response.status_code in {301, 308}
    assert "X-FX-Retarget" not in response.headers


def test_view_decorator_and_request_metadata():
    app, _fragments = init_app()
    client = app.test_client()
    full = client.get("/decorated")
    assert b"<title>Decorated</title>" in full.data
    part = client.get("/decorated", headers=fragment_headers())
    assert b"<p>zeta</p>" in part.data
    assert b"<title>" not in part.data

    meta = client.get(
        "/headers",
        headers=fragment_headers(**{"X-FX-Target": "#memes", "X-FX-Trigger": "like-button"}),
    )
    assert meta.get_data(as_text=True) == "#memes|like-button|/memes|yes"
    plain = client.get("/headers")
    assert plain.get_data(as_text=True).endswith("|no")


def test_fx_requires_request_context():
    with pytest.raises(RuntimeError):
        _ = fx.is_fragment


def test_unknown_swap_and_push_url():
    app, _fragments = init_app()

    @app.get("/bad-swap")
    def bad_swap():
        return fx.response("x", swap="sideways")

    @app.get("/bad-push")
    def bad_push():
        return fx.response("x", push_url="https://evil.example/next")

    client = app.test_client()
    with pytest.raises(ValueError, match="swap"):
        client.get("/bad-swap")
    with pytest.raises(ValueError, match="Push"):
        client.get("/bad-push")


def test_script_helper_nonce_debug_and_static():
    app, _fragments = init_app()
    client = app.test_client()

    @app.get("/tags")
    def tags():
        nonce = request.args.get("nonce")
        return render_template("page.html", memes=[], title="Tags", nonce=nonce)

    release = client.get("/tags")
    html = release.get_data(as_text=True)
    assert "fx.min.js" in html
    assert "v=0.1.0" in html
    script = client.get("/fx/fx.min.js")
    assert script.status_code == 200
    assert b"IntersectionObserver" in script.data
    readable = client.get("/fx/fx.js")
    assert readable.status_code == 200

    app.debug = True
    debug_html = client.get("/tags").get_data(as_text=True)
    assert "fx.js?" in debug_html or "fx.js&" in debug_html or 'fx.js"' in debug_html
    assert "fx.min.js" not in debug_html
    nonce_html = client.get("/tags?nonce=abc123").get_data(as_text=True)
    assert 'nonce="abc123"' in nonce_html


def test_csrf_meta_flask_wtf_and_fallback(monkeypatch):
    app = create_test_app(FRAGMENTS_ERROR_TEMPLATE=None)
    app.secret_key = "csrf-secret"
    Fragments(app)
    CSRFProtect(app)

    @app.get("/form")
    def form():
        return render_template("page.html", memes=[], title="Form")

    @app.post("/submit")
    def submit():
        return fx.response("submitted")

    client = app.test_client()
    page = client.get("/form")
    html = page.get_data(as_text=True)
    assert 'name="csrf-header" content="X-CSRFToken"' in html
    import re

    token = re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)
    missing = client.post("/submit", headers=fragment_headers())
    assert missing.status_code == 400
    accepted = client.post(
        "/submit",
        headers=fragment_headers(**{"X-CSRFToken": token}),
    )
    assert accepted.status_code == 200
    assert b"submitted" in accepted.data

    fallback = create_test_app(FRAGMENTS_CSRF_TOKEN="static-token", FRAGMENTS_CSRF_HEADER="X-Other")
    Fragments(fallback)

    def broken():
        def _inner():
            raise RuntimeError("no secret")

        return _inner

    monkeypatch.setattr("flask_fragments.extension._import_generate_csrf", broken)

    @fallback.get("/meta")
    def meta():
        return render_template("page.html", memes=[], title="Meta")

    body = fallback.test_client().get("/meta").get_data(as_text=True)
    assert "static-token" in body
    assert 'name="csrf-header" content="X-Other"' in body

    monkeypatch.setattr("flask_fragments.extension._import_generate_csrf", lambda: None)
    empty = create_test_app(FRAGMENTS_CSRF_TOKEN=None, FRAGMENTS_ERROR_TEMPLATE=None)
    Fragments(empty)

    @empty.get("/meta")
    def empty_meta():
        return render_template("page.html", memes=[], title="Meta")

    assert 'name="csrf-token"' not in empty.test_client().get("/meta").get_data(as_text=True)


def test_flask_login_unauthorized_handler():
    app = create_test_app()
    login_manager = LoginManager()
    login_manager.login_view = "login"
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(_user_id):
        return None

    @app.get("/login")
    def login():
        return "login page"

    @app.get("/secret")
    @login_required
    def secret():
        return "secret"

    Fragments(app)
    client = app.test_client()
    denied = client.get("/secret", headers=fragment_headers(**{"X-FX-Current-URL": "/memes"}))
    assert denied.status_code == 401
    assert denied.headers["X-FX-Redirect"].startswith("/login")
    assert "next=" in denied.headers["X-FX-Redirect"]
    assert "Location" not in denied.headers
    browser = client.get("/secret")
    assert browser.status_code == 302
    assert "/login" in browser.headers["Location"]


def test_existing_login_callback_is_kept():
    app = create_test_app(FRAGMENTS_LOGIN_URL=None, FRAGMENTS_ERROR_TEMPLATE=None)
    login_manager = LoginManager()
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(_user_id):
        return None

    login_manager.unauthorized_handler(lambda: ("custom", 401))

    @app.get("/secret")
    @login_required
    def secret():
        return "secret"

    Fragments(app)
    response = app.test_client().get("/secret", headers=fragment_headers())
    assert response.status_code == 401
    assert response.get_data(as_text=True) == "custom"
