"""步骤记录：全局唯一事实载体。规范来源 specs/02-pipeline.md 第 0 节。"""

from __future__ import annotations

import copy
import hashlib
import platform
import time
from dataclasses import asdict, dataclass, field
from typing import Any

import mne
import numpy as np
import scipy

VALID_STATUS = ("ok", "skipped", "degraded", "disabled", "failed")


def _snapshot(value: Any) -> Any:
    """记录快照：优先深拷贝；不可拷贝对象保留引用，容器仍独立。"""
    try:
        return copy.deepcopy(value)
    except Exception:
        if isinstance(value, dict):
            return {key: _snapshot(item) for key, item in value.items()}
        if isinstance(value, list):
            return [_snapshot(item) for item in value]
        if isinstance(value, tuple):
            return tuple(_snapshot(item) for item in value)
        return value


@dataclass
class StepRecord:
    step_id: str
    order: int
    name: str
    requirement: str
    params: dict[str, Any] = field(default_factory=dict)
    status: str = "ok"
    reason: str = ""
    metrics_before: dict[str, Any] = field(default_factory=dict)
    metrics_after: dict[str, Any] = field(default_factory=dict)
    figures: list[dict[str, str]] = field(default_factory=list)
    duration_s: float = 0.0
    input_hash: str = ""
    output_hash: str = ""
    software: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status not in VALID_STATUS:
            raise ValueError(f"非法步骤状态：{self.status}")
        if self.status in ("skipped", "degraded", "disabled", "failed") and not self.reason:
            raise ValueError(f"{self.step_id} 状态为 {self.status} 时必须写明 reason")
        self.params = _snapshot(self.params)
        self.metrics_before = _snapshot(self.metrics_before)
        self.metrics_after = _snapshot(self.metrics_after)
        self.figures = _snapshot(self.figures)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def software_versions() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "mne": mne.__version__,
        "numpy": np.__version__,
        "scipy": scipy.__version__,
    }


def fingerprint(raw: mne.io.BaseRaw | mne.BaseEpochs) -> str:
    """数据指纹：采样率 + 通道名 + 数据字节。用于可复现校验。"""
    digest = hashlib.sha256()
    digest.update(str(raw.info["sfreq"]).encode())
    digest.update("|".join(raw.ch_names).encode())
    digest.update(np.ascontiguousarray(raw.get_data()).tobytes())
    return digest.hexdigest()


class Timer:
    def __enter__(self) -> "Timer":
        self._start = time.perf_counter()
        self.elapsed = 0.0
        return self

    def __exit__(self, *exc: object) -> None:
        self.elapsed = time.perf_counter() - self._start