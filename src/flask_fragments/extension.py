"""Flask extension: static client, template globals, and error rewriting."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from flask import Blueprint, Flask, current_app, flash, g, url_for
from flask.signals import got_request_exception
from markupsafe import Markup, escape
from werkzeug.exceptions import HTTPException, InternalServerError
from werkzeug.routing import RoutingException
from werkzeug.wrappers import Response

from flask_fragments import __version__  # assigned before this module is imported
from flask_fragments.request import fx, is_fragment_request
from flask_fragments.response import (
    build_redirect,
    ensure_vary,
    navigation_path,
    render_error_fragment,
    resolve_login_url,
    with_next,
)

_DEFAULTS: dict[str, Any] = {
    "FRAGMENTS_LOGIN_URL": None,
    "FRAGMENTS_ERROR_TARGET": "#messages-container",
    "FRAGMENTS_ERROR_TEMPLATE": None,
    "FRAGMENTS_ERROR_SWAP": "append",
    "FRAGMENTS_AUTO_FLASH": True,
    "FRAGMENTS_FLASH_TEMPLATE": None,
    "FRAGMENTS_CSRF_HEADER": "X-CSRFToken",
    "FRAGMENTS_CSRF_TOKEN": None,
    "FRAGMENTS_ALWAYS_VARY": True,
    "FRAGMENTS_HANDLE_ERRORS": True,
    "FRAGMENTS_STATIC_URL_PATH": "/fx",
}


def _import_generate_csrf() -> Callable[[], str] | None:
    try:
        from flask_wtf.csrf import generate_csrf
    except ImportError:
        return None
    return generate_csrf


def _csrf_token() -> str | None:
    generator = _import_generate_csrf()
    if generator is not None:
        try:
            token = generator()
        except Exception:
            token = None
        if token:
            return str(token)
    configured = current_app.config.get("FRAGMENTS_CSRF_TOKEN")
    if callable(configured):
        try:
            configured = configured()
        except Exception:
            return None
    if configured:
        return str(configured)
    return None


def fragments_csrf_meta() -> Markup:
    """Emit the CSRF ``<meta>`` tags ``fx.js`` reads, or nothing if no token exists.

    When Flask-WTF is installed and the app has a secret key, the token comes
    from ``generate_csrf()``. Otherwise ``FRAGMENTS_CSRF_TOKEN`` (a string or a
    zero-argument callable) is used. If neither is available the helper returns
    an empty string so apps that do not use CSRF keep working.
    """

    token = _csrf_token()
    if not token:
        return Markup("")
    header = str(current_app.config.get("FRAGMENTS_CSRF_HEADER") or "X-CSRFToken")
    return Markup(
        f'<meta name="csrf-token" content="{escape(token)}">'
        f'<meta name="csrf-header" content="{escape(header)}">'
    )


def fragments_script(nonce: str | None = None, *, minified: bool | None = None) -> Markup:
    """Return the ``<script>`` tag for the bundled client.

    Debug mode serves the readable ``fx.js``. Everywhere else the tag points
    at ``fx.min.js``. ``nonce`` is copied onto the tag for CSP.
    """

    if minified is None:
        minified = not current_app.debug
    filename = "fx.min.js" if minified else "fx.js"
    src = url_for("flask_fragments.static", filename=filename, v=__version__)
    nonce_attr = f' nonce="{escape(str(nonce))}"' if nonce else ""
    return Markup(f'<script src="{escape(src)}"{nonce_attr} defer></script>')


def _status_of(rv: Any) -> int | None:
    if isinstance(rv, HTTPException):
        return rv.code
    if isinstance(rv, Response):
        return rv.status_code
    if isinstance(rv, tuple) and len(rv) >= 2 and isinstance(rv[1], int):
        return rv[1]
    return None


def _automatic_errors_enabled() -> bool:
    if not is_fragment_request():
        return False
    if not current_app.config.get("FRAGMENTS_HANDLE_ERRORS", True):
        return False
    if getattr(g, "fx_skip_error_template", False):
        return False
    return True


def _adapt_error(rv: Any, exc: BaseException) -> Any | None:
    """Replace a fragment 4xx/5xx with the configured template, or a login redirect."""

    if not _automatic_errors_enabled():
        return None
    if isinstance(rv, RoutingException):
        return None
    code = _status_of(rv)
    if code is None or code < 400:
        return None
    if isinstance(rv, Response) and (
        rv.headers.get("X-FX-Retarget") or rv.headers.get("X-FX-Redirect")
    ):
        return None
    if code == 401:
        login = resolve_login_url()
        if login:
            return build_redirect(with_next(login, navigation_path()), status=401)
    if not current_app.config.get("FRAGMENTS_ERROR_TEMPLATE"):
        return None
    http_exc: HTTPException | None = exc if isinstance(exc, HTTPException) else None
    if http_exc is None and isinstance(rv, HTTPException):
        http_exc = rv
    return render_error_fragment(code, exc=http_exc)


class Fragments:
    """Flask extension that serves ``fx.js`` and integrates fragment responses.

    Create it once at import time and call :meth:`init_app` inside the app
    factory. The :data:`~flask_fragments.fx` proxy does not need the instance.
    """

    def __init__(self, app: Flask | None = None) -> None:
        self.app = app
        if app is not None:
            self.init_app(app)

    def init_app(self, app: Flask) -> None:
        if app.extensions.get("fragments") is not None:
            return
        app.extensions["fragments"] = self
        for key, value in _DEFAULTS.items():
            app.config.setdefault(key, value)
        static_folder = str(Path(__file__).resolve().parent / "static")
        blueprint = Blueprint(
            "flask_fragments",
            __name__,
            static_folder=static_folder,
            static_url_path=app.config["FRAGMENTS_STATIC_URL_PATH"],
        )
        app.register_blueprint(blueprint)
        app.add_template_global(fragments_script)
        app.add_template_global(fragments_csrf_meta)
        self._install_handlers(app)
        self._wire_login_manager(app)

        @app.after_request
        def _fragments_vary(response: Response) -> Response:
            if app.config.get("FRAGMENTS_ALWAYS_VARY", True) or is_fragment_request():
                ensure_vary(response)
            return response

    def view(
        self,
        template: str,
        *,
        block: str | None = None,
        partial: str | None = None,
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Decorate a view that returns a context dict.

        Put this decorator **below** the route decorator so Flask registers the
        wrapper. If the view returns anything other than a dict (a response,
        a redirect), that value is passed through.
        """

        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                result = current_app.ensure_sync(fn)(*args, **kwargs)
                if isinstance(result, dict):
                    return fx.render(template, block=block, partial=partial, **result)
                return result

            wrapper.__name__ = fn.__name__
            wrapper.__doc__ = fn.__doc__
            wrapper.__wrapped__ = fn  # type: ignore[attr-defined]
            wrapper.__module__ = fn.__module__
            return wrapper

        return decorator

    def passthrough_errors(self, fn: Callable[..., Any]) -> Callable[..., Any]:
        """Leave this view's 4xx/5xx responses alone on fragment requests."""

        def wrapper(*args: Any, **kwargs: Any) -> Any:
            g.fx_skip_error_template = True
            return current_app.ensure_sync(fn)(*args, **kwargs)

        wrapper.__name__ = fn.__name__
        wrapper.__doc__ = fn.__doc__
        wrapper.__wrapped__ = fn  # type: ignore[attr-defined]
        wrapper.__module__ = fn.__module__
        return wrapper

    def unauthorized_callback(self) -> Callable[[], Any]:
        """Return a Flask-Login ``unauthorized_handler`` callback.

        Fragment requests get ``401`` plus ``X-FX-Redirect``. Ordinary requests
        get a 302. ``next`` is the current page path.
        """

        def _unauthorized() -> Any:
            login_manager = getattr(current_app, "login_manager", None)
            message = getattr(login_manager, "login_message", None) if login_manager else None
            if message:
                category = getattr(login_manager, "login_message_category", None) or "message"
                flash(message, category)
            target = resolve_login_url()
            if not target:
                from werkzeug.exceptions import Unauthorized

                raise Unauthorized()
            return build_redirect(with_next(target, navigation_path()), status=401)

        return _unauthorized

    def register_login_manager(self, login_manager: Any) -> None:
        """Install :meth:`unauthorized_callback` on a Flask-Login manager.

        ``init_app`` does this automatically when ``app.login_manager`` already
        exists and has no callback. Call this if the login manager is created
        afterwards.
        """

        login_manager.unauthorized_handler(self.unauthorized_callback())

    def _wire_login_manager(self, app: Flask) -> None:
        login_manager = getattr(app, "login_manager", None)
        if login_manager is None:
            return
        if getattr(login_manager, "unauthorized_callback", None) is not None:
            return
        if not app.config.get("FRAGMENTS_LOGIN_URL") and not getattr(
            login_manager, "login_view", None
        ):
            return
        login_manager.unauthorized_handler(self.unauthorized_callback())

    def _install_handlers(self, app: Flask) -> None:
        original_user = app.handle_user_exception
        original_exception = app.handle_exception

        def handle_user_exception(exc: Exception) -> Any:
            rv = original_user(exc)
            adapted = _adapt_error(rv, exc)
            return rv if adapted is None else adapted

        def handle_exception(exc: Exception) -> Response:
            propagate = app.config["PROPAGATE_EXCEPTIONS"]
            if propagate is None:
                propagate = bool(app.testing or app.debug)
            wants_fragment = (
                not propagate
                and is_fragment_request()
                and app.config.get("FRAGMENTS_HANDLE_ERRORS", True)
                and not getattr(g, "fx_skip_error_template", False)
                and app.config.get("FRAGMENTS_ERROR_TEMPLATE")
            )
            if not wants_fragment:
                return original_exception(exc)
            exc_info = sys.exc_info()
            got_request_exception.send(app, _async_wrapper=app.ensure_sync, exception=exc)
            app.log_exception(exc_info)
            server_error = InternalServerError(original_exception=exc)
            rendered = render_error_fragment(500, exc=server_error)
            return app.finalize_request(rendered, from_error_handler=True)

        app.handle_user_exception = handle_user_exception  # type: ignore[method-assign]
        app.handle_exception = handle_exception  # type: ignore[method-assign]
