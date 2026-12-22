# flask-fragments

[![CI](https://github.com/azaher-teachx/flask-fragments/actions/workflows/ci.yml/badge.svg)](https://github.com/azaher-teachx/flask-fragments/actions/workflows/ci.yml)

Server-rendered HTML fragments for Flask, plus a small vanilla JavaScript client. One view returns a full page on a normal visit and a Jinja block (or a partial) when `fx.js` asks for an update. No htmx, no bundler, and links and forms still work with JavaScript disabled.

The package is not published on PyPI. Install from this repository:

```bash
pip install "git+https://github.com/azaher-teachx/flask-fragments.git"
```

Optional CSRF integration:

```bash
pip install "flask-wtf>=1.2"
```

Requires Python 3.10+ and Flask 3.0+. Block rendering uses [`jinja2-fragments`](https://github.com/sponsfreixes/jinja2-fragments).

## Quick start

```python
from flask import Flask, flash
from flask_fragments import Fragments, fx

fragments = Fragments()


def create_app():
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY="change-me",
        FRAGMENTS_LOGIN_URL="/login",
        FRAGMENTS_ERROR_TARGET="#messages-container",
        FRAGMENTS_ERROR_TEMPLATE="partials/messages.html",
        FRAGMENTS_AUTO_FLASH=True,
        FRAGMENTS_CSRF_HEADER="X-CSRFToken",
    )
    fragments.init_app(app)
    return app
```

In the base template:

```html
{{ fragments_csrf_meta() }}
<div id="messages-container" aria-live="polite"></div>
{{ fragments_script() }}
```

A route that serves both the first page and the next slice:

```python
@app.get("/")
def home():
    cursor = fx.cursor("last_id", parse=int)
    memes = fetch_memes(before_id=cursor, limit=20)
    return fx.render(
        "feed.html",
        block="meme_page",
        memes=memes,
        next_id=memes[-1].id if len(memes) == 20 else None,
    )
```

```html
<div id="memes">
  {% block meme_page %}
    {% for meme in memes %}
      {% include "partials/meme_card.html" %}
    {% endfor %}
    {% if next_id %}
      <a href="{{ url_for('home', last_id=next_id) }}"
         data-fx-get="{{ url_for('home', last_id=next_id) }}"
         data-fx-trigger="revealed"
         data-fx-swap="replace"
         data-fx-target="this">Load more</a>
    {% endif %}
  {% endblock %}
</div>
```

Like button, as a normal form:

```html
<form method="post" action="{{ url_for('like') }}"
      data-fx-post="{{ url_for('like') }}"
      data-fx-target="this"
      data-fx-swap="replace"
      data-fx-disable>
  <input type="hidden" name="id" value="{{ meme.id }}">
  <button type="submit">{{ meme.likes }} likes</button>
</form>
```

```python
@app.post("/like")
def like():
    if not current_user.is_authenticated:
        flash("Please log in to start liking memes!", "error")
        return fx.redirect(url_for("login"), status=401)
    meme = find_meme(request.form.get("id", type=int))
    if meme is None:
        flash("Unable to locate meme, it may have been deleted.", "error")
        return fx.error(404)
    toggle_like(meme)
    return fx.response(
        fx.render_partial("partials/like_button.html", meme=meme),
        oob=[fx.oob("#total-likes", str(current_user.like_count), swap="inner")],
        trigger={"meme:liked": {"id": meme.id}},
    )
```

`fx.js` reads `X-FX-Redirect` and navigates. It does not follow a 302 into the button you just clicked.

## Example

```bash
pip install -e ".[dev]"
python examples/feed_app/app.py
```

The example is a 12-meme feed with infinite scroll, a like toggle, login, and a `/lab` page for script stripping and aborted requests. See [examples/feed_app/README.md](examples/feed_app/README.md).

## Development

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest tests/test_server.py tests/test_example.py tests/test_client_static.py
python -m playwright install chromium
pytest tests/test_e2e.py
```

## Documentation

- [Usage guide](docs/usage.md)
- [Protocol reference](docs/protocol.md)
- [Changelog](CHANGELOG.md)

## License

MIT. See [LICENSE](LICENSE).
