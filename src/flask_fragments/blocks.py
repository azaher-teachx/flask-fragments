"""Render a named Jinja block through jinja2-fragments."""

from __future__ import annotations

from typing import Any

from jinja2_fragments.flask import render_block


def render_named_block(template_name: str, block_name: str, **context: Any) -> str:
    """Return the rendered body of ``block_name`` inside ``template_name``.

    ``jinja2-fragments`` supplies the block renderer, including Flask's
    template context (``url_for``, ``request``, context processors). The
    block must be defined on that template; inherited blocks that the child
    template does not declare are not visible to ``jinja2-fragments``.
    """

    return render_block(template_name, block_name, **context)
