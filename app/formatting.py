from __future__ import annotations

from datetime import datetime

from app.providers.base import Snapshot
from config import WEEKDAY_LABELS


def is_day_enabled(days_mask: int, weekday_index: int) -> bool:
    return bool(days_mask & (1 << weekday_index))


def days_mask_to_labels(days_mask: int) -> list[str]:
    return [label for idx, label in enumerate(WEEKDAY_LABELS) if is_day_enabled(days_mask, idx)]


def snapshot_by_enabled_days(
    current: Snapshot,
    new_slots: Snapshot,
    days_mask: int,
) -> tuple[Snapshot, Snapshot]:
    filtered_current: Snapshot = {}
    filtered_new: Snapshot = {}

    for date, new_courts in new_slots.items():
        try:
            weekday = datetime.strptime(date, "%Y-%m-%d").weekday()
        except ValueError:
            continue

        if not is_day_enabled(days_mask, weekday):
            continue
        if date not in current:
            continue

        filtered_current[date] = current[date]
        filtered_new[date] = new_courts
    return filtered_current, filtered_new


def snapshot_by_specific_dates(
    current: Snapshot,
    new_slots: Snapshot,
    dates: set[str],
) -> tuple[Snapshot, Snapshot]:
    filtered_current: Snapshot = {}
    filtered_new: Snapshot = {}
    for date, new_courts in new_slots.items():
        if date not in dates:
            continue
        if date not in current:
            continue
        filtered_current[date] = current[date]
        filtered_new[date] = new_courts
    return filtered_current, filtered_new


def format_update_message(current: Snapshot, new_slots: Snapshot) -> str:
    if not new_slots:
        return ""

    lines = ["Свободные окна обновились ✅"]
    for date in sorted(new_slots):
        try:
            weekday = datetime.strptime(date, "%Y-%m-%d").strftime("%a")
        except ValueError:
            weekday = "N/A"

        lines.append(f"📅 {date} ({weekday})")
        lines.append("")

        for court in sorted(current.get(date, {})):
            lines.append(f"Корт №{court}:")
            new_times = set(new_slots[date].get(court, []))
            for time_value in current[date][court]:
                suffix = " 🆕" if time_value in new_times else ""
                lines.append(f"⏰ {time_value}{suffix}")
            lines.append("")

    return "\n".join(lines).strip()


def format_snapshot_overview(snapshot: Snapshot, snapshot_updated_at: str | None = None) -> str:
    if not snapshot:
        return "Свободных окон сейчас нет."

    lines = ["Текущие свободные окна 🎾"]
    if snapshot_updated_at:
        lines.append(f"Последняя проверка: {snapshot_updated_at}")
    lines.append("")

    for date in sorted(snapshot):
        try:
            weekday = datetime.strptime(date, "%Y-%m-%d").strftime("%a")
        except ValueError:
            weekday = "N/A"

        lines.append(f"📅 {date} ({weekday})")
        lines.append("")

        for court in sorted(snapshot.get(date, {})):
            lines.append(f"Корт №{court}:")
            for time_value in snapshot[date][court]:
                lines.append(f"⏰ {time_value}")
            lines.append("")

    return "\n".join(lines).strip()
