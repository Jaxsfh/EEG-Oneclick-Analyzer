"""NFR-01 性能：典型 64 通道数据默认流程 wall-clock。"""

from __future__ import annotations

import time

import mne
import pytest

from core.config import get
from core.pipeline import run_pipeline


@pytest.mark.slow
def test_nfr01_default_pipeline_runtime(
    physionet_r01, physionet_r04, default_config, tmp_path
):
    """PhysioNet S001 R01+R04 拼接（64 通道、160 Hz、186 s、约 30 事件）。"""
    mne.set_log_level("ERROR")
    first = mne.io.read_raw_edf(physionet_r01, preload=True, verbose="ERROR")
    second = mne.io.read_raw_edf(physionet_r04, preload=True, verbose="ERROR")
    typical = mne.concatenate_raws([first, second], verbose="ERROR")
    path = tmp_path / "typical.edf"
    mne.export.export_raw(path, typical, fmt="edf", overwrite=True, verbose="ERROR")

    start = time.perf_counter()
    result = run_pipeline(path, default_config, figures_dir=tmp_path / "figures")
    elapsed = time.perf_counter() - start

    assert result.summary["n_channels"] == 64
    assert result.summary["duration_s"] >= 180.0
    assert result.summary["n_events"] >= 30
    assert len(result.records) == 14
    assert result.record("S14_metrics").status == "ok"
    limit = float(get(default_config, "performance.max_runtime_s"))
    assert elapsed <= limit, f"默认流程耗时 {elapsed:.2f} s，超过 NFR-01 上限 {limit:.0f} s"
    print(f"NFR-01 runtime: {elapsed:.2f} s")