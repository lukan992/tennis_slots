from __future__ import annotations

import asyncio
import logging
import time

import aiohttp
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from app.diff import compute_new_slots, has_new_slots
from app.formatting import format_update_message, snapshot_by_enabled_days, snapshot_by_specific_dates
from app.keyboards import build_main_keyboard
from app.providers import ApiSlotProvider, HtmlSlotProvider, PlaywrightSlotProvider, SlotProviderError
from app.providers.base import Snapshot
from app.storage import Storage, UserRecord
from config import CLUB_ID, ROOM_ID_TO_COURT, SERVICE_ID, SNAPSHOT_KEY, Settings


class SlotScheduler:
    def __init__(self, bot: Bot, storage: Storage, settings: Settings) -> None:
        self._bot = bot
        self._storage = storage
        self._settings = settings
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._logger = logging.getLogger("slot-scheduler")
        self._send_semaphore = asyncio.Semaphore(settings.notify_parallelism)

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="slot-scheduler-loop")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is None:
            return
        await self._task
        self._task = None

    async def _run(self) -> None:
        timeout = aiohttp.ClientTimeout(total=self._settings.request_timeout_seconds)
        headers = {"User-Agent": "korts-bot/1.0 (+telegram)"}
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            api_provider = ApiSlotProvider(
                session=session,
                target_url=self._settings.target_url,
                logger=self._logger,
                club_id=CLUB_ID,
                service_id=SERVICE_ID,
                room_id_to_court=ROOM_ID_TO_COURT,
                default_endpoint=self._settings.api_endpoint,
                lookahead_weeks=self._settings.lookahead_weeks,
            )
            html_provider = HtmlSlotProvider(
                session=session,
                target_url=self._settings.target_url,
                block_id=self._settings.block_id,
                service_id=SERVICE_ID,
                room_id_to_court=ROOM_ID_TO_COURT,
            )
            playwright_provider = PlaywrightSlotProvider(
                target_url=self._settings.target_url,
                block_id=self._settings.block_id,
                service_id=SERVICE_ID,
                room_id_to_court=ROOM_ID_TO_COURT,
            )

            while not self._stop_event.is_set():
                started = time.monotonic()
                try:
                    snapshot, provider_name = await self._fetch_snapshot(
                        api_provider,
                        html_provider,
                        playwright_provider,
                    )
                    self._logger.info("Fetched snapshot via provider: %s", provider_name)
                    await self._process_snapshot(snapshot)
                except Exception:
                    self._logger.exception("Scheduler iteration failed")

                elapsed = time.monotonic() - started
                wait_seconds = max(self._settings.check_interval_minutes * 60 - elapsed, 1)
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=wait_seconds)
                except asyncio.TimeoutError:
                    continue

    async def _fetch_snapshot(
        self,
        api_provider: ApiSlotProvider,
        html_provider: HtmlSlotProvider,
        playwright_provider: PlaywrightSlotProvider,
    ) -> tuple[Snapshot, str]:
        try:
            api_snapshot = await api_provider.fetch_snapshot()
            return api_snapshot, api_provider.name
        except (SlotProviderError, aiohttp.ClientError, asyncio.TimeoutError) as exc:
            self._logger.warning("API provider failed: %s", exc)

        try:
            html_snapshot = await html_provider.fetch_snapshot()
            if html_snapshot:
                return html_snapshot, html_provider.name
        except (SlotProviderError, aiohttp.ClientError, asyncio.TimeoutError) as exc:
            self._logger.warning("HTML provider failed: %s", exc)

        if self._settings.use_playwright_fallback:
            try:
                snapshot = await playwright_provider.fetch_snapshot()
                return snapshot, playwright_provider.name
            except Exception as exc:
                self._logger.warning("Playwright provider failed: %s", exc)

        return {}, html_provider.name

    async def _process_snapshot(self, current_snapshot: Snapshot) -> None:
        previous_snapshot = await self._storage.get_snapshot(SNAPSHOT_KEY) or {}
        new_slots = compute_new_slots(previous_snapshot, current_snapshot)
        await self._storage.set_snapshot(SNAPSHOT_KEY, current_snapshot)

        if not has_new_slots(new_slots):
            self._logger.info("No new slots found")
            return

        users = await self._storage.list_active_users()
        if not users:
            self._logger.info("No active users for notifications")
            return

        tasks: list[asyncio.Task[None]] = []
        for user in users:
            if user.notify_dates:
                filtered_current, filtered_new = snapshot_by_specific_dates(
                    current=current_snapshot,
                    new_slots=new_slots,
                    dates=set(user.notify_dates),
                )
            else:
                filtered_current, filtered_new = snapshot_by_enabled_days(
                    current=current_snapshot,
                    new_slots=new_slots,
                    days_mask=user.days_mask,
                )
            message_text = format_update_message(filtered_current, filtered_new)
            if not message_text:
                continue
            tasks.append(asyncio.create_task(self._send_update(user, message_text)))

        if tasks:
            await asyncio.gather(*tasks)

    async def _send_update(self, user: UserRecord, text: str) -> None:
        async with self._send_semaphore:
            try:
                await self._bot.send_message(
                    chat_id=user.chat_id,
                    text=text,
                    reply_markup=build_main_keyboard(),
                )
                await self._storage.set_last_notified_at(user.user_id)
            except TelegramForbiddenError:
                # The user blocked the bot or removed chat permission.
                self._logger.warning("User %s is unreachable; disabling subscription", user.user_id)
                await self._storage.set_user_active(user.user_id, is_active=False)
            except TelegramBadRequest as exc:
                self._logger.warning("Telegram rejected message for user %s: %s", user.user_id, exc)
