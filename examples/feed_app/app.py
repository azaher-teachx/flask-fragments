"""Meme feed example: infinite scroll and a like toggle.

Run from a checkout after ``pip install -e ".[dev]"``::

    python examples/feed_app/app.py

Then open http://127.0.0.1:5000/
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, flash, redirect, render_template, request, session, url_for
from flask_wtf.csrf import CSRFProtect
from markupsafe import escape

from flask_fragments import Fragments, fx

_ROWS = (
    (12, "Cache invalidation cat", "ada", 8),
    (11, "One more semicolon", "lin", 5),
    (10, "Production on a Friday", "ada", 21),
    (9, "The cat reviews the PR", "moe", 13),
    (8, "Works on my machine", "lin", 34),
    (7, "Infinite scroll, finite patience", "ada", 3),
    (6, "Off-by-one museum", "moe", 11),
    (5, "Merge commit confessional", "lin", 2),
    (4, "The cat sat on the keyboard", "ada", 15),
    (3, "404 reasons to log in", "moe", 6),
    (2, "Rate limit haiku", "lin", 9),
    (1, "Ship the fragment", "ada", 4),
)
PAGE_SIZE = 5
_LOCK = threading.Lock()
_ROOT = Path(__file__).resolve().parent


def _seed() -> list[dict]:
    return [
        {"id": meme_id, "title": title, "author": author, "likes": likes}
        for meme_id, title, author, likes in _ROWS
    ]


def reset_memes(app: Flask) -> None:
    """Replace the in-memory catalog. Tests use this between cases."""

    app.extensions["feed_memes"] = _seed()


def _safe_next(value: str | None) -> str:
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return url_for("home")
    return value


def _return_path() -> str:
    hinted = request.headers.get("X-FX-Current-URL", "")
    if hinted.startswith("/") and not hinted.startswith("//") and "\\" not in hinted:
        return hinted
    parts = urlsplit(request.referrer or "")
    if parts.path.startswith("/") and (not parts.netloc or parts.netloc == request.host):
        if parts.query:
            return f"{parts.path}?{parts.query}"
        return parts.path
    return url_for("home")


def _fetch(cursor: int | None, limit: int, query: str | None) -> list[dict]:
    items = list(current_memes())
    if query:
        needle = query.casefold()
        items = [meme for meme in items if needle in meme["title"].casefold()]
    items.sort(key=lambda meme: meme["id"], reverse=True)
    if cursor is not None:
        items = [meme for meme in items if meme["id"] < cursor]
    return items[:limit]


def current_memes() -> list[dict]:
    from flask import current_app

    return current_app.extensions["feed_memes"]


def _present(memes: list[dict]) -> list[dict]:
    liked = set(session.get("likes") or [])
    return [{**meme, "liked": meme["id"] in liked} for meme in memes]


def _toggle(meme_id: int, liked_ids: set[int]) -> dict | None:
    with _LOCK:
        meme = next((item for item in current_memes() if item["id"] == meme_id), None)
        if meme is None:
            return None
        if meme_id in liked_ids:
            liked_ids.remove(meme_id)
            meme["likes"] = max(0, int(meme["likes"]) - 1)
            liked = False
        else:
            liked_ids.add(meme_id)
            meme["likes"] = int(meme["likes"]) + 1
            liked = True
        return {**meme, "liked": liked}


def create_app(config: dict | None = None) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(_ROOT / "templates"),
        static_folder=str(_ROOT / "static"),
    )
    app.config.update(
        SECRET_KEY="dev-only-change-me",
        FRAGMENTS_LOGIN_URL="/login",
        FRAGMENTS_ERROR_TARGET="#messages-container",
        FRAGMENTS_ERROR_TEMPLATE="partials/messages.html",
        FRAGMENTS_AUTO_FLASH=True,
        FRAGMENTS_CSRF_HEADER="X-CSRFToken",
    )
    if config:
        app.config.update(config)
    app.extensions["feed_memes"] = _seed()
    Fragments(app)
    CSRFProtect(app)

    @app.context_processor
    def inject_counts() -> dict:
        return {"user_like_count": len(session.get("likes") or [])}

    def feed(query: str | None):
        cursor = fx.cursor("last_id", parse=int)
        window = _fetch(cursor, PAGE_SIZE + 1, query)
        has_more = len(window) > PAGE_SIZE
        page = window[:PAGE_SIZE]
        next_id = page[-1]["id"] if has_more and page else None
        return fx.render(
            "feed.html",
            block="meme_page",
            memes=_present(page),
            next_id=next_id,
            q=query or "",
        )

    @app.get("/")
    def home():
        return feed(None)

    @app.get("/search")
    def search():
        return feed(request.args.get("q", "").strip())

    @app.post("/like")
    def like():
        if not session.get("user"):
            flash("Please log in to start liking memes!", "error")
            return fx.redirect(url_for("login", next=_safe_next(_return_path())), status=401)
        meme_id = request.form.get("id", type=int)
        liked_ids = set(session.get("likes") or [])
        updated = _toggle(meme_id, liked_ids) if meme_id is not None else None
        if updated is None:
            flash("Unable to locate meme, it may have been deleted.", "error")
            if not fx.is_fragment:
                return redirect(_return_path())
            return fx.error(404)
        session["likes"] = sorted(liked_ids)
        session.modified = True
        if not fx.is_fragment:
            return redirect(_return_path())
        return fx.response(
            fx.render_partial("partials/like_button.html", meme=updated),
            oob=[fx.oob("#total-likes", str(len(liked_ids)), swap="inner")],
            trigger={"meme:liked": {"id": updated["id"], "liked": updated["liked"]}},
        )

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            name = (request.form.get("name") or "").strip() or "Ada"
            session["user"] = name
            session.setdefault("likes", [])
            return redirect(_safe_next(request.form.get("next")))
        return render_template("login.html", next_url=_safe_next(request.args.get("next")))

    @app.post("/logout")
    def logout():
        session.pop("user", None)
        session.pop("likes", None)
        flash("Logged out.", "message")
        return redirect(url_for("home"))

    @app.get("/lab")
    def lab():
        return render_template("lab.html")

    @app.get("/lab/script")
    def lab_script():
        if fx.is_fragment:
            return fx.response(
                '<p id="safe">swapped</p><script>window.__fxScriptRan = true;</script>'
            )
        return redirect(url_for("lab"))

    @app.get("/lab/ping")
    def lab_ping():
        delay = request.args.get("delay", type=float) or 0.0
        if delay > 0:
            time.sleep(min(delay, 2.0))
        token = request.args.get("n", "0")
        if fx.is_fragment:
            return fx.response(f'<span class="ping">ping {escape(token)}</span>')
        return redirect(url_for("lab"))

    return app


if __name__ == "__main__":
    create_app().run(debug=True, port=5000)
