from __future__ import annotations

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


def build_main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📅 Свободные окна"), KeyboardButton(text="📊 Статус")],
            [KeyboardButton(text="🗓️ Дни"), KeyboardButton(text="📆 Даты")],
            [KeyboardButton(text="⛔ Стоп"), KeyboardButton(text="▶️ Старт")],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Выберите действие",
    )
