"""Shared fixtures for the flask-fragments test suite."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from flask import Flask
from jinja2 import DictLoader

TEMPLATES = {
    "page.html": (
        "<!DOCTYPE html><title>{{ title or 'Page' }}</title>"
        '<div id="messages-container">{% include "messages.html" %}</div>'
        '<div id="memes">{% block meme_list %}{% for meme in memes %}'
        "<p>{{ meme }}</p>{% endfor %}{% endblock %}</div>"
        "{{ fragments_csrf_meta() }}"
        "{% if nonce is defined %}{{ fragments_script(nonce=nonce) }}"
        "{% else %}{{ fragments_script() }}{% endif %}"
    ),
    "messages.html": (
        "{% set flashed = get_flashed_messages(with_categories=true) %}"
        "{% for category, message in flashed %}"
        '<div class="flash flash-{{ category }}">{{ message }}</div>'
        "{% endfor %}"
        "{% if code is defined and code and not flashed %}"
        '<div class="flash flash-error">{{ name }}: {{ message }}</div>'
        "{% endif %}"
    ),
    "partial.html": '<span class="partial">{{ label }}</span>',
    "flash_items.html": (
        "{% for category, message in messages %}"
        '<div class="custom-flash">{{ message }}</div>{% endfor %}'
    ),
}

ROOT = Path(__file__).resolve().parents[1]


def fragment_headers(**extra: str) -> dict[str, str]:
    headers = {"X-FX-Request": "true", "X-FX-Current-URL": "/memes"}
    headers.update(extra)
    return headers


def create_test_app(**config: object) -> Flask:
    app = Flask(__name__)
    app.secret_key = "test-secret"
    app.testing = True
    app.jinja_loader = DictLoader(TEMPLATES)
    app.config.update(
        FRAGMENTS_LOGIN_URL="/login",
        FRAGMENTS_ERROR_TARGET="#messages-container",
        FRAGMENTS_ERROR_TEMPLATE="messages.html",
        FRAGMENTS_AUTO_FLASH=True,
        FRAGMENTS_CSRF_HEADER="X-CSRFToken",
    )
    app.config.update(config)
    return app


def load_example():
    name = "feed_app_example"
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "examples" / "feed_app" / "app.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load example app from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def example_app():
    module = load_example()
    app = module.create_app()
    app.config.update(TESTING=True)
    return app


def csrf_token(html: str) -> str:
    import re

    match = re.search(r'name="csrf-token" content="([^"]+)"', html)
    if match is None:
        raise AssertionError(f"csrf meta tag missing from {html[:500]}")
    return match.group(1)
