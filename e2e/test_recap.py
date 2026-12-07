"""Happy-path browser test for the year recap story at /recap/:year.

The seeded user (see conftest's _SEED_SCRIPT) has unlocks spread across the
current year, so the recap has data. These tests drive the real SPA: keyboard
and tap navigation, progress bars, and the share link.
"""

from datetime import datetime, timezone
from urllib.parse import urljoin


def _year() -> int:
    return datetime.now(timezone.utc).year


async def test_recap_story_navigates_to_closing_card_and_share_link(page, base_url):
    year = _year()
    await page.goto(urljoin(base_url, f"/recap/{year}"))
    card0 = page.locator('[data-testid="recap-card-0"]')
    await card0.wait_for(state="visible")
    # opening card shows the year
    assert str(year) in await card0.inner_text()
    # 6 progress segments
    assert await page.locator(".recap-progress-segment").count() == 6
    # keyboard navigation forward
    await page.keyboard.press("ArrowRight")
    await page.locator('[data-testid="recap-card-1"]').wait_for(state="visible")
    # tap zone navigation forward
    await page.get_by_role("button", name="Next card").click()
    await page.locator('[data-testid="recap-card-2"]').wait_for(state="visible")
    # walk to the closing card
    for _ in range(3):
        await page.keyboard.press("ArrowRight")
    card5 = page.locator('[data-testid="recap-card-5"]')
    await card5.wait_for(state="visible")
    assert f"{year} wrapped" in await card5.inner_text()
    share = page.locator("a[download]")
    assert (await share.get_attribute("href")).endswith(f"/api/recap/{year}/share.png")


async def test_recap_api_returns_year_scoped_totals(page, base_url):
    year = _year()
    resp = await page.request.get(urljoin(base_url, f"/api/recap/{year}"))
    assert resp.status == 200
    body = await resp.json()
    assert body["year"] == year
    assert body["totals"]["unlocks"] > 0
    assert len(body["monthly"]) == 12
    assert len(body["hours"]) == 24


async def test_recap_rejects_out_of_range_year(page, base_url):
    resp = await page.request.get(urljoin(base_url, f"/api/recap/{_year() + 1}"))
    assert resp.status == 422
    resp = await page.request.get(urljoin(base_url, "/api/recap/2022"))
    assert resp.status == 422
