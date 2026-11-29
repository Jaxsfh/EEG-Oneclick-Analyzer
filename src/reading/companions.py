"""Neuracle/博睿康 BDF 事件伴随文件的命名规则与同目录探测。"""

from __future__ import annotations

import re
from pathlib import Path


def is_neuracle_event_filename(name: str) -> bool:
    """按分隔词元识别 evt.bdf / data_evt.bdf / data_event.bdf。

    不用裸子串 "event"，避免把 status_events.bdf 这类主数据误判为事件文件。
    """
    lower = Path(name).name.lower()
    if not lower.endswith(".bdf"):
        return False
    stem = Path(lower).stem
    tokens = set(re.split(r"[^a-z0-9]+", stem))
    return stem in {"evt", "event", "events"} or bool(
        tokens & {"evt", "event"}
    )


def find_bdf_event_file(data_path: str | Path) -> Path | None:
    """在主 BDF 同目录寻找事件伴随文件，优先精确 evt.bdf。"""
    path = Path(data_path)
    if path.suffix.lower() != ".bdf":
        return None
    try:
        siblings = list(path.parent.iterdir())
    except OSError:
        return None
    candidates = [
        item
        for item in siblings
        if item.is_file()
        and item.name != path.name
        and item.suffix.lower() == ".bdf"
        and is_neuracle_event_filename(item.name)
    ]
    if not candidates:
        return None
    exact = [item for item in candidates if item.name.lower() == "evt.bdf"]
    return sorted(exact or candidates, key=lambda item: item.name.lower())[0]
