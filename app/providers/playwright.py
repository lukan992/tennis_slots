from __future__ import annotations

from app.providers.base import SlotProvider, SlotProviderError, Snapshot, extract_snapshot_from_markup
from config import ROOM_ID_TO_COURT, SERVICE_ID


class PlaywrightSlotProvider(SlotProvider):
    name = "playwright"

    def __init__(
        self,
        target_url: str,
        block_id: str,
        service_id: str = SERVICE_ID,
        room_id_to_court: dict[str, int] | None = None,
    ) -> None:
        self._target_url = target_url
        self._block_id = block_id
        self._service_id = service_id
        self._room_id_to_court = room_id_to_court or ROOM_ID_TO_COURT

    async def fetch_snapshot(self) -> Snapshot:
        try:
            from playwright.async_api import TimeoutError as PlaywrightTimeoutError
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise SlotProviderError(
                "Playwright is not installed. Run `playwright install chromium`."
            ) from exc

        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            page = await browser.new_page()
            try:
                await page.goto(self._target_url, wait_until="domcontentloaded", timeout=30_000)
                await page.wait_for_selector(f"#{self._block_id}", timeout=20_000)
                try:
                    await page.wait_for_selector(
                        f"#{self._block_id} a[data-timetable-item-rent]",
                        timeout=10_000,
                    )
                except PlaywrightTimeoutError:
                    # It's valid for an interval to have no free slots.
                    pass
                markup = await page.content()
            finally:
                await browser.close()

        return extract_snapshot_from_markup(
            markup=markup,
            room_id_to_court=self._room_id_to_court,
            service_id=self._service_id,
            block_id=self._block_id,
        )

