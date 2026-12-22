"""Request-bound ``fx`` proxy: detection, rendering, and response helpers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from flask import g, has_request_context, render_template, request
from werkzeug.exceptions import abort
from werkzeug.local import LocalProxy
from werkzeug.wrappers import Response

from flask_fragments.blocks import render_named_block
from flask_fragments.response import (
    OOBUpdate,
    build_redirect,
    build_response,
    render_error_fragment,
)

_TRUTHY = frozenset({"1", "true", "yes", "on"})


def is_fragment_request() -> bool:
    """True when this request was issued by ``fx.js`` (or sent the same header)."""

    if not has_request_context():
        return False
    value = request.headers.get("X-FX-Request", "")
    return value.strip().lower() in _TRUTHY


class FX:
    """Helpers bound to the current request.

    Use the :data:`fx` proxy. Each attribute read requires an active request
    context, the same way ``request`` and ``g`` do.
    """

    @property
    def is_fragment(self) -> bool:
        return is_fragment_request()

    @property
    def target(self) -> str:
        return request.headers.get("X-FX-Target", "")

    @property
    def trigger(self) -> str:
        return request.headers.get("X-FX-Trigger", "")

    @property
    def current_url(self) -> str:
        return request.headers.get("X-FX-Current-URL", "")

    def cursor(self, name: str, parse: Callable[[str], Any] = int) -> Any:
        """Return a cursor query argument, or ``None`` when it is absent.

        ``parse`` receives the raw string. Raise ``ValueError`` or ``TypeError``
        for malformed input; that aborts the request with 400.
        """

        raw = request.args.get(name)
        if raw is None or raw == "":
            return None
        try:
            return parse(raw)
        except (TypeError, ValueError):
            abort(400)

    def render(
        self,
        template: str,
        *,
        block: str | None = None,
        partial: str | None = None,
        status: int = 200,
        **context: Any,
    ) -> Response:
        """Render a full template, or just a block/partial on fragment requests.

        ``block`` and ``partial`` are ignored for ordinary browser navigations,
        so the same view serves the first page and later fragment fetches.
        ``block`` and ``partial`` cannot be combined.
        """

        if block and partial:
            raise ValueError("fx.render accepts either block or partial, not both")
        if is_fragment_request():
            if partial:
                html = render_template(partial, **context)
            elif block:
                html = render_named_block(template, block, **context)
            else:
                html = render_template(template, **context)
        else:
            html = render_template(template, **context)
        return build_response(html, status=status)

    def render_partial(self, template: str, **context: Any) -> str:
        """Render a standalone partial template to a string (not a response)."""

        return render_template(template, **context)

    def response(
        self,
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
    ) -> Response:
        """Wrap HTML in a fragment response, including OOB updates and flashes."""

        return build_response(
            body,
            status=status,
            oob=oob,
            swap=swap,
            retarget=retarget,
            refresh=refresh,
            trigger=trigger,
            push_url=push_url,
            title=title,
        )

    def oob(self, selector: str, html: str, swap: str = "inner") -> OOBUpdate:
        """Describe an out-of-band swap targeting ``selector``."""

        return OOBUpdate(selector=selector, html=html, swap=swap)

    def redirect(self, url: str, status: int = 302) -> Response:
        """Redirect. Fragment requests receive ``X-FX-Redirect`` instead of 302."""

        return build_redirect(url, status=status)

    def error(self, status: int = 400, *, message: str | None = None, **context: Any) -> Response:
        """Render the configured error template into the messages container.

        Fragment requests with ``FRAGMENTS_ERROR_TEMPLATE`` get that template,
        retargeted at the messages container. Every other case aborts with
        ``status`` so Flask's normal error page runs.
        """

        from flask import current_app
        from werkzeug.exceptions import default_exceptions

        if is_fragment_request() and current_app.config.get("FRAGMENTS_ERROR_TEMPLATE"):
            exc_cls = default_exceptions.get(status)
            http_exc = None
            if exc_cls is not None:
                http_exc = exc_cls(description=message) if message is not None else exc_cls()
            return render_error_fragment(status, exc=http_exc, message=message, **context)
        if message is None:
            abort(status)
        abort(status, description=message)

    def skip_error_template(self) -> None:
        """Opt this request out of automatic 4xx/5xx fragment rewriting."""

        g.fx_skip_error_template = True


def _lookup() -> FX:
    if not has_request_context():
        raise RuntimeError("fx is only available during a request")
    return FX()


fx: FX = LocalProxy(_lookup)  # type: ignore[assignment]
