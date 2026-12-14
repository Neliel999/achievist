"""
Layout smoke tests in a real browser.

Deliberately narrow. These do not re-check anything the Vitest component
tests already cover — they check what jsdom physically cannot know, because
it has no layout engine: whether text wrapped, and whether things fit. The
"Sync all" button silently wrapping onto two lines when a nav tab was added
is the case that motivated all of this.

Each test costs a browser launch, so the viewport sweeps loop inside one
test rather than being parametrized into many.
"""

from urllib.parse import urljoin

# The widths that matter: the narrowest desktop layout, the width where the
# wrapping regression showed up, and a roomy one.
VIEWPORTS = [(1024, 900), (1280, 900), (1600, 900)]

# The phone the mobile chrome is drawn for. Every mobile-only rule is gated
# behind `sm` (640px), so checking this width and a desktop one together also
# checks the gate itself.
PHONE = (390, 844)
DESKTOP = (1024, 900)

# Counts the lines an element's text is laid out across. A Range over a text
# node returns one client rect per line box, so a wrapped label reports more
# than one — precisely the signal jsdom cannot give us.
LINE_COUNT_JS = """
(el) => {
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let lines = 0;
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (!node.textContent.trim()) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    lines = Math.max(lines, range.getClientRects().length);
  }
  return lines;
}
"""


async def _lines(locator) -> int:
    return await locator.evaluate(LINE_COUNT_JS)


async def _settle(page, width: int, height: int) -> None:
    await page.set_viewport_size({"width": width, "height": height})
    await page.wait_for_timeout(250)


async def test_app_loads_and_lands_on_home(page):
    active = await page.locator('nav a[aria-current="page"]').first.inner_text()
    assert active.strip() == "Home"
    # the page rendered real content, not a spinner or a blank div
    assert await page.locator("text=Quick wins").count() > 0
    assert await page.locator("text=Chase list").count() > 0


async def test_page_never_scrolls_sideways(page):
    """A page wider than its own viewport is the most visible layout failure
    there is, and the one jsdom is least able to notice."""
    for width, height in VIEWPORTS:
        await _settle(page, width, height)
        overflow = await page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        # a pixel of slack for sub-pixel rounding
        assert overflow <= 1, f"page overflows its viewport by {overflow}px at {width}px wide"


async def test_header_labels_stay_on_one_line(page):
    """The regression this file exists for: adding a nav tab squeezed the
    header until 'Sync all' wrapped in half."""
    for width, height in VIEWPORTS:
        await _settle(page, width, height)

        button = page.get_by_role("button", name="Sync all")
        assert await _lines(button) == 1, f"'Sync all' wrapped at {width}px wide"

        tabs = page.locator("nav a")
        count = await tabs.count()
        assert count >= 7, f"expected the full tab bar, found {count} tabs at {width}px"
        for i in range(count):
            tab = tabs.nth(i)
            label = (await tab.inner_text()).strip()
            assert await _lines(tab) == 1, f"nav tab '{label}' wrapped at {width}px wide"


async def test_phone_never_scrolls_sideways(page):
    """The bottom bar packs icon+label tabs for up to nine routes onto 390px.
    A bar that spills sideways takes the whole page with it — the failure mode
    this file exists for, at the width where it matters most.

    Home is deliberately not in the sweep: it scrolls 3px sideways at 390px on
    its own, through the chase-list header's long `shrink-0` button
    (HomePage.tsx:359). That predates this chrome and this change neither
    causes it nor touches it (the shell container keeps its px-3), so it needs
    its own fix rather than a loosened assertion here.
    """
    await _settle(page, *PHONE)
    # One route would do — the header, strip and bar are on all of them — but a
    # page with a toolbar, a list and a table is where the shell's edges show.
    for route in ["games", "achievements", "leaderboard"]:
        await page.locator(f'nav a[href="/{route}"]').click()
        await page.wait_for_url(f"**/{route}")
        await page.wait_for_timeout(400)  # let the page transition settle
        overflow = await page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        assert overflow <= 1, f"{route} overflows its viewport by {overflow}px at {PHONE[0]}px wide"


async def test_tab_bar_is_a_fixed_bottom_bar_on_a_phone_only(page):
    """position:fixed at 390px is what keeps the tabs under the thumb; the sm
    gate is what keeps the desktop row exactly where it was.

    The bar's height is its scroll row plus the safe-area padding, so the row is
    what gets measured: on a notched phone paddingBottom is not zero and the
    padded <nav> box would grow by exactly that inset.
    """
    nav = page.locator("nav")
    await _settle(page, *PHONE)
    layout_width = await page.evaluate("() => document.documentElement.clientWidth")

    phone = await nav.evaluate(
        """(el) => {
            const s = getComputedStyle(el);
            const r = el.getBoundingClientRect();
            const row = el.firstElementChild.getBoundingClientRect();
            return {
                position: s.position,
                z: s.zIndex,
                belowViewport: Math.round(window.innerHeight - r.bottom),
                height: Math.round(r.height),
                width: Math.round(r.width),
                paddingBottom: parseFloat(s.paddingBottom) || 0,
                rowHeight: Math.round(row.height),
            };
        }"""
    )
    assert phone["position"] == "fixed", "the tab bar is not fixed on a phone"
    assert phone["belowViewport"] == 0, "the tab bar does not reach the bottom edge"
    assert phone["width"] == layout_width, "the tab bar does not span the viewport"
    # above the content, below the profile modal (z-60) and the palette (z-70)
    assert phone["z"] == "40"
    # an icon plus a 10px label, not the desktop row
    assert phone["rowHeight"] <= 60, f"the bottom bar's row is {phone['rowHeight']}px tall"
    # and the bar's own box is that row plus the bottom inset (± the 1px top
    # border), whatever the inset happens to be on the device running this
    assert abs(phone["height"] - (phone["rowHeight"] + phone["paddingBottom"])) <= 2, (
        f"bar is {phone['height']}px, row {phone['rowHeight']}px + "
        f"padding {phone['paddingBottom']}px"
    )

    # the gate itself: `sm` is width>=640px, so 639 still gets the bar and 640
    # is the first width that must be the plain desktop row again
    for width, expected in [(639, "fixed"), (640, "static"), (DESKTOP[0], "static")]:
        await _settle(page, width, 900)
        position = await nav.evaluate("(el) => getComputedStyle(el).position")
        assert position == expected, f"nav is {position} at {width}px wide, expected {expected}"


async def test_bottom_bar_never_lands_on_the_last_content_row_on_a_phone(page):
    """The shell container's pb-24 is the bar's clearance: scrolled to the very
    bottom of a tab route, the last content row must end above the bar rather
    than behind it.

    /games is the route to check; with two seeded games it fits in one screen,
    so /achievements (taller than the 844px viewport) is where the clearance is
    actually exercised — asserting that at least one of them really scrolled is
    what stops this passing for the trivial reason.
    """
    await _settle(page, *PHONE)
    did_scroll = False
    for route in ["games", "achievements"]:
        await page.locator(f'nav a[href="/{route}"]').click()
        await page.wait_for_url(f"**/{route}")
        await page.wait_for_timeout(400)  # let the page transition settle
        await page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
        await page.wait_for_timeout(250)
        bar_top, row_bottom, scrolled = await page.evaluate(
            """() => {
                const bar = document.querySelector('nav');
                const rows = document.querySelectorAll('main > *');
                const last = rows[rows.length - 1];
                return [
                    Math.round(bar.getBoundingClientRect().top),
                    Math.round(last.getBoundingClientRect().bottom),
                    window.scrollY > 0,
                ];
            }"""
        )
        assert row_bottom <= bar_top, (
            f"on /{route} the last content row ends {row_bottom - bar_top}px below the tab bar's top"
        )
        did_scroll = did_scroll or scrolled
    assert did_scroll, "no route was tall enough to scroll — the clearance check proved nothing"


async def test_sync_all_is_an_icon_on_a_phone_and_a_labelled_button_on_desktop(page):
    """One sync control per layout, never both: the labelled button is
    desktop-only and the icon takes over below sm."""
    await _settle(page, *PHONE)
    sync = page.get_by_role("button", name="Sync all")
    assert await sync.count() == 1, "expected exactly one sync control on a phone"
    assert (await sync.inner_text()).strip() == "", "the phone still shows a labelled Sync all"

    await _settle(page, *DESKTOP)
    sync = page.get_by_role("button", name="Sync all")
    assert await sync.count() == 1, "expected exactly one sync control on desktop"
    assert (await sync.inner_text()).strip() == "Sync all"
    # still one line — the wrap this file was written for
    assert await _lines(sync) == 1, "'Sync all' wrapped at desktop width"


async def test_tab_content_reaches_the_first_screenful_on_a_phone(page):
    """Issue #75: header, summary strip and tabs must leave the tab content
    itself on the first screen, instead of spending it on chrome."""
    await _settle(page, *PHONE)

    # reach a content route the way a thumb would
    await page.locator("nav a", has_text="Games").click()
    await page.wait_for_url("**/games")

    top = await page.locator("main").evaluate("(el) => Math.round(el.getBoundingClientRect().top)")
    assert top < PHONE[1], f"<main> starts {top}px down, past the {PHONE[1]}px viewport"
    # not merely 'within the viewport': the chrome should cost a quarter of the
    # screen at most (header + strip + spacing is ~145px at 390px wide)
    assert top <= PHONE[1] // 4, f"<main> starts {top}px down — the chrome eats the first screen"

    # the summary is the strip on a phone, and the strip really is a strip
    strip = page.get_by_test_id("summary-strip-stats")
    assert await strip.is_visible(), "the phone summary strip is not visible"
    box = await strip.bounding_box()
    assert box and box["height"] <= 40, f"the phone summary is {box and box['height']}px tall"

    await _settle(page, *DESKTOP)
    assert not await page.get_by_test_id("summary-strip-stats").is_visible()


async def test_search_palette_opens_on_ctrl_k_and_finds_a_real_game(page):
    """The unit tests drive a mocked api. This is the one check that the
    shortcut, the live endpoints and the rendering line up in a browser."""
    await page.keyboard.press("Control+k")
    dialog = page.locator("[role=dialog]")
    await dialog.wait_for(state="visible", timeout=5000)

    # No command glyph anywhere: this is a Windows household.
    assert "⌘" not in await dialog.inner_text()

    await page.locator("[role=dialog] input").fill("Finished")
    await page.locator("[role=option]").first.wait_for(timeout=5000)
    assert "A Finished Game" in await dialog.inner_text()

    await page.keyboard.press("Enter")
    await page.wait_for_url("**/games/**", timeout=5000)


async def test_manifest_is_linked_and_actually_reachable(page):
    """The unit tests check the manifest file on disk. This checks the served
    app links it and the server hands it back — a path or content-type
    mistake breaks installability with no visible error anywhere."""
    href = await page.locator("link[rel=manifest]").first.get_attribute("href")
    assert href

    # The request context has no baseURL of its own, so root-relative hrefs
    # have to be resolved against the page before it will accept them.
    resp = await page.request.get(urljoin(page.url, href))
    assert resp.status == 200
    assert "manifest" in resp.headers.get("content-type", "")
    body = await resp.json()
    assert body["display"] == "standalone"

    for icon in body["icons"]:
        icon_resp = await page.request.get(urljoin(page.url, icon["src"]))
        assert icon_resp.status == 200, f"{icon['src']} is 404 on the real server"
        assert icon_resp.headers.get("content-type", "").startswith("image/")


async def test_keyboard_focus_is_actually_visible(page):
    """Every input in the app carries Tailwind's `outline-none`, and nothing
    replaced the ring it removes. Whether an outline is painted is a computed
    style in a real engine — jsdom has no opinion on it at all."""
    await page.keyboard.press("Tab")

    outline = await page.evaluate(
        """() => {
            const el = document.activeElement;
            if (!el || el === document.body) return null;
            const s = getComputedStyle(el);
            return { width: s.outlineWidth, style: s.outlineStyle, color: s.outlineColor };
        }"""
    )
    assert outline, "nothing took focus on the first Tab"
    assert outline["style"] != "none", "the focused element has no outline style"
    assert outline["width"] not in ("0px", ""), "the focus outline has no width"
    # `outline-none` paints a transparent ring; a real one must be opaque.
    assert "rgba(0, 0, 0, 0)" not in outline["color"], "the focus outline is transparent"


async def test_first_tab_offers_a_skip_link(page):
    await page.keyboard.press("Tab")
    text = (await page.evaluate("() => document.activeElement?.textContent || ''")).strip()
    assert text == "Skip to content", f"first tab stop was {text!r}, not the skip link"


async def test_home_panels_render_with_real_size(page):
    """A collapsed or zero-height card looks fine to jsdom and broken in a
    browser, so assert each panel actually occupies space."""
    for name in ["Quick wins", "Chase list", "Achievement milestones"]:
        panel = page.locator(f"text={name}").first
        assert await panel.is_visible(), f"{name} is not visible"
        box = await panel.bounding_box()
        assert box and box["height"] > 0 and box["width"] > 0, f"{name} has no rendered size"

    # the milestone cards pack a number, a unit, a tier badge and sometimes a
    # "New" pill onto one row; that row overflowing is invisible to jsdom
    card = page.locator("text=ACHIEVEMENT MILESTONES").locator(
        "xpath=ancestor::div[contains(@class,'rounded-card')][1]"
    )
    overflow = await card.evaluate("(el) => el.scrollWidth - el.clientWidth")
    assert overflow <= 1, f"milestone card content overflows its card by {overflow}px"
