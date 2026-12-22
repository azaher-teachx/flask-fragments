"""Browser tests for fx.js against the example feed."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect, sync_playwright

from conftest import load_example


@pytest.fixture(scope="module")
def feed():
    from werkzeug.serving import make_server

    module = load_example()
    app = module.create_app()
    server = make_server("127.0.0.1", 0, app, threaded=True)
    import threading

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield {"app": app, "module": module, "url": f"http://127.0.0.1:{server.server_port}"}
    finally:
        server.shutdown()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright_ctx:
        launched = playwright_ctx.chromium.launch(args=["--disable-dev-shm-usage"])
        try:
            yield launched
        finally:
            launched.close()


@pytest.fixture
def page(feed, browser):
    feed["module"].reset_memes(feed["app"])
    context = browser.new_context(viewport={"width": 900, "height": 520})
    tab = context.new_page()
    tab.set_default_timeout(8000)
    try:
        yield tab
    finally:
        context.close()


def test_infinite_scroll_and_author_hook(page, feed):
    page.goto(feed["url"] + "/")
    expect(page.locator(".meme-card")).to_have_count(5)
    expect(page.locator(".author.styled")).to_have_count(5)
    page.locator(".load-more").scroll_into_view_if_needed()
    expect(page.locator(".meme-card")).to_have_count(10)
    expect(page.locator(".author.styled")).to_have_count(10)
    page.locator(".load-more").scroll_into_view_if_needed()
    expect(page.locator(".meme-card")).to_have_count(12)
    expect(page.locator(".load-more")).to_have_count(0)
    expect(page.locator(".author.styled")).to_have_count(12)


def test_like_login_toggle_focus_and_events(page, feed):
    page.goto(feed["url"] + "/")
    page.evaluate(
        """() => {
          window.__events = [];
          for (const name of ["fx:before-request", "fx:before-swap", "fx:after-swap", "meme:liked"]) {
            document.addEventListener(name, () => window.__events.push(name));
          }
        }"""
    )
    page.locator(".like-btn").first.click()
    page.wait_for_url("**/login**")
    expect(page.locator("#messages-container")).to_contain_text(
        "Please log in to start liking memes!"
    )
    page.locator("#name").fill("Ada")
    page.locator("form.login button").click()
    page.wait_for_url(feed["url"] + "/")
    expect(page.locator("#total-likes")).to_have_text("0")

    page.evaluate(
        """() => {
          window.__events = [];
          for (const name of ["fx:before-request", "fx:before-swap", "fx:after-swap", "meme:liked"]) {
            document.addEventListener(name, () => window.__events.push(name));
          }
        }"""
    )
    page.locator(".like-btn").first.click()
    expect(page.locator("#total-likes")).to_have_text("1")
    expect(page.locator(".like-btn").first).to_contain_text("9 likes")
    focused = page.evaluate(
        "() => !!(document.activeElement && document.activeElement.classList.contains('like-btn'))"
    )
    assert focused
    events = page.evaluate("() => window.__events")
    assert events[:3] == ["fx:before-request", "fx:before-swap", "fx:after-swap"]
    assert "meme:liked" in events

    page.locator(".like-btn").first.click()
    expect(page.locator("#total-likes")).to_have_text("0")
    expect(page.locator(".like-btn").first).to_contain_text("8 likes")


def test_search_pushes_url_and_filters(page, feed):
    page.goto(feed["url"] + "/")
    page.locator("#q").fill("cat")
    page.locator("form.search button").click()
    expect(page.locator(".meme-card")).to_have_count(3)
    assert "q=cat" in page.url


def test_script_tags_do_not_run(page, feed):
    page.goto(feed["url"] + "/lab")
    page.evaluate("() => { window.__fxScriptRan = false; }")
    page.locator("#script-btn").click()
    expect(page.locator("#safe")).to_have_text("swapped")
    assert page.evaluate("() => window.__fxScriptRan") is False
    expect(page.locator("#script-out script")).to_have_count(0)
    ran = page.evaluate(
        """() => {
          window.__fxScriptRan = false;
          window.fx.swap("#script-out", '<p id="safe">again</p><script>window.__fxScriptRan = true;</script>');
          return window.__fxScriptRan;
        }"""
    )
    assert ran is False
    expect(page.locator("#safe")).to_have_text("again")


def test_confirm_cancel_cross_origin_load_and_abort(page, feed):
    page.goto(feed["url"] + "/lab")
    expect(page.locator("#load-out")).to_have_text("ping load")

    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("#confirm-btn").click()
    expect(page.locator("#confirm-out")).to_be_empty()

    page.evaluate(
        """() => {
          window.__fxErr = 0;
          document.addEventListener("fx:error", () => { window.__fxErr += 1; });
        }"""
    )
    page.locator("#cross-btn").click()
    page.wait_for_function("() => window.__fxErr >= 1")
    assert "example.com" not in page.url

    page.locator("#ping-a").click()
    page.locator("#ping-b").click()
    expect(page.locator("#ping-out")).to_have_text("ping 2")
    page.wait_for_timeout(1200)
    expect(page.locator("#ping-out")).to_have_text("ping 2")


def test_loading_state_and_missing_meme_message(page, feed):
    page.goto(feed["url"] + "/login")
    page.locator("#name").fill("Ada")
    page.locator("form.login button").click()
    page.goto(feed["url"] + "/lab")
    page.locator("#ping-slow").click()
    expect(page.locator("#ping-out")).to_have_attribute("aria-busy", "true")
    expect(page.locator("#spinner")).to_have_class("fx-loading")
    expect(page.locator("#ping-out")).to_have_text("ping slow")
    expect(page.locator("#ping-out")).not_to_have_attribute("aria-busy", "true")

    page.locator("#missing-like").click()
    expect(page.locator("#messages-container")).to_contain_text("Unable to locate meme")


def test_form_works_without_javascript(feed, browser):
    feed["module"].reset_memes(feed["app"])
    context = browser.new_context(java_script_enabled=False, viewport={"width": 900, "height": 700})
    page = context.new_page()
    try:
        page.goto(feed["url"] + "/")
        page.locator(".like-btn").first.click()
        page.wait_for_url("**/login**")
        expect(page.locator("#messages-container")).to_contain_text("Please log in")
        page.locator("#name").fill("Ada")
        page.locator("form.login button").click()
        page.locator(".like-btn").first.click()
        expect(page.locator(".like-btn").first).to_contain_text("9 likes")
        page.locator(".load-more").click()
        expect(page.locator(".meme-card").first).to_have_attribute("data-id", "7")
    finally:
        context.close()
