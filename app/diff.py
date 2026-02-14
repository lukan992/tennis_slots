from __future__ import annotations

from collections import defaultdict

from app.providers.base import Snapshot, normalize_snapshot


def compute_new_slots(previous: Snapshot, current: Snapshot) -> Snapshot:
    new_slots: dict[str, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    for date, courts in current.items():
        prev_courts = previous.get(date, {})
        for court, times in courts.items():
            prev_times = set(prev_courts.get(court, []))
            for time_value in times:
                if time_value not in prev_times:
                    new_slots[date][court].add(time_value)
    return normalize_snapshot(new_slots)


def has_new_slots(new_slots: Snapshot) -> bool:
    return any(times for courts in new_slots.values() for times in courts.values())

