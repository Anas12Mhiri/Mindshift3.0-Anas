import asyncio
import os
import re
import shutil
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from app import main
from app.config import BASE_DIR
from app.services import router


@pytest.fixture
def live_api(database, fake_providers, monkeypatch):
    original_execute = router._execute

    async def delayed_execute(*args):
        await asyncio.sleep(1.0)
        return await original_execute(*args)

    monkeypatch.setattr(router, "_execute", delayed_execute)
    server = uvicorn.Server(uvicorn.Config(main.app, log_level="error", loop="asyncio"))
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()


def chromium_path():
    chrome = Path("/opt/google/chrome/chrome")
    return os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or shutil.which("chromium") or (
        str(chrome) if chrome.is_file() else None
    )


@pytest.fixture
def browser():
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch(executable_path=chromium_path(), args=["--disable-dev-shm-usage"])
        yield instance
        instance.close()


def open_router(page, api):
    page.add_init_script(f"""
        localStorage.setItem('ecoroute:backendUrl', '{api}/api/v1');
        localStorage.setItem('ecoroute:liveMode', 'true');
        localStorage.setItem('ecoroute:runs', JSON.stringify([{{prompt: 'old-private-9f22'}}]));
        localStorage.setItem('ecoroute:lastLiveRun', JSON.stringify({{text: 'old-private-9f22'}}));
    """)
    page.goto((BASE_DIR.parent / "frontend/app.html").as_uri() + "#router")
    expect(page.locator("#routerModeBadge")).to_have_text("Live data")


def test_footprint_toast_precedes_answer_and_can_be_inspected(browser, live_api):
    page = browser.new_page(viewport={"width": 1180, "height": 850})
    open_router(page, live_api)
    page.clock.install()
    page.locator("#promptInput").fill("Translate my private phrase 97fb into French.")
    page.evaluate("""
        () => {
            const toast = document.querySelector('#impactToast');
            const start = performance.now();
            const observer = new MutationObserver(() => {
                if (!toast.hidden) {
                    window.footprintTiming = {ms: performance.now() - start,
                        answerVisible: !!document.querySelector('#routerResult .answer-box')};
                    observer.disconnect();
                }
            });
            observer.observe(toast, {attributeFilter: ['hidden']});
            document.querySelector('#routerForm').requestSubmit();
        }
    """)
    toast = page.locator("#impactToast")
    expect(toast).to_be_visible()
    timing = page.evaluate("window.footprintTiming")
    assert timing["ms"] < 500, timing
    assert not timing["answerVisible"], timing
    expect(toast).to_contain_text("Vous avez consommé ≈")
    expect(toast).to_contain_text("Sobre et rapide")
    expect(toast).to_contain_text("ampoule LED")
    expect(page.locator("#routerResult .answer-box")).to_be_visible()
    expect(page.locator("#impactSession")).to_contain_text(re.compile(r"Session.*Wh.*mL"))
    assert page.evaluate("JSON.stringify(localStorage)").find("97fb") == -1
    assert page.evaluate("JSON.stringify(localStorage)").find("old-private-9f22") == -1

    toast.get_by_role("button", name="En savoir plus").click()
    details = page.get_by_role("dialog")
    expect(details).to_contain_text("estimation", ignore_case=True)
    expect(details.locator("#impactRange")).to_contain_text("Wh")
    details.get_by_text("Comment ça marche", exact=True).click()
    expect(details.locator("#impactFigure")).to_be_visible()
    expect(details.locator("#impactChartCaption")).to_contain_text("Llama 3.1 8B")
    assert details.locator("#impactChartLegend li").count() == 4
    details.get_by_role("button", name="Fermer").click()
    toast.hover()
    page.clock.fast_forward(9000)
    expect(toast).to_be_visible()
    page.mouse.move(10, 10)
    page.locator("#promptInput").focus()
    page.clock.fast_forward(8001)
    expect(toast).to_be_hidden()
    page.close()


def test_chat_continues_when_estimation_is_unavailable(browser, live_api):
    page = browser.new_page(viewport={"width": 390, "height": 800}, color_scheme="dark", reduced_motion="reduce")
    page.route("**/api/estimate", lambda request: request.abort())
    open_router(page, live_api)
    page.locator("#promptInput").fill("Translate this simple example into French.")
    page.locator("#routerForm").evaluate("(form) => form.requestSubmit()")
    expect(page.locator("#routerResult .answer-box")).to_be_visible()
    toast = page.locator("#impactToast")
    expect(toast).to_be_visible()
    assert toast.bounding_box()["width"] == 390
    assert toast.evaluate("(el) => getComputedStyle(el).animationName") == "none"
    assert toast.evaluate("(el) => getComputedStyle(el).colorScheme") == "dark"
    toast.get_by_role("button", name="Fermer").click()
    expect(toast).to_be_hidden()
    page.close()
