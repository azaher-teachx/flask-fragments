# Changelog

## 0.1.0 — 2026-12-22

Initial release.

- Flask extension with `Fragments.init_app`, the `fx` request proxy, and `{{ fragments_script() }}` / `{{ fragments_csrf_meta() }}`.
- One view renders a full page or a Jinja block / partial via `jinja2-fragments`.
- Out-of-band updates as `<template data-fx-oob="swap:selector">`.
- Flash messages, `fx.redirect` (including 401 login redirects), `fx.error`, cursor parsing, and `Vary: X-FX-Request`.
- Flask-WTF CSRF meta tag when Flask-WTF is installed; the extension still loads when it is not.
- Vanilla `fx.js` client: delegated `data-fx-*` attributes, eight swap modes, `IntersectionObserver` revealed triggers, `AbortController` de-duplication, lifecycle events, and no execution of swapped `<script>` tags.
- Example meme feed, pytest suite, and Playwright browser tests.
