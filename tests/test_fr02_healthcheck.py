"""FR-02 数据体检。规范：specs/01-requirements.md#FR-02、02-pipeline.md 第 2 节。"""

from __future__ import annotations

import mne
import numpy as np
import pytest

from core.config import load_config
from core.pipeline import run_pipeline
from healthcheck.checks import detect_bad_channels, effective_duration_s, run
from metrics.rating import build_table
from reading.loader import eeg_names, load

REQUIRED_FIELDS = [
    "n_channels", "sfreq", "duration_s", "n_events", "event_types",
    "raw_screen_flat_channels", "raw_screen_noisy_channels", "raw_screen_channels",
    "effective_duration_s", "montage_available", "is_epoched", "eog_channels",
]


def test_fr02_healthcheck_fields_complete(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    summary, record = run(raw, meta, default_config, order=2)
    missing = [field for field in REQUIRED_FIELDS if field not in summary]
    assert missing == []
    assert record.requirement == "FR-02"
    assert record.step_id == "S02_healthcheck"
    for metric in ("M-HC-02", "M-HC-03", "M-HC-04"):
        assert metric in record.metrics_after


def test_fr02_raw_screen_not_rated(eeglab_raw, default_config):
    """OI-25 裁决：体检是「原始数据初筛」，M-HC-01 不在此评级。"""
    raw, meta = eeglab_raw
    summary, record = run(raw, meta, default_config, order=2)
    assert "M-HC-01" not in record.metrics_after
    assert summary["raw_screen_kind"] == "原始数据初筛"


def test_fr02_two_calibers_named_and_distinguished(eeglab_raw, default_config):
    """OI-25 裁决：两口径并存且名称不同，只有「用于插值的坏道」进入评级。"""
    from preprocess.bads import run_detect

    raw, meta = eeglab_raw
    summary, _ = run(raw, meta, default_config, order=2)
    _, detect_record, bads = run_detect(raw, default_config, order=5)
    assert detect_record.metrics_after["bads_kind"] == "用于插值的坏道"
    assert "M-HC-01" in detect_record.metrics_after
    assert summary["raw_screen_kind"] != detect_record.metrics_after["bads_kind"]
    assert detect_record.metrics_after["bads_for_interpolation"] == bads


def test_fr02_healthcheck_does_not_modify_data(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    before = raw.get_data().copy()
    run(raw, meta, default_config, order=2)
    assert np.array_equal(before, raw.get_data())


def test_fr02_detect_flat_channel(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    data = raw.get_data().copy()
    names = eeg_names(raw)
    target = names[5]
    data[raw.ch_names.index(target)] = 0.0
    injected = mne.io.RawArray(data, raw.info.copy(), verbose="ERROR")
    detection = detect_bad_channels(injected, default_config)
    assert target in detection["flat_channels"]
    assert target in detection["bad_channels"]


def test_fr02_detect_noisy_channel(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    data = raw.get_data().copy()
    names = eeg_names(raw)
    target = names[10]
    data[raw.ch_names.index(target)] *= 200.0
    injected = mne.io.RawArray(data, raw.info.copy(), verbose="ERROR")
    detection = detect_bad_channels(injected, default_config)
    assert target in detection["noisy_channels"]
    assert detection["max_variance_z"] > default_config["healthcheck"]["noisy_z_threshold"]


def test_fr02_no_events_summary(no_events_raw, default_config):
    raw, meta = no_events_raw
    summary, record = run(raw, meta, default_config, order=2)
    assert summary["n_events"] == 0
    assert summary["event_types"] == {}


def test_fr02_few_channels_degraded(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    picks = eeg_names(raw)[:3]
    few = raw.copy().pick(picks)
    few_meta = {**meta, "n_channels": len(picks)}
    summary, record = run(few, few_meta, default_config, order=2)
    assert record.status == "degraded"
    assert "通道数" in record.reason


def _minimal_meta(n_channels: int) -> dict:
    return {
        "n_events": 0, "event_types": {}, "montage_available": True,
        "is_epoched": False, "eog_channels": [], "n_channels": n_channels,
    }


@pytest.mark.parametrize("n_channels", [1, 2])
def test_fr02_mhc03_unavailable_when_fewer_than_three_channels(
    eeglab_raw, default_config, n_channels
):
    """审查 01 S3：通道数 < 3 时 M-HC-03 必须为 None 且评级不可用，不得填 0.0。"""
    raw, meta = eeglab_raw
    few = raw.copy().pick(eeg_names(raw)[:n_channels])
    detection = detect_bad_channels(few, default_config)
    assert detection["max_variance_z"] is None
    assert "通道数 < 3" in detection["max_variance_z_reason"]
    assert detection["variance_z"] == {}

    _, record = run(few, _minimal_meta(n_channels), default_config, order=2)
    assert record.metrics_after["M-HC-03"] is None
    row = next(
        item for item in build_table([record], default_config)
        if item["metric_id"] == "M-HC-03"
    )
    assert row["rating"] == "unavailable"
    assert "通道数 < 3" in row["unavailable_reason"]


def test_fr02_mhc03_unavailable_when_variances_equal(make_synthetic_raw, default_config):
    """审查 01 S3：方差全相等时 z 分数无意义，M-HC-03 为 None 且评级不可用。"""
    raw = make_synthetic_raw(n_channels=4, kind="flat")
    detection = detect_bad_channels(raw, default_config)
    assert detection["max_variance_z"] is None
    assert "方差" in detection["max_variance_z_reason"]

    _, record = run(raw, _minimal_meta(4), default_config, order=2)
    assert record.metrics_after["M-HC-03"] is None
    row = next(
        item for item in build_table([record], default_config)
        if item["metric_id"] == "M-HC-03"
    )
    assert row["rating"] == "unavailable"
    assert "方差" in row["unavailable_reason"]


def test_fr02_epoched_summary_uncomputed_fields_none(epoched_set, default_config):
    """审查 01 M12：已分段输入未计算的体检字段用 None + 注明，不得填 0.0 或空列表。"""
    result = run_pipeline(epoched_set, default_config)
    summary = result.summary
    assert summary["raw_screen_flat_channels"] is None
    assert summary["raw_screen_noisy_channels"] is None
    assert summary["max_variance_z"] is None
    assert summary["uncomputed_note"] == "已分段输入未计算"
    assert set(summary["uncomputed_fields"]) == {
        "raw_screen_flat_channels", "raw_screen_noisy_channels", "max_variance_z",
    }


def test_fr02_epoched_m_hc_04_matches_summary(epoched_set, default_config):
    """审查 02 M12：已分段输入的 M-HC-04 必须写入 S02 记录并与摘要一致。"""
    from core.pipeline import run_pipeline

    result = run_pipeline(epoched_set, default_config)
    record = result.record("S02_healthcheck")
    assert record.metrics_after["M-HC-04"] == result.summary["effective_duration_s"]
    assert result.summary["effective_duration_s"] > 0


def test_fr02_effective_duration_uses_configured_flat_fraction(make_synthetic_raw):
    """审查 01 M8：有效时长的平坦通道占比阈值来自 config，且改动确实生效。"""
    raw = make_synthetic_raw(n_channels=4, duration=10.0, kind="noise")
    data = raw.get_data().copy()
    data[[0, 1]] = 0.0
    injected = mne.io.RawArray(data, raw.info.copy(), verbose="ERROR")
    detection = detect_bad_channels(injected, load_config())
    assert set(detection["flat_channels"]) == set(eeg_names(injected)[:2])

    strict = load_config()
    strict["healthcheck"]["flat_majority_fraction"] = 0.5
    relaxed = load_config()
    relaxed["healthcheck"]["flat_majority_fraction"] = 0.6
    assert effective_duration_s(injected, strict, detection["flat_mask"]) == 0.0
    assert effective_duration_s(injected, relaxed, detection["flat_mask"]) > 9.0