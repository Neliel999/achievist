"""
A grouped game in the real library: select mode groups the two seeded games,
clicking the deck fans the member cards out (the front card stays put), a
member card opens its own detail page, Back lands on the still-expanded deck,
and a second click on the deck collapses it.

The database is seeded once per session and the layout tests rely on the
seeded games being listed separately, so this ungroups them again at the end.
"""

from urllib.parse import parse_qs, urlparse


async def _front_y(page) -> float:
    box = await page.get_by_role("heading", name="A Finished Game").first.bounding_box()
    return box["y"]


async def test_grouped_entries_form_a_deck_that_expands_in_place(page, base_url):
    listed = await page.request.get(f"{base_url}/api/games")
    # library items are a Game | GameDeck union (issue #176): flatten decks to members
    items = (await listed.json())["games"]
    ids = [m["platform_game_id"] for g in items for m in (g["members"] if g["type"] == "deck" else [g])]
    assert len(ids) == 2
    try:
        await page.goto(f"{base_url}/?tab=games", wait_until="networkidle")

        # Group the two seeded entries from the library's select mode.
        await page.get_by_title("Group games").click()
        await page.get_by_role("heading", name="A Finished Game").click()
        await page.get_by_role("heading", name="A Game In Progress").click()
        await page.get_by_role("button", name="Group selected", exact=True).click()

        front = page.get_by_role("heading", name="A Finished Game").first
        await front.wait_for(timeout=5000)
        # wait for the reload that turns the two entries into one deck:
        # a single card left, so a single progress bar
        # wait for the reload that forms the deck: the second member leaves the
        # list (don't count progressbars page-wide — other components render them too)
        await page.get_by_role("heading", name="A Game In Progress").first.wait_for(state="detached", timeout=5000)
        # both entries are now one deck: the second one is no longer listed on its own
        assert await page.get_by_role("heading", name="A Game In Progress").count() == 0
        collapsed_y = await _front_y(page)

        # clicking the deck fans the member cards out; the front card stays put
        await front.click()
        await page.get_by_role("heading", name="A Game In Progress").wait_for(timeout=5000)
        assert parse_qs(urlparse(page.url).query)["deck"]
        # Tolerance 3, not 2: bounding boxes are sub-pixel and Firefox rounds
        # a 1.5px delta to exactly 2.0, which flaked CI (assert 2.0 < 2).
        # The point is "the front card stays put", and a real regression moves
        # it by far more than 3px.
        assert abs((await _front_y(page)) - collapsed_y) < 3

        # a member card opens that entry's detail page; Back restores the deck
        await page.get_by_role("heading", name="A Game In Progress").click()
        await page.wait_for_url("**/games/*", timeout=5000)
        await page.go_back(wait_until="networkidle")
        await front.wait_for(timeout=5000)

        # clicking the expanded deck again collapses it; the fan members run
        # their exit animation before unmounting, so wait for that, not a
        # fixed sleep
        await front.click()
        await front.wait_for(timeout=5000)
        assert "deck" not in parse_qs(urlparse(page.url).query)
        await page.wait_for_function(
            "() => !Array.from(document.querySelectorAll('h3'))"
            ".some(h => h.textContent === 'A Game In Progress')",
            timeout=5000,
        )
        assert await page.get_by_role("heading", name="A Game In Progress").count() == 0
    finally:
        query = "&".join(f"ids={i}" for i in ids)
        ungroup = await page.request.post(f"{base_url}/api/games/ungroup?{query}")
        assert ungroup.status == 200, await ungroup.text()
