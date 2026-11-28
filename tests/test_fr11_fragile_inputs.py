"""FR-11 脆弱输入回归（审查 01 的 8 个探针固化）。

覆盖：空文件、单通道、极短 SET、极短 EDF（仅含 BAD_ACQ_SKIP 标注）、
无事件 8 通道、无事件 16 通道、全平坦、单通道全平坦。

输入全部在测试运行时生成，不入库大文件；合成信号只用于健壮性探针，
**不是数据集**，不得用于任何指标或结论（总则）。
"""

from __future__ import annotations

import mne
import pytest

from copy import deepcopy

from core.pipeline import run_pipeline
from core.step_record import VALID_STATUS
from preprocess.filters import ParamError
from reading.loader import InputError

pytestmark = pytest.mark.requires_data


def _eeglab_crop(eeglab_set, duration: float):
    mne.set_log_level("ERROR")
    raw = mne.io.read_raw_eeglab(eeglab_set, preload=True, eog="auto", verbose="ERROR")
    return raw.crop(0, duration).load_data()


def _eeg_names(raw) -> list[str]:
    return [raw.ch_names[i] for i in mne.pick_types(raw.info, eeg=True)]


def _export(raw, path, fmt: str):
    mne.export.export_raw(path, raw, fmt=fmt, overwrite=True)
    return path


def _assert_runs_without_failure(result) -> None:
    assert all(r.status in VALID_STATUS for r in result.records)
    assert not any(r.status == "failed" for r in result.records)


def test_fr11_probe_empty_file_readable_error(tmp_path, default_config):
    path = tmp_path / "empty.edf"
    path.write_bytes(b"")
    with pytest.raises(InputError) as excinfo:
        run_pipeline(path, default_config)
    assert "文件为空" in str(excinfo.value)


def test_fr11_probe_single_channel_runs(eeglab_set, tmp_path, default_config):
    raw = _eeglab_crop(eeglab_set, 10.0)
    raw.pick(_eeg_names(raw)[:1])
    path = _export(raw, tmp_path / "single.edf", "edf")
    result = run_pipeline(path, default_config)
    _assert_runs_without_failure(result)
    assert result.record("S02_healthcheck").status == "degraded"
    assert result.record("S08_ica_fit").status == "skipped"


def test_fr11_probe_single_channel_flat_runs(make_synthetic_raw, tmp_path, default_config):
    path = _export(make_synthetic_raw(n_channels=1, kind="flat"), tmp_path / "flat1.edf", "edf")
    result = run_pipeline(path, default_config)
    _assert_runs_without_failure(result)
    assert result.record("S05_bads_detect").status == "degraded"
    assert result.record("S07_rereference").status == "degraded"
    assert result.record("S12_spectrum").status == "degraded"


def test_fr11_probe_very_short_set_runs(eeglab_set, tmp_path, default_config):
    path = _export(_eeglab_crop(eeglab_set, 0.5), tmp_path / "very_short.set", "eeglab")
    result = run_pipeline(path, default_config)
    _assert_runs_without_failure(result)


def test_fr11_probe_very_short_edf_with_bad_acq_skip_runs(
    eeglab_set, tmp_path, default_config
):
    short = _eeglab_crop(eeglab_set, 0.5)
    short.pick(_eeg_names(short)[:8])
    short.set_annotations(mne.Annotations([], [], []), verbose="ERROR")
    path = _export(short, tmp_path / "very_short_bad_marker.edf", "edf")

    back = mne.io.read_raw_edf(path, preload=True, verbose="ERROR")
    assert [str(ann["description"]) for ann in back.annotations] == ["BAD_ACQ_SKIP"]

    result = run_pipeline(path, default_config)
    _assert_runs_without_failure(result)
    assert result.summary["n_events"] == 0
    assert result.record("S11_epoch").status == "skipped"


def test_fr11_probe_no_events_8_channels_runs(make_synthetic_raw, tmp_path, default_config):
    path = _export(make_synthetic_raw(n_channels=8, kind="noise"), tmp_path / "noise8.edf", "edf")
    result = run_pipeline(path, default_config)
    _assert_runs_without_failure(result)
    assert result.summary["n_events"] == 0
    assert result.record("S05_bads_detect").status == "degraded"
    assert result.record("S07_rereference").status == "degraded"
    assert result.record("S08_ica_fit").status == "skipped"


def test_fr11_probe_no_events_16_channels_runs(make_synthetic_raw, tmp_path, default_config):
    path = _export(make_synthetic_raw(n_channels=16, kind="noise"), tmp_path / "noise16.edf", "edf")
    result = run_pipeline(path, default_config)
    _assert_runs_without_failure(result)
    assert result.summary["n_events"] == 0
    assert result.record("S05_bads_detect").status == "degraded"
    assert result.record("S07_rereference").status == "degraded"
    assert result.record("S08_ica_fit").status == "skipped"


def test_fr11_probe_all_flat_runs(make_synthetic_raw, tmp_path, default_config):
    path = _export(make_synthetic_raw(n_channels=8, kind="flat"), tmp_path / "flat8.edf", "edf")
    result = run_pipeline(path, default_config)
    _assert_runs_without_failure(result)
    assert result.summary["raw_screen_ratio"] == 1.0
    assert result.record("S05_bads_detect").status == "degraded"
    assert result.record("S07_rereference").status == "degraded"
    assert result.record("S12_spectrum").status == "degraded"
    assert result.record("S14_metrics").status == "ok"

@pytest.mark.parametrize(
    "dotted,value,needle",
    [
        ("preprocess.ica.n_components", 0, "ICA 成分数"),
        ("preprocess.epoch.tmin", 0.8, "tmin"),
        ("preprocess.epoch.reject_peak_to_peak_uv", -100, "峰峰值"),
        ("dl.ic_threshold", 2.0, "ICLabel 剔除阈值"),
    ],
)
def test_fr11_expert_invalid_param_readable_error(short_edf, default_config, dotted, value, needle):
    """审查 02 M11：FR-11 边界下非法专家参数应为可读 ParamError，不得抛原生异常。"""
    config = deepcopy(default_config)
    node = config
    parts = dotted.split(".")
    for part in parts[:-1]:
        node = node[part]
    node[parts[-1]] = value
    with pytest.raises(ParamError) as excinfo:
        run_pipeline(short_edf, config)
    assert needle in str(excinfo.value)
