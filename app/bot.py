from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.formatting import days_mask_to_labels, format_snapshot_overview
from app.keyboards import build_main_keyboard
from app.storage import Storage, UserRecord
from config import ALL_DAYS_MASK, SNAPSHOT_KEY, WEEKDAY_LABELS


@dataclass(slots=True)
class DaysDraftStore:
    values: dict[int, int] = field(default_factory=dict)

    def get(self, user_id: int, fallback: int) -> int:
        return self.values.get(user_id, fallback)

    def set(self, user_id: int, days_mask: int) -> None:
        self.values[user_id] = days_mask

    def pop(self, user_id: int) -> None:
        self.values.pop(user_id, None)


def _day_bit(index: int) -> int:
    return 1 << index


def _render_days_editor_text(days_mask: int) -> str:
    selected = ", ".join(days_mask_to_labels(days_mask)) or "Нет выбранных дней"
    return (
        "Выберите дни недели для уведомлений.\n"
        f"Сейчас: {selected}\n\n"
        "Нажмите Save, чтобы сохранить."
    )


def _format_dates_filter(user: UserRecord) -> str:
    if user.notify_dates:
        return ", ".join(sorted(user.notify_dates))
    return "не задан (используются дни недели)"


def _parse_dates_input(raw: str) -> tuple[list[str] | None, str | None]:
    raw = raw.strip()
    if not raw:
        return None, "Укажите даты: /dates 2026-02-20,2026-02-22"

    lowered = raw.lower()
    if lowered in {"clear", "off", "none", "reset", "сброс", "очистить"}:
        return [], None

    items: list[str] = []
    for chunk in raw.replace(" ", "").split(","):
        if not chunk:
            continue
        try:
            normalized = datetime.strptime(chunk, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            return None, f"Неверная дата: {chunk}. Формат: YYYY-MM-DD"
        items.append(normalized)

    unique = sorted(set(items))
    if not unique:
        return None, "Укажите хотя бы одну дату."
    return unique, None


def _build_days_keyboard(days_mask: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for index, label in enumerate(WEEKDAY_LABELS):
        enabled = bool(days_mask & _day_bit(index))
        prefix = "✅" if enabled else "⬜"
        kb.button(text=f"{prefix} {label}", callback_data=f"days:toggle:{index}")
    kb.adjust(3, 3, 1)
    kb.button(text="Save", callback_data="days:save")
    kb.button(text="Reset", callback_data="days:reset")
    kb.button(text="Cancel", callback_data="days:cancel")
    kb.adjust(3, 3, 1, 3)
    return kb.as_markup()


def _split_text_chunks(text: str, max_len: int = 3800) -> list[str]:
    if len(text) <= max_len:
        return [text]
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for line in text.splitlines():
        candidate_len = current_len + len(line) + (1 if current else 0)
        if candidate_len > max_len and current:
            chunks.append("\n".join(current))
            current = [line]
            current_len = len(line)
        else:
            current.append(line)
            current_len = candidate_len
    if current:
        chunks.append("\n".join(current))
    return chunks


async def _send_slots_overview(storage: Storage, message: Message) -> None:
    snapshot = await storage.get_snapshot(SNAPSHOT_KEY)
    if not snapshot:
        await message.answer(
            "Пока нет данных о свободных окнах. Дождитесь первой проверки.",
            reply_markup=build_main_keyboard(),
        )
        return
    updated_at = await storage.get_snapshot_updated_at(SNAPSHOT_KEY)
    text = format_snapshot_overview(snapshot, updated_at)
    chunks = _split_text_chunks(text)
    for idx, chunk in enumerate(chunks):
        if idx == 0:
            await message.answer(chunk, reply_markup=build_main_keyboard())
        else:
            await message.answer(chunk)


def create_router(storage: Storage) -> Router:
    router = Router(name="bot-handlers")
    drafts = DaysDraftStore()

    async def _handle_start(message: Message) -> None:
        if message.from_user is None:
            return
        await storage.upsert_user(message.from_user.id, message.chat.id, is_active=True)
        user = await storage.get_user(message.from_user.id)
        labels = ", ".join(days_mask_to_labels(user.days_mask if user else ALL_DAYS_MASK))
        dates_filter = _format_dates_filter(user) if user else "не задан (используются дни недели)"
        await message.answer(
            "Подписка включена ✅\n"
            f"Дни уведомлений: {labels}\n"
            f"Фильтр по датам: {dates_filter}\n"
            "Кнопки внизу: статус, дни, даты, слоты и управление подпиской.",
            reply_markup=build_main_keyboard(),
        )

    async def _handle_stop(message: Message) -> None:
        if message.from_user is None:
            return
        user = await storage.get_user(message.from_user.id)
        if user is None:
            await message.answer(
                "Вы еще не подписаны. Используйте /start или кнопку ▶️ Старт.",
                reply_markup=build_main_keyboard(),
            )
            return
        await storage.set_user_active(message.from_user.id, is_active=False)
        await message.answer("Подписка отключена ⛔", reply_markup=build_main_keyboard())

    async def _handle_status(message: Message) -> None:
        if message.from_user is None:
            return
        user = await storage.get_user(message.from_user.id)
        if user is None:
            await message.answer(
                "Вы не подписаны. Используйте /start или кнопку ▶️ Старт.",
                reply_markup=build_main_keyboard(),
            )
            return

        selected_days = ", ".join(days_mask_to_labels(user.days_mask)) or "Нет"
        selected_dates = _format_dates_filter(user)
        last_check = await storage.get_snapshot_updated_at(SNAPSHOT_KEY)
        status_text = "active" if user.is_active else "inactive"
        await message.answer(
            "\n".join(
                [
                    f"Подписка: {status_text}",
                    f"Дни: {selected_days}",
                    f"Даты: {selected_dates}",
                    f"Последняя проверка: {last_check or '—'}",
                    f"Последнее уведомление: {user.last_notified_at or '—'}",
                ]
            ),
            reply_markup=build_main_keyboard(),
        )

    async def _handle_slots(message: Message) -> None:
        await _send_slots_overview(storage, message)

    async def _handle_days(message: Message) -> None:
        if message.from_user is None:
            return
        user = await storage.get_user(message.from_user.id)
        if user is None:
            await storage.upsert_user(message.from_user.id, message.chat.id, is_active=False)
            user = await storage.get_user(message.from_user.id)
        if user is None:
            await message.answer("Не удалось загрузить настройки пользователя.")
            return

        drafts.set(user.user_id, user.days_mask)
        await message.answer(
            _render_days_editor_text(user.days_mask),
            reply_markup=_build_days_keyboard(user.days_mask),
        )

    async def _handle_dates(message: Message) -> None:
        if message.from_user is None:
            return
        user = await storage.get_user(message.from_user.id)
        if user is None:
            await storage.upsert_user(message.from_user.id, message.chat.id, is_active=False)
            user = await storage.get_user(message.from_user.id)
        if user is None:
            await message.answer("Не удалось загрузить настройки пользователя.")
            return

        raw = (message.text or "").strip()
        payload = raw.partition(" ")[2].strip() if raw.startswith("/dates") else ""
        if not payload:
            await message.answer(
                "\n".join(
                    [
                        f"Текущий фильтр по датам: {_format_dates_filter(user)}",
                        "Задать даты: /dates 2026-02-20,2026-02-22",
                        "Очистить даты: /dates clear",
                        "Если даты заданы, уведомления идут только по ним.",
                    ]
                ),
                reply_markup=build_main_keyboard(),
            )
            return

        parsed, error = _parse_dates_input(payload)
        if error:
            await message.answer(error, reply_markup=build_main_keyboard())
            return

        await storage.set_notify_dates(user.user_id, parsed or None)
        if parsed:
            await message.answer(
                f"Сохранено ✅\nДаты уведомлений: {', '.join(parsed)}",
                reply_markup=build_main_keyboard(),
            )
        else:
            await message.answer(
                "Фильтр по датам очищен ✅\nТеперь используются дни недели.",
                reply_markup=build_main_keyboard(),
            )

    @router.message(Command("start"))
    async def cmd_start(message: Message) -> None:
        await _handle_start(message)

    @router.message(Command("stop"))
    async def cmd_stop(message: Message) -> None:
        await _handle_stop(message)

    @router.message(Command("status"))
    async def cmd_status(message: Message) -> None:
        await _handle_status(message)

    @router.message(Command("slots"))
    async def cmd_slots(message: Message) -> None:
        await _handle_slots(message)

    @router.message(Command("days"))
    async def cmd_days(message: Message) -> None:
        await _handle_days(message)

    @router.message(Command("dates"))
    async def cmd_dates(message: Message) -> None:
        await _handle_dates(message)

    @router.message(F.text == "▶️ Старт")
    async def btn_start(message: Message) -> None:
        await _handle_start(message)

    @router.message(F.text == "⛔ Стоп")
    async def btn_stop(message: Message) -> None:
        await _handle_stop(message)

    @router.message(F.text == "📊 Статус")
    async def btn_status(message: Message) -> None:
        await _handle_status(message)

    @router.message(F.text == "📅 Свободные окна")
    async def btn_slots(message: Message) -> None:
        await _handle_slots(message)

    @router.message(F.text == "🗓️ Дни")
    async def btn_days(message: Message) -> None:
        await _handle_days(message)

    @router.message(F.text == "📆 Даты")
    async def btn_dates(message: Message) -> None:
        await _handle_dates(message)

    @router.callback_query(F.data.startswith("days:"))
    async def callback_days(callback: CallbackQuery) -> None:
        if callback.from_user is None:
            await callback.answer()
            return

        user = await storage.get_user(callback.from_user.id)
        if user is None:
            if callback.message:
                await callback.message.edit_text("Пользователь не найден. Используйте /start.")
            await callback.answer()
            return

        current_mask = drafts.get(user.user_id, user.days_mask)
        action = callback.data.split(":")

        if len(action) >= 3 and action[1] == "toggle":
            try:
                index = int(action[2])
            except ValueError:
                await callback.answer("Некорректное значение")
                return
            if index < 0 or index >= len(WEEKDAY_LABELS):
                await callback.answer("Некорректный день")
                return
            current_mask ^= _day_bit(index)
            drafts.set(user.user_id, current_mask)
            if callback.message:
                await callback.message.edit_text(
                    _render_days_editor_text(current_mask),
                    reply_markup=_build_days_keyboard(current_mask),
                )
            await callback.answer()
            return

        if action[1] == "reset":
            drafts.set(user.user_id, ALL_DAYS_MASK)
            if callback.message:
                await callback.message.edit_text(
                    _render_days_editor_text(ALL_DAYS_MASK),
                    reply_markup=_build_days_keyboard(ALL_DAYS_MASK),
                )
            await callback.answer("Сброшено к настройкам по умолчанию")
            return

        if action[1] == "save":
            await storage.set_days_mask(user.user_id, current_mask)
            drafts.pop(user.user_id)
            selected_days = ", ".join(days_mask_to_labels(current_mask))
            if callback.message:
                await callback.message.edit_text(f"Сохранено ✅\nДни: {selected_days}")
            await callback.answer("Сохранено")
            return

        if action[1] == "cancel":
            drafts.pop(user.user_id)
            if callback.message:
                await callback.message.edit_text("Изменения отменены.")
            await callback.answer("Отменено")
            return

        await callback.answer()

    @router.callback_query(F.data == "slots:view")
    async def callback_slots_view(callback: CallbackQuery) -> None:
        await callback.answer("Загружаю свободные окна...")
        if callback.message is None or not isinstance(callback.message, Message):
            return
        await _send_slots_overview(storage, callback.message)

    return router
