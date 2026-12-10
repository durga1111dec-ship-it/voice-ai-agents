"""End-to-end test of the standalone demo page in a real (headless) Chromium."""
import os

import pytest

from build import build_html

pw = pytest.importorskip("playwright.sync_api")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "tests", "screenshots")


@pytest.fixture(scope="module")
def page():
    os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
    path = os.path.join(ROOT, "dist", "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(build_html())
    os.makedirs(SHOTS, exist_ok=True)
    with pw.sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
        pg.goto("file://" + path)
        pg.uncheck("#voiceOn")              # headless has no audio; typed turns only
        pg.errors = errors
        pg.browser_ref = browser
        yield pg
        browser.close()


def say(pg, text):
    pg.fill("#sayInput", text)
    pg.click("#sendBtn")


def last_agent_msg(pg):
    return pg.locator(".msg.agent").last.inner_text()


def test_real_estate_typed_call(page):
    page.click("button.agent-card[data-id=real_estate]")
    page.click("#startBtn")
    page.wait_for_selector(".msg.agent")
    assert "Skyline Realty" in last_agent_msg(page)
    for t in ["Hi, I'm John Carter and I'm looking to buy a house", "Austin, around South Congress",
              "about four hundred fifty thousand", "as soon as possible", "yes, pre-approved",
              "five one two, five five five, zero one nine eight"]:
        say(page, t)
    page.wait_for_function("document.querySelector('.msg.agent:last-child').textContent.includes('Is that correct')")
    assert page.locator('#fields b[data-key="budget"]').inner_text() == "$450,000"
    assert page.locator('#fields b[data-key="phone"]').inner_text() == "(512) 555-0198"
    say(page, "yes that's right")
    page.wait_for_selector("#result.show")
    assert page.get_attribute("#result", "data-outcome") == "hot"
    assert "score 90" in page.inner_text("#result").lower()
    assert page.inner_text("#status") == "Call ended"
    page.screenshot(path=os.path.join(SHOTS, "real_estate_call.png"), full_page=True)


def test_home_services_emergency_demo_button(page):
    page.click("button.agent-card[data-id=home_services]")
    assert page.inner_text("#agentName") == "Max"
    page.click("#demoBtn")
    page.wait_for_selector("#result.show", timeout=15000)
    assert page.get_attribute("#result", "data-outcome") == "emergency"
    assert page.locator('#fields b[data-key="service"]').inner_text() == "plumbing repair"
    # emergency path hides the appointment-time field
    assert page.locator('#fields b[data-key="slot"]').count() == 0
    page.screenshot(path=os.path.join(SHOTS, "home_services_emergency.png"), full_page=True)


def test_gas_safety_and_restart(page):
    page.click("#startBtn")
    page.wait_for_selector(".msg.agent")
    say(page, "I think I smell gas")
    page.wait_for_selector("#result.show")
    assert page.get_attribute("#result", "data-outcome") == "safety"
    assert "911" in last_agent_msg(page)
    assert page.is_disabled("#sayInput")


def test_end_call_button(page):
    page.click("#startBtn")
    page.wait_for_selector(".msg.agent")
    page.click("#endBtn")
    assert "Call ended by caller" in page.inner_text("#transcript")
    assert page.is_enabled("#startBtn")


def test_mobile_layout(page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.click("button.agent-card[data-id=real_estate]")
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= 392, "no horizontal scroll on phones"
    page.screenshot(path=os.path.join(SHOTS, "mobile.png"), full_page=True)
    page.set_viewport_size({"width": 1280, "height": 900})


def test_no_js_errors(page):
    assert page.errors == []


FAKE_HOST = """
window.__spoken = [];
const fakeDict = { _f: null, _s: null, _p: null,
  onFinal(f) { this._f = f; }, onPartial(f) { this._p = f; }, onState(f) { this._s = f; },
  start() { this._s({ state: 'listening' }); return Promise.resolve(); },
  stop() { this._s({ state: 'idle', reason: 'stopped' }); return Promise.resolve(); } };
const fakeTts = { speak(t) { window.__spoken.push(t); return Promise.resolve(); }, stop() {} };
window.__dict = fakeDict;
window.VoiceHost = { use: (n) => Promise.resolve(n === 'dictation' ? fakeDict : n === 'tts' ? fakeTts : null) };
"""


def test_host_voice_adapter_path(page):
    """With a host voice adapter present, the page uses its tts + dictation (mocked here)."""
    path = os.path.join(ROOT, "dist", "index.html")
    if True:
        b = page.browser_ref.new_context()
        pg = b.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.add_init_script(FAKE_HOST)
        pg.goto("file://" + path)
        pg.wait_for_function("!document.getElementById('talkBtn').hidden")
        pg.click("#startBtn")
        pg.wait_for_function("window.__spoken.length >= 1")
        assert "Skyline Realty" in pg.evaluate("window.__spoken[0]")
        pg.click("#talkBtn")
        assert pg.inner_text("#talkBtn") == "Stop & send"
        pg.evaluate("window.__dict._f({text: \"Hi, I'm Raj and I want to sell\"})")
        pg.click("#talkBtn")                          # stop -> sends the dictated words
        pg.wait_for_function("window.__spoken.length >= 2")
        assert "city or neighborhood" in pg.evaluate("window.__spoken[1]")
        assert pg.locator('#fields b[data-key="intent"]').inner_text() == "selling"
        assert errors == []
        b.close()
