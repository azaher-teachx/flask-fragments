# Usage

`flask-fragments` has two pieces that share one HTTP contract:

- a Flask extension that detects fragment requests and renders a Jinja block, a partial, or a full page
- `fx.js`, a dependency-free browser script that swaps the HTML into the page

Block rendering is delegated to [jinja2-fragments](https://github.com/sponsfreixes/jinja2-fragments). Its `render_block` sees Flask's template context (`url_for`, `request`, context processors). The block must be defined on the template you name. A block that exists only on a parent template is not visible through the child.

## Install

Python 3.10+ and Flask 3.0+.

```bash
pip install "git+https://github.com/azaher-teachx/flask-fragments.git"
```

Flask-WTF is optional. When it is installed and the app has a secret key, `{{ fragments_csrf_meta() }}` emits the token Flask-WTF already checks. When it is absent, the helper returns nothing unless you set `FRAGMENTS_CSRF_TOKEN`.

## App factory

```python
from flask import Flask
from flask_fragments import Fragments

fragments = Fragments()


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "change-me"
    fragments.init_app(app)
    return app
```

Call `init_app` after configuration. If a Flask-Login `LoginManager` is already on the app, has `login_view` or `FRAGMENTS_LOGIN_URL`, and has no `unauthorized_handler`, the extension installs one. Create the login manager first, or call `fragments.register_login_manager(login_manager)` afterwards.

Put the route decorator above `@fragments.view` and `@fragments.passthrough_errors`, so Flask registers the wrapper:

```python
@app.get("/feed")
@fragments.view("feed.html", block="meme_page")
def feed():
    return {"memes": load_memes(), "next_id": None}
```

If the view returns anything other than a dict, that value is the response.

## Configuration

| Key | Default | Purpose |
| --- | --- | --- |
| `FRAGMENTS_LOGIN_URL` | `None` | Where a fragment 401 sends the browser. A string path, or a callable returning one. |
| `FRAGMENTS_ERROR_TEMPLATE` | `None` | Template rendered into the messages container for fragment 4xx/5xx responses. Unset means Flask's normal error page is left alone. |
| `FRAGMENTS_ERROR_TARGET` | `#messages-container` | CSS selector for that container. Sent as `X-FX-Retarget`. |
| `FRAGMENTS_ERROR_SWAP` | `append` | How the error HTML is applied. `append` keeps older messages. |
| `FRAGMENTS_AUTO_FLASH` | `True` | On a fragment response, unread flashes are appended to the error target as an out-of-band update. |
| `FRAGMENTS_FLASH_TEMPLATE` | `None` | Optional template rendered with `messages=[(category, text), ...]`. The built-in markup is a `<div class="fx-flash">`. |
| `FRAGMENTS_CSRF_HEADER` | `X-CSRFToken` | Header name advertised to the client and sent on mutating requests. |
| `FRAGMENTS_CSRF_TOKEN` | `None` | Fallback token (string or zero-arg callable) when Flask-WTF cannot mint one. |
| `FRAGMENTS_ALWAYS_VARY` | `True` | Add `Vary: X-FX-Request` on responses so a cache cannot serve a fragment as the full page. |
| `FRAGMENTS_HANDLE_ERRORS` | `True` | Turn automatic 4xx/5xx rewriting on or off for the whole app. |
| `FRAGMENTS_STATIC_URL_PATH` | `/fx` | URL prefix for `fx.js`. The files are `/fx/fx.js` and `/fx/fx.min.js`. |

`{{ fragments_script() }}` serves `fx.js` when `app.debug` is true and `fx.min.js` otherwise. Both carry `?v=<package version>`. Pass `nonce="..."` for a Content-Security-Policy, and `minified=True` or `False` to override the file.

`{{ fragments_csrf_meta() }}` emits:

```html
<meta name="csrf-token" content="...">
<meta name="csrf-header" content="X-CSRFToken">
```

## Rendering

`fx.is_fragment` is true when the request has `X-FX-Request: true` (also `1`, `yes`, or `on`).

```python
return fx.render(
    "feed.html",
    block="meme_page",  # fragment requests only
    # partial="partials/row.html",
    memes=memes,
)
```

Pass `block` or `partial`, not both. On an ordinary navigation both are ignored and the full template is rendered, so the first page and later fetches share one query.

`fx.render_partial(name, **context)` returns a string. Use it when the fragment is not the block of the page template:

```python
return fx.response(
    fx.render_partial("partials/like_button.html", meme=meme),
    oob=[fx.oob("#total-likes", str(count), swap="inner")],
    trigger={"meme:liked": {"id": meme.id}},
    swap="replace",
    push_url="/feed",
    title="Feed",
    refresh=False,
)
```

`fx.cursor("last_id", parse=int)` returns `None` when the argument is missing or empty. If `parse` raises `ValueError` or `TypeError`, the request aborts with 400.

`fx.target`, `fx.trigger`, and `fx.current_url` are the raw `X-FX-Target`, `X-FX-Trigger`, and `X-FX-Current-URL` headers.

## Redirects, errors, flashes

```python
return fx.redirect(url_for("login"), status=401)
```

| Request | Result |
| --- | --- |
| Fragment, status 301/302/303/307/308 | `204` and `X-FX-Redirect` |
| Fragment, any other status (such as 401) | that status and `X-FX-Redirect` |
| Not a fragment | a real redirect, 302 unless you passed another 3xx |

`fetch` does not follow 401 or 204, so the login page is not pasted into a button. The URL must be same-origin; anything else is a 400. `fx.redirect` does not add `next` for you. The automatic 401 handler and the Flask-Login callback do, using `X-FX-Current-URL` on fragment requests and the request path otherwise.

`fx.error(404)` on a fragment request renders `FRAGMENTS_ERROR_TEMPLATE` with `error`, `code`, `message`, and `name`, and sets `X-FX-Retarget` / `X-FX-Swap`. On a normal request it aborts, so the browser gets Flask's error page. Automatic handling does the same for `abort(...)` and for unhandled exceptions (as a generic 500) when the template is configured. `@fragments.passthrough_errors` or `fx.skip_error_template()` opts a view out.

When `FRAGMENTS_AUTO_FLASH` is on, flashes still waiting after the view renders are wrapped in an out-of-band template aimed at `FRAGMENTS_ERROR_TARGET`. Flask keeps those messages for the rest of the request after the first `get_flashed_messages()` call, so if the HTML you just rendered already called it, the extension does not append them again. Redirect responses do not call it, so the next full page still has them.

Out-of-band markup looks like this:

```html
<template data-fx-oob="inner:#total-likes">4</template>
```

The swap mode and the selector are separated by the first colon. A literal `</template>` inside the HTML is neutralized so it cannot close the wrapper early.

## Client attributes

Set one verb attribute. The value is the URL; an empty value falls back to `href` or `action`.

| Attribute | Role |
| --- | --- |
| `data-fx-get` / `data-fx-post` / `data-fx-put` / `data-fx-patch` / `data-fx-delete` | Issues `fetch` with `X-FX-Request: true`. |
| `data-fx-target` | `this`, `closest .card`, or a CSS selector. Default: the element itself. |
| `data-fx-swap` | `replace`, `inner` (default), `append`, `prepend`, `before`, `after`, `remove`, `none`. |
| `data-fx-trigger` | `click`, `submit`, `change`, `load`, `revealed`, space-separated. Default is `submit` for forms, `change` for fields, and `click` otherwise. |
| `data-fx-include` | A CSS selector of extra controls, or a JSON object of fields. |
| `data-fx-confirm` | Message passed to `window.confirm` before the request. |
| `data-fx-indicator` | Selector that receives the `fx-loading` class while the request is in flight. |
| `data-fx-disable` | Disables the control (and fields inside it) and ignores further clicks until the request finishes. |
| `data-fx-push-url` | `true` to push the request URL, or a same-origin URL. |

`data-fx-trigger="revealed"` uses `IntersectionObserver`. The element fires once when it enters the viewport. A new sentinel in the response starts the next page; if the request fails, the same element arms again after it leaves the viewport and comes back. `load` fires once when the element is scanned.

Without `data-fx-disable`, a new request for the same target aborts the previous one with `AbortController`. With `data-fx-disable`, a second click on that control is ignored.

Modified clicks (ctrl, meta, shift, alt, or a non-primary button) are left to the browser.

`data-fx-trigger="every 10s"` is not implemented in 0.1. Polling is reserved for a later release; an unrecognized token simply does not fire.

After a successful `data-fx-push-url` or `X-FX-Push-URL`, the client calls `history.pushState`. A later `popstate` reloads the page so the back button cannot show a stale fragment. Restoring a snapshot of the previous DOM is not part of 0.1.

Imperative escape hatches:

```javascript
await window.fx.request("/search?q=cat", { method: "GET", target: "#memes", swap: "inner" });
window.fx.swap("#memes", html, "inner");
```

Listen on `document`:

```javascript
document.addEventListener("fx:after-swap", (event) => {
  for (const node of event.detail.nodes) {
    // node is an element or a non-empty text node that was just inserted
  }
});
```

| Event | Cancelable | When |
| --- | --- | --- |
| `fx:before-request` | yes | Before `fetch`. `detail` has `elt`, `url`, `method`, `target`, `swap`. |
| `fx:before-swap` | yes | Before the HTML is applied. |
| `fx:after-swap` | no | After the swap. `detail.nodes` is the inserted nodes. Dispatched on `document`. |
| `fx:error` | no | Cross-origin refusal, network failure, unknown target, or an HTTP error after the body was handled. Aborted requests are quiet. |

The target has `aria-busy="true"` during the request. A `replace` that started with focus inside the target moves focus to the first focusable node in the replacement (skipping hidden inputs), or to the replacement element itself. That still happens when `data-fx-disable` had already blurred the control by disabling it.

## Same-origin and scripts

Request URLs and `X-FX-Redirect` targets must be `http(s)` on `window.location.origin`. Anything else fires `fx:error` and does not navigate.

Swapped HTML is parsed with a detached `<template>`. Every `<script>` element is removed before nodes are moved into the document, including scripts inside out-of-band templates. `template.innerHTML` does not run scripts, but inserting a script element into the live document would, so the client deletes them first. Event-handler attributes such as `onclick` are not stripped; do not mark untrusted HTML safe. Jinja's autoescape is the real XSS boundary.

The script file itself has no inline code and does not call `eval`. Serve it with `{{ fragments_script(nonce=csp_nonce) }}` under a nonce-based `script-src`.
