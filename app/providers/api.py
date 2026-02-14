from __future__ import annotations

import logging
import re
from typing import Any

import aiohttp

from app.providers.base import (
    SlotProvider,
    SlotProviderError,
    Snapshot,
    extract_snapshot_from_markup,
    merge_snapshots,
)
from config import CLUB_ID, DEFAULT_API_ENDPOINT, DEFAULT_WIDGET_CONFIG_URL, ROOM_ID_TO_COURT, SERVICE_ID

_API_ENDPOINT_RE = re.compile(r"https?://[^\"']+/api-fit1c/json/v2/?")
_SALON_ID_RE = re.compile(r'data-fit-salon-id="([^"]+)"')
_CONFIG_SRC_RE = re.compile(r'https?://[^"\']*widget-fit1c[^"\']*config\.js[^"\']*')
_AJAX_PATCH_RE = re.compile(r"ajaxFilePatch\s*:\s*'([^']+)'")


class ApiSlotProvider(SlotProvider):
    name = "api"

    def __init__(
        self,
        session: aiohttp.ClientSession,
        target_url: str,
        logger: logging.Logger,
        club_id: str = CLUB_ID,
        service_id: str = SERVICE_ID,
        room_id_to_court: dict[str, int] | None = None,
        default_endpoint: str = DEFAULT_API_ENDPOINT,
        lookahead_weeks: int = 1,
    ) -> None:
        self._session = session
        self._target_url = target_url
        self._club_id = club_id
        self._service_id = service_id
        self._room_id_to_court = room_id_to_court or ROOM_ID_TO_COURT
        self._default_endpoint = default_endpoint
        self._lookahead_weeks = max(1, lookahead_weeks)
        self._logger = logger
        self._endpoint: str | None = None
        self._api_key: str | None = None

    async def fetch_snapshot(self) -> Snapshot:
        await self._ensure_discovered()
        if not self._endpoint or not self._api_key:
            raise SlotProviderError("API endpoint or api_key is not available")

        snapshots: list[Snapshot] = []
        for week_current in range(self._lookahead_weeks):
            for room_id in self._room_id_to_court:
                payload = self._build_payload(room_id=room_id, week_current=week_current)
                async with self._session.post(self._endpoint, json=payload) as response:
                    response.raise_for_status()
                    body = await response.json(content_type=None)

                if body.get("isError"):
                    message = str(body.get("Message") or "Unknown getFitCalendar error")
                    raise SlotProviderError(message)

                slider = body.get("SLIDER", {})
                list_markup = slider.get("LIST", "") if isinstance(slider, dict) else ""
                if not isinstance(list_markup, str):
                    continue

                room_snapshot = extract_snapshot_from_markup(
                    markup=list_markup,
                    room_id_to_court=self._room_id_to_court,
                    service_id=self._service_id,
                    block_id=None,
                )
                snapshots.append(room_snapshot)

        return merge_snapshots(*snapshots)

    def _build_payload(self, room_id: str, week_current: int) -> dict[str, Any]:
        return {
            "method": "getFitCalendar",
            "params": {
                "salonId": self._club_id,
                "calendarType": "rent",
                "service_id": [self._service_id],
                "room_id": room_id,
                "week_current": week_current,
            },
            "api_key": self._api_key,
        }

    async def _ensure_discovered(self) -> None:
        if self._endpoint and self._api_key:
            return

        page_markup = await self._fetch_target_page()
        endpoint = self._extract_api_endpoint(page_markup)
        api_key = self._extract_api_key(page_markup)

        if not endpoint:
            config_src = self._extract_config_script_src(page_markup) or DEFAULT_WIDGET_CONFIG_URL
            config_text = await self._fetch_text(config_src)
            endpoint = self._extract_endpoint_from_config(config_text)

        if not api_key:
            raise SlotProviderError("Unable to discover data-fit-salon-id from widget markup")

        self._endpoint = endpoint or self._default_endpoint
        self._api_key = api_key
        self._logger.info("ApiSlotProvider configured: endpoint=%s", self._endpoint)

    async def _fetch_target_page(self) -> str:
        return await self._fetch_text(self._target_url)

    async def _fetch_text(self, url: str) -> str:
        async with self._session.get(url) as response:
            response.raise_for_status()
            return await response.text()

    @staticmethod
    def _extract_api_key(markup: str) -> str | None:
        match = _SALON_ID_RE.search(markup)
        return match.group(1).strip() if match else None

    @staticmethod
    def _extract_config_script_src(markup: str) -> str | None:
        match = _CONFIG_SRC_RE.search(markup)
        return match.group(0).strip() if match else None

    def _extract_api_endpoint(self, text: str) -> str | None:
        direct = _API_ENDPOINT_RE.search(text)
        if direct:
            return direct.group(0).replace("\\/", "/")
        return None

    def _extract_endpoint_from_config(self, config_text: str) -> str | None:
        match = _AJAX_PATCH_RE.search(config_text)
        if not match:
            return None
        return match.group(1).replace("\\/", "/")
