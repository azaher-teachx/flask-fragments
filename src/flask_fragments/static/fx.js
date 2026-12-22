/*!
 * flask-fragments fx.js
 * Declarative HTML fragment swaps. No dependencies.
 * Inline <script> elements in swapped HTML are removed and never run.
 */
(function () {
  "use strict";

  if (window.fx && window.fx.__fragments) {
    return;
  }

  var VERSION = "0.1.0";
  var VERBS = ["get", "post", "put", "patch", "delete"];
  var VERB_SELECTOR = "[data-fx-get],[data-fx-post],[data-fx-put],[data-fx-patch],[data-fx-delete]";
  var SWAP_MODES = {
    replace: true,
    inner: true,
    append: true,
    prepend: true,
    before: true,
    after: true,
    remove: true,
    none: true,
  };
  var pushedHistory = false;
  var loaded = new WeakSet();

  function verbOf(elt) {
    if (!elt || !elt.hasAttribute) return null;
    for (var i = 0; i < VERBS.length; i++) {
      if (elt.hasAttribute("data-fx-" + VERBS[i])) return VERBS[i];
    }
    return null;
  }

  function triggersOf(elt) {
    var raw = elt.getAttribute("data-fx-trigger");
    if (!raw || !raw.trim()) {
      var tag = elt.tagName;
      if (tag === "FORM") return ["submit"];
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return ["change"];
      return ["click"];
    }
    return raw.trim().split(/\s+/);
  }

  function findFx(start, eventName) {
    var node = start && start.nodeType === 1 ? start : start && start.parentElement;
    while (node && node !== document) {
      if (verbOf(node)) {
        return triggersOf(node).indexOf(eventName) !== -1 ? node : null;
      }
      node = node.parentElement;
    }
    return null;
  }

  function sameOrigin(url) {
    return (
      (url.protocol === "http:" || url.protocol === "https:") &&
      url.origin === window.location.origin
    );
  }

  function resolveRawUrl(elt, method) {
    var attr = elt.getAttribute && elt.getAttribute("data-fx-" + method);
    if (attr && attr.trim()) return attr.trim();
    if (elt.getAttribute) {
      var href = elt.getAttribute("href");
      if (href) return href;
      var action = elt.getAttribute("action");
      if (action) return action;
    }
    return window.location.href;
  }

  function resolveTarget(elt) {
    var spec = (elt.getAttribute && elt.getAttribute("data-fx-target")) || "this";
    if (spec === "this") return elt;
    if (spec.indexOf("closest ") === 0) {
      return elt.closest(spec.slice(8).trim());
    }
    try {
      return document.querySelector(spec);
    } catch (error) {
      return null;
    }
  }

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function csrfHeaderName() {
    var meta = document.querySelector('meta[name="csrf-header"]');
    return (meta && meta.getAttribute("content")) || "X-CSRFToken";
  }

  function dispatch(elt, name, detail, cancelable) {
    var event = new CustomEvent(name, {
      bubbles: true,
      cancelable: !!cancelable,
      detail: detail,
    });
    var host = elt && elt.isConnected ? elt : document;
    return host.dispatchEvent(event);
  }

  function dispatchDocument(name, detail) {
    document.dispatchEvent(new CustomEvent(name, { bubbles: true, detail: detail }));
  }

  function stripScripts(root) {
    if (!root || !root.querySelectorAll) return;
    var scripts = root.querySelectorAll("script");
    for (var i = scripts.length - 1; i >= 0; i--) {
      scripts[i].parentNode.removeChild(scripts[i]);
    }
  }

  function parseHTML(html) {
    var tpl = document.createElement("template");
    tpl.innerHTML = html == null ? "" : String(html);
    stripScripts(tpl.content);
    var oobs = Array.prototype.slice.call(tpl.content.querySelectorAll("template[data-fx-oob]"));
    oobs.forEach(function (node) {
      node.remove();
    });
    return { fragment: tpl.content, oobs: oobs };
  }

  function meaningful(nodes) {
    return nodes.filter(function (node) {
      if (node.nodeType === 1) return true;
      return node.nodeType === 3 && !!(node.textContent && node.textContent.trim());
    });
  }

  function focusReplacement(nodes) {
    var element = null;
    for (var i = 0; i < nodes.length; i++) {
      if (nodes[i].nodeType === 1) {
        element = nodes[i];
        break;
      }
    }
    if (!element) return;
    var selector =
      "a[href],button:not([disabled]),input:not([disabled]):not([type='hidden']),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex='-1'])";
    var chosen = element.matches(selector) ? element : element.querySelector(selector);
    var target = chosen || element;
    if (typeof target.focus === "function") {
      try {
        target.focus();
      } catch (error) {
        /* The replacement is not focusable. */
      }
    }
  }

  function focusWasInside(target) {
    var active = document.activeElement;
    if (!target || !active || active === document.body || active === document.documentElement) return false;
    return active === target || !!(target.contains && target.contains(active));
  }

  function applySwap(target, fragment, mode) {
    var nodes = Array.prototype.slice.call(fragment.childNodes);
    var active = document.activeElement;
    var inside = focusWasInside(target);
    var focusOnBody = !active || active === document.body || active === document.documentElement;
    // Disabling the focused control moves focus to the body before the response arrives.
    var shouldFocus =
      mode === "replace" && !!target && (inside || (!!target.__fxRestoreFocus && focusOnBody));
    if (mode === "none") return [];
    if (mode === "remove") {
      target.remove();
      return [];
    }
    if (mode === "inner") {
      if (target.replaceChildren) target.replaceChildren.apply(target, nodes);
      else {
        target.textContent = "";
        nodes.forEach(function (node) {
          target.appendChild(node);
        });
      }
    } else if (mode === "replace") {
      if (target.replaceWith) target.replaceWith.apply(target, nodes);
      else if (target.parentNode) {
        nodes.forEach(function (node) {
          target.parentNode.insertBefore(node, target);
        });
        target.parentNode.removeChild(target);
      }
    } else if (mode === "append") {
      if (target.append) target.append.apply(target, nodes);
      else nodes.forEach(function (node) {
        target.appendChild(node);
      });
    } else if (mode === "prepend") {
      if (target.prepend) target.prepend.apply(target, nodes);
      else {
        var first = target.firstChild;
        nodes.forEach(function (node) {
          target.insertBefore(node, first);
        });
      }
    } else if (mode === "before") {
      if (target.before) target.before.apply(target, nodes);
      else if (target.parentNode) {
        nodes.forEach(function (node) {
          target.parentNode.insertBefore(node, target);
        });
      }
    } else if (mode === "after") {
      if (target.after) target.after.apply(target, nodes);
      else if (target.parentNode) {
        var ref = target.nextSibling;
        nodes.forEach(function (node) {
          target.parentNode.insertBefore(node, ref);
        });
      }
    }
    if (shouldFocus) focusReplacement(nodes);
    return meaningful(nodes);
  }

  function applyOobs(oobs) {
    oobs.forEach(function (tpl) {
      var spec = tpl.getAttribute("data-fx-oob") || "";
      var idx = spec.indexOf(":");
      if (idx <= 0) return;
      var mode = spec.slice(0, idx).trim();
      var selector = spec.slice(idx + 1).trim();
      if (!SWAP_MODES[mode]) return;
      var target;
      try {
        target = document.querySelector(selector);
      } catch (error) {
        return;
      }
      if (!target) return;
      stripScripts(tpl.content);
      applySwap(target, tpl.content, mode);
    });
  }

  function lockControl(node, controls) {
    if (!node.hasAttribute("data-fx-locked")) {
      if (node.disabled) node.__fxWasDisabled = true;
      node.disabled = true;
      node.setAttribute("data-fx-locked", "");
    }
    controls.push(node);
  }

  function setBusy(elt, target, on) {
    if (on) {
      if (elt.classList) elt.classList.add("fx-loading");
      if (elt.hasAttribute && elt.hasAttribute("data-fx-disable")) {
        elt.__fxBusy = true;
        var controls = [];
        if (elt.matches && elt.matches("button,input,select,textarea,fieldset")) lockControl(elt, controls);
        if (elt.querySelectorAll) {
          elt.querySelectorAll("button,input,select,textarea,fieldset").forEach(function (node) {
            lockControl(node, controls);
          });
        }
        elt.__fxControls = controls;
      }
      var indicator = elt.getAttribute && elt.getAttribute("data-fx-indicator");
      if (indicator) {
        try {
          document.querySelectorAll(indicator).forEach(function (node) {
            node.classList.add("fx-loading");
          });
        } catch (error) {
          /* Ignore a bad indicator selector. */
        }
      }
      if (target && target.setAttribute) {
        if (!target.__fxBusyOwned) {
          target.__fxPrevBusy = target.getAttribute("aria-busy");
          target.__fxBusyOwned = true;
        }
        target.setAttribute("aria-busy", "true");
      }
      return;
    }
    if (elt.classList) elt.classList.remove("fx-loading");
    (elt.__fxControls || []).forEach(function (node) {
      node.removeAttribute("data-fx-locked");
      if (!node.__fxWasDisabled) node.disabled = false;
      delete node.__fxWasDisabled;
    });
    delete elt.__fxControls;
    delete elt.__fxBusy;
    var indicatorOff = elt.getAttribute && elt.getAttribute("data-fx-indicator");
    if (indicatorOff) {
      try {
        document.querySelectorAll(indicatorOff).forEach(function (node) {
          node.classList.remove("fx-loading");
        });
      } catch (error) {
        /* Ignore a bad indicator selector. */
      }
    }
    if (target && target.__fxBusyOwned && target.isConnected) {
      if (target.__fxPrevBusy == null) target.removeAttribute("aria-busy");
      else target.setAttribute("aria-busy", target.__fxPrevBusy);
      delete target.__fxBusyOwned;
      delete target.__fxPrevBusy;
    }
  }

  function addInclude(elt, fields) {
    var include = elt.getAttribute && elt.getAttribute("data-fx-include");
    if (!include || !include.trim()) return;
    var trimmed = include.trim();
    if (trimmed.charAt(0) === "{") {
      var obj = JSON.parse(trimmed);
      Object.keys(obj).forEach(function (key) {
        fields.push([key, obj[key] == null ? "" : String(obj[key])]);
      });
      return;
    }
    document.querySelectorAll(trimmed).forEach(function (node) {
      var name = node.getAttribute("name") || node.id;
      if (!name) return;
      var tag = node.tagName;
      if (tag === "INPUT" && (node.type === "checkbox" || node.type === "radio") && !node.checked) return;
      var value = "";
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") value = node.value;
      else if (node.hasAttribute("data-value")) value = node.getAttribute("data-value") || "";
      else value = (node.textContent || "").trim();
      fields.push([name, value]);
    });
  }

  function buildRequest(elt, method, url) {
    var fields = [];
    if (elt.tagName === "FORM") {
      var existing = new FormData(elt);
      existing.forEach(function (value, key) {
        fields.push([key, value]);
      });
    }
    addInclude(elt, fields);
    var headers = {
      "X-FX-Request": "true",
      "X-FX-Current-URL": window.location.pathname + window.location.search,
      Accept: "text/html",
    };
    var targetSpec = elt.getAttribute && elt.getAttribute("data-fx-target");
    if (targetSpec) headers["X-FX-Target"] = targetSpec;
    var triggerId = elt.id || (elt.getAttribute && elt.getAttribute("name")) || "";
    if (triggerId) headers["X-FX-Trigger"] = triggerId;
    var mutating = method === "POST" || method === "PUT" || method === "PATCH" || method === "DELETE";
    if (mutating) {
      var token = csrfToken();
      if (token) headers[csrfHeaderName()] = token;
    }
    if (method === "GET" || method === "HEAD") {
      fields.forEach(function (pair) {
        if (typeof pair[1] === "string") url.searchParams.append(pair[0], pair[1]);
      });
      return { url: url, headers: headers, body: null };
    }
    var body = null;
    if (fields.length) {
      body = new FormData();
      fields.forEach(function (pair) {
        body.append(pair[0], pair[1]);
      });
    }
    return { url: url, headers: headers, body: body };
  }

  function normalizeBody(body) {
    if (body == null) return null;
    if (typeof FormData !== "undefined" && body instanceof FormData) return body;
    if (typeof URLSearchParams !== "undefined" && body instanceof URLSearchParams) return body;
    if (typeof body === "string") return body;
    if (typeof body === "object") {
      var formData = new FormData();
      Object.keys(body).forEach(function (key) {
        formData.append(key, body[key] == null ? "" : body[key]);
      });
      return formData;
    }
    return body;
  }

  function finishSideEffects(elt, response, requestUrl) {
    var title = response.headers.get("X-FX-Title");
    if (title) document.title = title;
    var push = response.headers.get("X-FX-Push-URL");
    if (!push && elt.getAttribute) {
      var attr = elt.getAttribute("data-fx-push-url");
      if (attr === "true") push = requestUrl;
      else if (attr) push = attr;
    }
    if (push && response.ok) {
      try {
        var pushUrl = new URL(push, window.location.href);
        if (sameOrigin(pushUrl)) {
          var next = pushUrl.pathname + pushUrl.search + pushUrl.hash;
          var current = window.location.pathname + window.location.search + window.location.hash;
          if (next !== current) {
            window.history.pushState({ fx: true }, "", next);
            pushedHistory = true;
          }
        }
      } catch (error) {
        /* Ignore a push URL the browser cannot parse. */
      }
    }
    var raw = response.headers.get("X-FX-Trigger");
    if (!raw) return;
    var data = null;
    try {
      data = JSON.parse(raw);
    } catch (error) {
      data = null;
    }
    if (data && typeof data === "object" && !Array.isArray(data)) {
      Object.keys(data).forEach(function (name) {
        dispatchDocument(name, data[name]);
      });
      return;
    }
    dispatchDocument(raw, null);
  }

  function handleResponse(elt, response, requestUrl, target, swap) {
    var redirectTo = response.headers.get("X-FX-Redirect");
    if (redirectTo) {
      var dest;
      try {
        dest = new URL(redirectTo, window.location.href);
      } catch (error) {
        dispatch(elt, "fx:error", { elt: elt, error: error, response: response, status: response.status, target: target });
        return "error";
      }
      if (!sameOrigin(dest)) {
        dispatch(elt, "fx:error", {
          elt: elt,
          error: new Error("Cross-origin redirect refused"),
          response: response,
          status: response.status,
          target: target,
        });
        return "error";
      }
      window.location.assign(dest.href);
      return "ok";
    }
    if ((response.headers.get("X-FX-Refresh") || "").toLowerCase() === "true") {
      window.location.reload();
      return "ok";
    }
    return response.text().then(function (html) {
      var mode = response.headers.get("X-FX-Swap") || swap;
      var retarget = response.headers.get("X-FX-Retarget");
      var liveTarget = target;
      if (retarget) {
        try {
          liveTarget = document.querySelector(retarget);
        } catch (error) {
          liveTarget = null;
        }
        if (!liveTarget) {
          dispatch(elt, "fx:error", {
            elt: elt,
            error: new Error("Retarget not found: " + retarget),
            response: response,
            status: response.status,
            target: target,
          });
          return "error";
        }
      }
      if (!SWAP_MODES[mode]) {
        dispatch(elt, "fx:error", {
          elt: elt,
          error: new Error("Unknown fx swap mode: " + mode),
          response: response,
          status: response.status,
          target: liveTarget,
        });
        return "error";
      }
      var parsed = parseHTML(html);
      var hasContent = parsed.fragment.childNodes.length > 0 || parsed.oobs.length > 0;
      if (mode !== "remove" && !hasContent) {
        finishSideEffects(elt, response, requestUrl);
        if (!response.ok) {
          dispatch(elt, "fx:error", { elt: elt, response: response, status: response.status, target: liveTarget });
          return "error";
        }
        return "ok";
      }
      if (!dispatch(elt, "fx:before-swap", { elt: elt, target: liveTarget, swap: mode, html: html, response: response }, true)) {
        if (!response.ok) {
          dispatch(elt, "fx:error", { elt: elt, response: response, status: response.status, target: liveTarget });
          return "error";
        }
        return "cancelled";
      }
      applyOobs(parsed.oobs);
      var nodes = applySwap(liveTarget, parsed.fragment, mode) || [];
      dispatchDocument("fx:after-swap", { elt: elt, target: liveTarget, nodes: nodes, swap: mode, response: response });
      finishSideEffects(elt, response, requestUrl);
      if (!response.ok) {
        dispatch(elt, "fx:error", {
          elt: elt,
          response: response,
          status: response.status,
          target: liveTarget,
          nodes: nodes,
        });
        return "error";
      }
      return "ok";
    });
  }

  function perform(elt, options) {
    options = options || {};
    var method = String(options.method || verbOf(elt) || "get").toUpperCase();
    var url;
    try {
      url = new URL(options.url || resolveRawUrl(elt, method.toLowerCase()), window.location.href);
    } catch (error) {
      dispatch(elt, "fx:error", { elt: elt, error: error, status: 0 });
      return Promise.resolve("error");
    }
    if (!sameOrigin(url)) {
      dispatch(elt, "fx:error", {
        elt: elt,
        error: new Error("Cross-origin request refused"),
        status: 0,
        url: url.href,
      });
      return Promise.resolve("error");
    }
    if (elt.hasAttribute && elt.hasAttribute("data-fx-confirm")) {
      var message = elt.getAttribute("data-fx-confirm") || "Continue?";
      if (!window.confirm(message)) return Promise.resolve("cancelled");
    }
    var swap = options.swap || (elt.getAttribute && elt.getAttribute("data-fx-swap")) || "inner";
    var target = null;
    if (options.target != null) {
      target = typeof options.target === "string" ? document.querySelector(options.target) : options.target;
      if (!target) {
        dispatch(elt, "fx:error", { elt: elt, error: new Error("Target not found"), status: 0 });
        return Promise.resolve("error");
      }
    } else {
      target = resolveTarget(elt);
      if (!target) {
        dispatch(elt, "fx:error", { elt: elt, error: new Error("Target not found"), status: 0 });
        return Promise.resolve("error");
      }
    }
    if (!dispatch(elt, "fx:before-request", { elt: elt, url: url.href, method: method, target: target, swap: swap }, true)) {
      return Promise.resolve("cancelled");
    }
    var disable = !!(elt.hasAttribute && elt.hasAttribute("data-fx-disable"));
    if (disable && elt.__fxBusy) return Promise.resolve("cancelled");
    if (!disable && target.__fxAbort) target.__fxAbort.abort();

    var controller = new AbortController();
    var generation = (target.__fxGen || 0) + 1;
    target.__fxGen = generation;
    target.__fxAbort = controller;

    var built;
    try {
      built = buildRequest(elt, method, url);
    } catch (error) {
      if (target.__fxAbort === controller) delete target.__fxAbort;
      dispatch(elt, "fx:error", { elt: elt, error: error, target: target, status: 0 });
      return Promise.resolve("error");
    }
    if (options.headers) {
      Object.keys(options.headers).forEach(function (key) {
        built.headers[key] = options.headers[key];
      });
    }
    if (options.body != null) built.body = normalizeBody(options.body);

    if (swap === "replace" && focusWasInside(target)) target.__fxRestoreFocus = true;
    setBusy(elt, target, true);
    var requestUrl = built.url.toString();
    return fetch(requestUrl, {
      method: method,
      headers: built.headers,
      body: method === "GET" || method === "HEAD" ? null : built.body,
      signal: controller.signal,
      credentials: "same-origin",
      cache: "no-store",
    })
      .then(function (response) {
        return handleResponse(elt, response, requestUrl, target, swap);
      })
      .catch(function (error) {
        if (error && error.name === "AbortError") return "aborted";
        dispatch(elt, "fx:error", { elt: elt, error: error, target: target, status: 0 });
        return "error";
      })
      .finally(function () {
        if (target.__fxGen !== generation) return;
        if (target.__fxAbort === controller) delete target.__fxAbort;
        setBusy(elt, target, false);
      });
  }

  function arm(elt) {
    var triggers = triggersOf(elt);
    if (triggers.indexOf("revealed") !== -1) revealed.observe(elt);
    if (triggers.indexOf("load") !== -1 && !loaded.has(elt)) {
      loaded.add(elt);
      perform(elt);
    }
  }

  function scan(root) {
    if (!root || root.nodeType !== 1 || !root.matches) return;
    if (root.matches(VERB_SELECTOR)) arm(root);
    root.querySelectorAll(VERB_SELECTOR).forEach(arm);
  }

  var revealed = new IntersectionObserver(
    function (entries) {
      entries.forEach(function (entry) {
        var elt = entry.target;
        if (!entry.isIntersecting) {
          delete elt.__fxHold;
          return;
        }
        if (elt.__fxHold || elt.__fxRevealBusy) return;
        elt.__fxRevealBusy = true;
        revealed.unobserve(elt);
        perform(elt).then(function (result) {
          elt.__fxRevealBusy = false;
          if (!elt.isConnected) return;
          if (result !== "ok") {
            elt.__fxHold = true;
            revealed.observe(elt);
          }
        });
      });
    },
    { threshold: 0.01 }
  );

  document.addEventListener("click", function (event) {
    if (event.defaultPrevented) return;
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    var elt = findFx(event.target, "click");
    if (!elt || elt.tagName === "FORM") return;
    event.preventDefault();
    perform(elt);
  });

  document.addEventListener("submit", function (event) {
    var elt = findFx(event.target, "submit");
    if (!elt) return;
    event.preventDefault();
    perform(elt);
  });

  document.addEventListener("change", function (event) {
    var elt = findFx(event.target, "change");
    if (!elt) return;
    perform(elt);
  });

  window.addEventListener("popstate", function () {
    if (pushedHistory) window.location.reload();
  });

  var observer = new MutationObserver(function (mutations) {
    for (var i = 0; i < mutations.length; i++) {
      var added = mutations[i].addedNodes;
      for (var j = 0; j < added.length; j++) {
        if (added[j].nodeType === 1) scan(added[j]);
      }
    }
  });
  observer.observe(document.documentElement, { childList: true, subtree: true });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      scan(document.documentElement);
    });
  } else {
    scan(document.documentElement);
  }

  function request(url, options) {
    options = options || {};
    var source = options.source;
    if (!source) {
      source = document.createElement("a");
      var verb = String(options.method || "get").toLowerCase();
      if (VERBS.indexOf(verb) === -1) verb = "get";
      source.setAttribute("data-fx-" + verb, url);
    }
    return perform(source, {
      url: url,
      method: options.method,
      target: options.target,
      swap: options.swap,
      headers: options.headers,
      body: options.body,
    });
  }

  function swap(target, html, mode) {
    var elt = typeof target === "string" ? document.querySelector(target) : target;
    if (!elt) throw new Error("fx target not found");
    mode = mode || "inner";
    if (!SWAP_MODES[mode]) throw new Error("Unknown fx swap mode: " + mode);
    var text = html == null ? "" : String(html);
    var parsed = parseHTML(text);
    if (!dispatch(elt, "fx:before-swap", { elt: elt, target: elt, swap: mode, html: text }, true)) return [];
    applyOobs(parsed.oobs);
    var nodes = applySwap(elt, parsed.fragment, mode) || [];
    dispatchDocument("fx:after-swap", { elt: elt, target: elt, nodes: nodes, swap: mode });
    return nodes;
  }

  window.fx = {
    __fragments: true,
    version: VERSION,
    request: request,
    swap: swap,
  };
})();
