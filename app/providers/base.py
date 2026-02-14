from __future__ import annotations

import abc
import ast
import html
import json
from collections import defaultdict
from typing import Any

from bs4 import BeautifulSoup

Snapshot = dict[str, dict[int, list[str]]]


class SlotProviderError(RuntimeError):
    """Raised when provider cannot fetch or parse slots."""


class SlotProvider(abc.ABC):
    name = "base"

    @abc.abstractmethod
    async def fetch_snapshot(self) -> Snapshot:
        raise NotImplementedError


def _normalize_date_time(date_time: str, fallback_time: str | None) -> tuple[str, str] | None:
    if not date_time and not fallback_time:
        return None

    date_part = ""
    time_part = fallback_time or ""

    if date_time:
        chunks = date_time.split()
        if len(chunks) >= 2:
            date_part, time_part = chunks[0], chunks[1]
        elif len(chunks) == 1:
            date_part = chunks[0]

    if not date_part or not time_part:
        return None
    return date_part, time_part


def _parse_data_options(raw_options: str) -> dict[str, Any] | None:
    payload = html.unescape(raw_options).strip()
    if not payload:
        return None

    try:
        parsed = json.loads(payload)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    # Some widget builds can place JS-like objects into data-options.
    # This fallback is intentionally narrow and safe for simple literals.
    try:
        patched = (
            payload.replace("null", "None")
            .replace("true", "True")
            .replace("false", "False")
        )
        parsed = ast.literal_eval(patched)
        if isinstance(parsed, dict):
            return parsed
    except (ValueError, SyntaxError):
        return None
    return None


def normalize_snapshot(raw: dict[str, dict[int, set[str]]]) -> Snapshot:
    snapshot: Snapshot = {}
    for date in sorted(raw):
        courts = raw[date]
        snapshot[date] = {}
        for court in sorted(courts):
            snapshot[date][court] = sorted(courts[court])
    return snapshot


def merge_snapshots(*snapshots: Snapshot) -> Snapshot:
    merged: dict[str, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    for snapshot in snapshots:
        for date, courts in snapshot.items():
            for court, times in courts.items():
                merged[date][court].update(times)
    return normalize_snapshot(merged)


def extract_snapshot_from_markup(
    markup: str,
    room_id_to_court: dict[str, int],
    service_id: str,
    block_id: str | None = None,
) -> Snapshot:
    soup = BeautifulSoup(markup, "html.parser")
    root = soup.select_one(f"#{block_id}") if block_id else soup
    if root is None:
        return {}

    result: dict[str, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    for item in root.select("a[data-timetable-item-rent]"):
        raw_options = item.get("data-options")
        if not raw_options:
            continue

        options = _parse_data_options(raw_options)
        if not options:
            continue

        if str(options.get("service_id")) != service_id:
            continue
        if options.get("rental_id") is not None:
            continue

        room_id = str(options.get("room_id") or "")
        court_number = room_id_to_court.get(room_id)
        if court_number is None:
            continue

        normalized = _normalize_date_time(
            str(options.get("date_time") or ""),
            str(options.get("time") or "") or None,
        )
        if normalized is None:
            continue

        date_part, time_part = normalized
        result[date_part][court_number].add(time_part)

    return normalize_snapshot(result)

