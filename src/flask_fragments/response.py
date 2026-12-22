"""Fragment responses, out-of-band updates, redirects, and error HTML."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from flask import (
    current_app,
    get_flashed_messages,
    has_request_context,
    make_response,
    redirect,
    render_template,
    request,
)
from markupsafe import escape
from werkzeug.wrappers import Response

SWAP_MODES = frozenset(
    {"replace", "inner", "append", "prepend", "before", "after", "remove", "none"}
)
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_TEMPLATE_CLOSE = re.compile(r"</template", re.IGNORECASE)
_CSS_CLASS = re.compile(r"[^A-Za-z0-9_-]+")


def ensure_vary(response: Response) -> None:
    """Record that the representation depends on ``X-FX-Request``."""

    existing = response.headers.get("Vary")
    if not existing:
        response.headers["Vary"] = "X-FX-Request"
        return
    parts = [part.strip().lower() for part in existing.split(",")]
    if "x-fx-request" not in parts:
        response.headers["Vary"] = f"{existing}, X-FX-Request"


def sanitize_header(value: str) -> str:
    """Drop characters that would split a header line."""

    return "".join(char for char in str(value) if char not in "\r\n\x00")


def check_swap(mode: str) -> str:
    if mode not in SWAP_MODES:
        raise ValueError(f"Unknown fx swap mode: {mode!r}")
    return mode


def is_safe_url(url: str) -> bool:
    """True when ``url`` is a same-origin http(s) URL or a relative path."""

    if not url or any(char in url for char in "\r\n\x00\\"):
        return False
    if url.startswith("//"):
        return False
    parts = urlsplit(url)
    if parts.scheme and parts.scheme not in {"http", "https"}:
        return False
    if not has_request_context():
        return not parts.netloc
    if parts.netloc and parts.netloc.lower() != request.host.lower():
        return False
    return True


def is_safe_path(value: str) -> bool:
    """True for an application path plus query, never a scheme or host."""

    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return False
    if any(char in value for char in "\r\n\x00"):
        return False
    parts = urlsplit(value)
    return not parts.scheme and not parts.netloc


def navigation_path() -> str:
    """Path to send the browser back to after a login redirect."""

    from flask_fragments.request import is_fragment_request

    if is_fragment_request():
        hinted = request.headers.get("X-FX-Current-URL", "")
        if is_safe_path(hinted):
            return hinted
    raw = request.full_path
    if raw.endswith("?") and not request.query_string:
        raw = raw[:-1]
    if is_safe_path(raw):
        return raw
    return "/"


def with_next(url: str, nxt: str) -> str:
    """Add ``next`` to ``url`` unless that query key is already present."""

    if not is_safe_path(nxt):
        nxt = "/"
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.setdefault("next", nxt)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def resolve_login_url() -> str | None:
    """Login URL from config, or from Flask-Login's ``login_view``."""

    configured = current_app.config.get("FRAGMENTS_LOGIN_URL")
    if callable(configured):
        configured = configured()
    if configured:
        return str(configured)
    login_manager = getattr(current_app, "login_manager", None)
    if login_manager is None:
        return None
    view = None
    blueprint_views = getattr(login_manager, "blueprint_login_views", {}) or {}
    if request.blueprint and request.blueprint in blueprint_views:
        view = blueprint_views[request.blueprint]
    else:
        view = getattr(login_manager, "login_view", None)
    if not view:
        return None
    if str(view).startswith("/"):
        return str(view)
    from flask import url_for

    return url_for(str(view))


def _guard_template_html(html: str) -> str:
    # A literal ``</template>`` inside the payload would close the OOB wrapper.
    return _TEMPLATE_CLOSE.sub("</\u200dtemplate", html)


@dataclass(frozen=True)
class OOBUpdate:
    """One out-of-band swap, serialized as ``<template data-fx-oob>``."""

    selector: str
    html: str
    swap: str = "inner"

    def render(self) -> str:
        mode = check_swap(self.swap)
        spec = escape(f"{mode}:{sanitize_header(self.selector)}")
        body = _guard_template_html(self.html)
        return f'<template data-fx-oob="{spec}">{body}</template>'


def _css_token(value: str) -> str:
    cleaned = _CSS_CLASS.sub("", value or "")
    return cleaned or "message"


def render_flash_html(messages: list[tuple[str, str]]) -> str:
    template = current_app.config.get("FRAGMENTS_FLASH_TEMPLATE")
    if template:
        return render_template(template, messages=messages)
    chunks: list[str] = []
    for category, message in messages:
        token = _css_token(str(category))
        chunks.append(
            f'<div class="fx-flash fx-flash-{token}" role="status">{escape(message)}</div>'
        )
    return "".join(chunks)


def _trigger_header(trigger: str | Mapping[str, Any]) -> str:
    if isinstance(trigger, str):
        return sanitize_header(trigger)
    return json.dumps(trigger, separators=(",", ":"), default=str)


def build_response(
    body: str = "",
    *,
    status: int = 200,
    oob: list[OOBUpdate | str] | None = None,
    swap: str | None = None,
    retarget: str | None = None,
    refresh: bool = False,
    trigger: str | Mapping[str, Any] | None = None,
    push_url: str | None = None,
    title: str | None = None,
    include_flash: bool = True,
) -> Response:
    """Build an HTML response, appending flash and OOB templates when needed."""

    from flask_fragments.request import is_fragment_request

    parts: list[str] = [body or ""]
    if oob:
        for item in oob:
            if isinstance(item, OOBUpdate):
                parts.append(item.render())
            else:
                parts.append(str(item))
    auto_flash = current_app.config.get("FRAGMENTS_AUTO_FLASH", True)
    # Flask caches flashes on the request after the first get_flashed_messages()
    # call. A template that already rendered them must not get a second copy.
    already_rendered = False
    if has_request_context():
        from flask.globals import request_ctx

        already_rendered = request_ctx.flashes is not None
    if include_flash and auto_flash and is_fragment_request() and not already_rendered:
        messages = get_flashed_messages(with_categories=True)
        if messages:
            target = current_app.config.get("FRAGMENTS_ERROR_TARGET") or "#messages-container"
            parts.append(
                OOBUpdate(str(target), render_flash_html(messages), swap="append").render()
            )
    response = make_response("".join(parts), status)
    if swap:
        response.headers["X-FX-Swap"] = check_swap(swap)
    if retarget:
        response.headers["X-FX-Retarget"] = sanitize_header(retarget)
    if refresh:
        response.headers["X-FX-Refresh"] = "true"
    if trigger is not None:
        response.headers["X-FX-Trigger"] = _trigger_header(trigger)
    if push_url:
        if not is_safe_url(push_url):
            raise ValueError("X-FX-Push-URL must be a same-origin URL")
        response.headers["X-FX-Push-URL"] = sanitize_header(push_url)
    if title:
        response.headers["X-FX-Title"] = sanitize_header(title)
    ensure_vary(response)
    return response


def build_redirect(url: str, status: int = 302) -> Response:
    """302 (or another 3xx) for normal requests; ``X-FX-Redirect`` for fragments.

    Fragment redirects use status 204 for ordinary 3xx codes so ``fetch`` does
    not follow them. ``status=401`` stays 401 and still carries
    ``X-FX-Redirect``, which is what a login wall needs. Non-fragment requests
    always receive a real redirect (default 302) so the browser navigates.
    """

    from flask_fragments.request import is_fragment_request

    if not is_safe_url(url):
        response = make_response("Refused cross-origin redirect", 400)
        ensure_vary(response)
        return response
    safe = sanitize_header(url)
    if is_fragment_request():
        code = 204 if status in REDIRECT_STATUSES else status
        response = make_response("", code)
        response.headers["X-FX-Redirect"] = safe
        ensure_vary(response)
        return response
    code = status if status in REDIRECT_STATUSES else 302
    response = redirect(safe, code=code)
    ensure_vary(response)
    return response


def render_error_fragment(
    status: int,
    *,
    exc: BaseException | None = None,
    message: str | None = None,
    **context: Any,
) -> Response:
    """Render the configured error template into the messages container."""

    from werkzeug.exceptions import HTTPException

    template = current_app.config.get("FRAGMENTS_ERROR_TEMPLATE")
    target = str(current_app.config.get("FRAGMENTS_ERROR_TARGET") or "#messages-container")
    swap = str(current_app.config.get("FRAGMENTS_ERROR_SWAP") or "append")
    name = "Error"
    description = message
    if isinstance(exc, HTTPException):
        name = exc.name or name
        if description is None:
            description = exc.description
    if status >= 500 and not current_app.debug and not isinstance(exc, HTTPException):
        description = "Something went wrong."
        name = "Internal Server Error"
    if not description:
        description = name
    if not template:
        response = make_response(str(description), status)
        ensure_vary(response)
        return response
    try:
        html = render_template(
            template,
            error=exc,
            code=status,
            message=description,
            name=name,
            **context,
        )
    except Exception:
        current_app.logger.exception("flask-fragments could not render %s", template)
        response = make_response("Error", status)
        ensure_vary(response)
        return response
    return build_response(html, status=status, retarget=target, swap=swap)
