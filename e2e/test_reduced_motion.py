"""
Reduced-motion smoke tests in a real browser.

jsdom cannot apply `:root[data-motion=...]` rules or evaluate
prefers-reduced-motion against a real style engine, and the Vitest tests mock
matchMedia outright — so the two things that actually broke in #81 are only
observable here:

1. the Preferences Motion setting lands as `data-motion` on <html> (not on
   the app wrapper div) and gates the ambient animation's computed style;
2. an OS-level prefers-reduced-motion: reduce disables that same animation
   even when the in-app preference stays "full".

What is deliberately NOT asserted: morphs/transitions being *instant*.
Those are timing assertions and flaky in CI; the MotionConfig wiring behind
them is covered by the Vitest hook tests (src/lib/motion.test.tsx).
"""

import pytest_asyncio
from conftest import CHROMIUM_PATH, E2E_BROWSER, PASSWORD, USERNAME


async def _data_motion(page):
    return await page.evaluate("() => document.documentElement.getAttribute('data-motion')")


async def _ambient_animation_name(page):
    # The breathing halo is a ::before on the app wrapper (.ambient-default).
    return await page.evaluate(
        """() => {
            const el = document.querySelector('.ambient-default');
            return el ? getComputedStyle(el, '::before').animationName : null;
        }"""
    )


async def test_motion_preference_sets_data_motion_on_html_and_gates_css(page, base_url):
    await page.goto(f"{base_url}/preferences", wait_until="networkidle")
    await page.wait_for_timeout(250)

    # Fresh browser profile: the preference defaults to "full", which removes
    # the attribute, and the ambient animation runs.
    assert await _data_motion(page) is None
    assert await _ambient_animation_name(page) == "ach-ambient-breathe"

    # The Motion row is the first segmented group on the page (the Game
    # backdrop row shares the "Full"/"Off" labels, so scope to the first).
    motion_group = page.locator('[role="group"]').first

    await motion_group.get_by_role("button", name="Reduced").click()
    await page.wait_for_function(
        "() => document.documentElement.getAttribute('data-motion') === 'reduced'"
    )
    assert await _ambient_animation_name(page) == "none"

    await motion_group.get_by_role("button", name="Off").click()
    await page.wait_for_function(
        "() => document.documentElement.getAttribute('data-motion') === 'off'"
    )
    assert await _ambient_animation_name(page) == "none"

    await motion_group.get_by_role("button", name="Full").click()
    await page.wait_for_function(
        "() => document.documentElement.getAttribute('data-motion') === null"
    )
    assert await _ambient_animation_name(page) == "ach-ambient-breathe"

    # An OS-level change mid-session is picked up live even with the in-app
    # preference at "full": the attribute appears/disappears with the media
    # query and the ambient gate follows.
    await page.emulate_media(reduced_motion="reduce")
    await page.wait_for_function(
        "() => document.documentElement.getAttribute('data-motion') === 'reduced'"
    )
    assert await _ambient_animation_name(page) == "none"
    await page.emulate_media(reduced_motion="no-preference")
    await page.wait_for_function(
        "() => document.documentElement.getAttribute('data-motion') === null"
    )
    assert await _ambient_animation_name(page) == "ach-ambient-breathe"


@pytest_asyncio.fixture
async def page_os_reduced(base_url):
    """A logged-in page in a context emulating OS prefers-reduced-motion: reduce."""
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        if E2E_BROWSER == "firefox":
            browser = await p.firefox.launch()
        else:
            kwargs = {"executable_path": CHROMIUM_PATH} if CHROMIUM_PATH else {}
            browser = await p.chromium.launch(**kwargs)
        try:
            context = await browser.new_context(
                viewport={"width": 1280, "height": 900}, reduced_motion="reduce"
            )
            await context.request.post(
                f"{base_url}/api/auth/login",
                data={"username": USERNAME, "password": PASSWORD},
            )
            page = await context.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            await page.goto(base_url, wait_until="networkidle")
            await page.wait_for_timeout(500)
            yield page
            assert not errors, f"the page raised: {errors}"
        finally:
            await browser.close()


async def test_os_reduced_motion_disables_ambient_without_in_app_preference(page_os_reduced):
    page = page_os_reduced
    # The emulation is really on and the in-app preference is still "full";
    # the OS media query folds into data-motion="reduced" on <html>, which is
    # what gates the ambient animation here.
    assert await page.evaluate("() => matchMedia('(prefers-reduced-motion: reduce)').matches") is True
    assert await _data_motion(page) == "reduced"
    assert await _ambient_animation_name(page) == "none"
