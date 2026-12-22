# Protocol reference

`fx.js` and the Flask extension agree on headers and on an HTML body. There is no JSON envelope. A response is HTML, optionally followed by one or more inert `<template data-fx-oob>` elements.

## Request

Fragment requests are normal `fetch` calls with `credentials: "same-origin"` and `cache: "no-store"`.

| Header | Value | Meaning |
| --- | --- | --- |
| `X-FX-Request` | `true` | This is a fragment request. The server also treats `1`, `yes`, and `on` as true. |
| `X-FX-Target` | selector | The element's `data-fx-target`, when set (`this`, `closest .card`, or a CSS selector). |
| `X-FX-Trigger` | id or name | `id` of the triggering element, otherwise its `name`. Omitted when both are empty. |
| `X-FX-Current-URL` | path + query | `location.pathname + location.search`. The hash is not sent. Used as the `next` path when a fragment request is sent to log in. |
| `Accept` | `text/html` | The client expects HTML. |
| `X-CSRFToken` | token | Sent on `POST`, `PUT`, `PATCH`, and `DELETE` when `<meta name="csrf-token">` is present. The name comes from `<meta name="csrf-header">` and defaults to `X-CSRFToken`. |

`GET` and `HEAD` put form fields and `data-fx-include` values on the query string. Other methods send them as `FormData` and do not set `Content-Type`, so the browser can add the multipart boundary. File inputs are skipped on `GET`.

The client refuses a URL whose origin is not `window.location.origin`, and refuses non-http(s) URLs such as `javascript:`.

## Response

Successful fragment responses are `200` with an HTML body. Empty `204` bodies do not swap.

| Header | Meaning |
| --- | --- |
| `Vary` | Always includes `X-FX-Request` when `FRAGMENTS_ALWAYS_VARY` is on (the default), on both full pages and fragments. |
| `X-FX-Swap` | Overrides the element's `data-fx-swap`. One of `replace`, `inner`, `append`, `prepend`, `before`, `after`, `remove`, `none`. |
| `X-FX-Retarget` | CSS selector that replaces the client target before the swap. |
| `X-FX-Redirect` | Same-origin URL. The client assigns `window.location` and does not swap. |
| `X-FX-Refresh` | `true` reloads the page and does not swap. |
| `X-FX-Trigger` | A JSON object whose keys are event names dispatched on `document`, or a single event name. The object's values become `CustomEvent.detail`. |
| `X-FX-Push-URL` | Same-origin URL passed to `history.pushState` after a successful response. |
| `X-FX-Title` | New `document.title`. |

Header values never contain CR or LF.

### Redirect status

`fx.redirect(url)`:

- not a fragment: `302` (or the 3xx status you passed) with `Location`
- fragment and a 3xx status: `204` with `X-FX-Redirect` and no `Location`, so `fetch` does not follow it
- fragment and `status=401`: `401` with `X-FX-Redirect`

A cross-origin redirect URL is rejected with `400` and the body `Refused cross-origin redirect`.

### Errors

When `FRAGMENTS_ERROR_TEMPLATE` is set, a fragment request that ends in a 4xx or 5xx (including `abort()`, Flask-WTF's CSRF failure, and an unhandled exception turned into a 500) is rewritten:

- the status code is preserved
- `X-FX-Retarget` is `FRAGMENTS_ERROR_TARGET`
- `X-FX-Swap` is `FRAGMENTS_ERROR_SWAP` (`append` by default)
- the body is that template, rendered with `error`, `code`, `message`, and `name`

`401` is special when a login URL is configured (`FRAGMENTS_LOGIN_URL`, or Flask-Login's `login_view`): the response is `401` plus `X-FX-Redirect` to that URL with a `next` query parameter, instead of the error template. `next` is a relative path taken from `X-FX-Current-URL` when that header is a safe path.

Routing redirects (for example a slash redirect) are not rewritten.

The client still applies the body of an HTTP error when there is no redirect header, then dispatches `fx:error`. That is how a 429 or 404 message lands in `#messages-container` instead of failing the fetch.

### Out-of-band updates

Extra regions travel in the same HTML document:

```html
<button>9 likes</button>
<template data-fx-oob="inner:#total-likes">4</template>
<template data-fx-oob="append:#messages-container">
  <div class="fx-flash fx-flash-success" role="status">Saved</div>
</template>
```

`data-fx-oob` is `mode:selector`, split on the first colon, so a selector may itself contain colons (`before:div:nth-child(2)`). The client removes those template elements from the main fragment, strips scripts inside them, and applies each one before the main swap. Unknown modes and missing selectors are skipped.

Automatic flashes use `append` and the configured error target. The built-in flash markup is:

```html
<div class="fx-flash fx-flash-success" role="status">Saved</div>
```

Category names are reduced to letters, digits, `_`, and `-` before they are used as a class.

### Swap modes

| Mode | Effect |
| --- | --- |
| `inner` | Replace the target's children. Default. |
| `replace` | Replace the target element with the new nodes. |
| `append` | Insert the nodes at the end of the target. |
| `prepend` | Insert the nodes at the start of the target. |
| `before` | Insert the nodes before the target. |
| `after` | Insert the nodes after the target. |
| `remove` | Remove the target. The body is ignored. |
| `none` | Do not change the target. Out-of-band updates still run. |

An empty body does not clear the target, except for `remove`.

### Scripts

The client parses the body with `<template>.innerHTML`, which does not execute scripts. It then deletes every `script` element in the main fragment and in each out-of-band template, and only then moves the remaining nodes into the document. Moving a live `script` element would execute it, so deletion is required.

This is not a sanitizer for untrusted HTML. `on*` attributes are left in place. Render fragments with Jinja autoescape and do not mark user input safe.

### Lifecycle

1. `fx:before-request` (cancelable) on the triggering element.
2. `fetch`.
3. Redirect or refresh headers stop the sequence and navigate.
4. `fx:before-swap` (cancelable).
5. Out-of-band swaps, then the main swap. Focus is restored when a `replace` removed the focused element, including when disabling that control had already moved focus to the document body.
6. `fx:after-swap` on `document`, with `detail.nodes`, `detail.target`, `detail.elt`, and `detail.swap`.
7. `X-FX-Title`, `X-FX-Push-URL`, and `X-FX-Trigger` are applied.
8. For status codes outside 2xx, `fx:error` as well. `aria-busy` and the loading state are cleared when the request settles.

`detail.nodes` omits empty text nodes and comments. Listeners registered on `document` see `fx:after-swap` even when the original element was replaced and is no longer connected.

### What 0.1 does not do

- Polling (`every 10s`) and pausing on the Page Visibility API.
- Snapshot restoration on `popstate`. After an `fx` history push, `popstate` reloads the document.
- Morphing swaps that preserve input state.
- WebSocket or SSE delivery.
- Executing scripts that arrived in a fragment, even with an opt-in attribute.
