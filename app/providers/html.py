from __future__ import annotations

import aiohttp

from app.providers.base import SlotProvider, Snapshot, extract_snapshot_from_markup
from config import ROOM_ID_TO_COURT, SERVICE_ID


class HtmlSlotProvider(SlotProvider):
    name = "html"

    def __init__(
        self,
        session: aiohttp.ClientSession,
        target_url: str,
        block_id: str,
        service_id: str = SERVICE_ID,
        room_id_to_court: dict[str, int] | None = None,
    ) -> None:
        self._session = session
        self._target_url = target_url
        self._block_id = block_id
        self._service_id = service_id
        self._room_id_to_court = room_id_to_court or ROOM_ID_TO_COURT

    async def fetch_snapshot(self) -> Snapshot:
        async with self._session.get(self._target_url) as response:
            response.raise_for_status()
            markup = await response.text()

        return extract_snapshot_from_markup(
            markup=markup,
            room_id_to_court=self._room_id_to_court,
            service_id=self._service_id,
            block_id=self._block_id,
        )

