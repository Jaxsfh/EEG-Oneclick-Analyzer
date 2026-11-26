# -*- coding: utf-8 -*-
"""FR-01 冒烟测试：缓存的公开测试数据存在、哈希一致、能被 mne 实际读取。

数据不入库（data/raw/ 被 gitignore）。别人 clone 后没有数据时 skip 并说明原因，
不 fail。获取数据：.venv/Scripts/python.exe scripts/fetch_test_data.py
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = PROJECT_ROOT / "scripts" / "test_data_manifest.json"

# 与 scripts/fetch_test_data.py 的下载清单一致
FILES = [
    "data/raw/physionet_eegmmidb/S001R01.edf",
    "data/raw/physionet_eegmmidb/S001R04.edf",
    "data/raw/eeglab_sample/eeglab_data.set",
    "data/raw/eeglab_sample/eeglab_data.fdt",
]


def _load_manifest() -> dict:
    if not MANIFEST_PATH.exists():
        return {}
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        return json.load(f).get("files", {})


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@pytest.mark.parametrize("rel_path", FILES)
def test_fr01_dataset_available_and_readable(rel_path: str) -> None:
    manifest = _load_manifest()
    path = PROJECT_ROOT / rel_path

    if not path.exists():
        pytest.skip(
            f"测试数据未缓存: {rel_path} 不存在（数据不入库）。"
            f"请先运行: .venv/Scripts/python.exe scripts/fetch_test_data.py"
        )

    record = manifest.get(rel_path)
    if not record or not record.get("sha256"):
        pytest.skip(f"清单 {MANIFEST_PATH.name} 中无 {rel_path} 的期望哈希，无法校验")

    actual = _sha256(path)
    assert actual == record["sha256"], (
        f"{rel_path} SHA256 不符（文件可能损坏）: "
        f"expected {record['sha256']}, actual {actual}"
    )
    assert path.stat().st_size == record["size_bytes"], f"{rel_path} 文件大小与清单不符"

    if rel_path.endswith(".fdt"):
        # .fdt 是 .set 的伴随二进制数据，mne 不单独读取；存在且哈希一致即通过
        return

    import mne

    if rel_path.endswith(".edf"):
        raw = mne.io.read_raw_edf(path, preload=False, verbose="ERROR")
        assert len(raw.ch_names) > 0
        assert raw.info["sfreq"] > 0
        assert raw.n_times > 0
    elif rel_path.endswith(".set"):
        companion = path.with_suffix(".fdt")
        if not companion.exists():
            pytest.skip(f"缺少伴随文件 {companion.name}，.set 无法读取；请运行 fetch_test_data.py")
        try:
            raw = mne.io.read_raw_eeglab(path, preload=False, verbose="ERROR")
            n_channels, sfreq, n_times = len(raw.ch_names), raw.info["sfreq"], raw.n_times
        except Exception:
            epochs = mne.read_epochs_eeglab(path, verbose="ERROR")
            n_channels, sfreq, n_times = (
                len(epochs.ch_names),
                epochs.info["sfreq"],
                len(epochs) * len(epochs.times),
            )
        assert n_channels > 0
        assert sfreq > 0
        assert n_times > 0
    else:
        pytest.fail(f"未知的测试文件类型: {rel_path}")