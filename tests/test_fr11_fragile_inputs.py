"""FR-11 脆弱输入回归（审查 01 的 8 个探针固化）。

覆盖：空文件、单通道、极短 SET、极短 EDF（仅含 BAD_ACQ_SKIP 标注）、
无事件 8 通道、无事件 16 通道、全平坦、单通道全平坦。

输入全部在测试运行时生成，不入库大文件；合成信号只用于健壮性探针，
**不是数据集**，不得用于任何指标或结论（总则）。
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import mne
import pytest
from streamlit.testing.v1 import AppTest

from core.pipeline import run_pipeline
from core.step_record import VALID_STATUS
from export.report import build_report
from export.repro import build_bundle
from interpret.engine import interpret
from preprocess.filters import ParamError
from reading.loader import InputError, load
from ui.view import build_view, select_upload_entry

pytestmark = pytest.mark.requires_data
APP = Path(__file__).resolve().parents[1] / "src" / "ui" / "app.py"


def _eeglab_crop(eeglab_set, duration: float):
    mne.set_log_level("ERROR")
    raw = mne.io.read_raw_eeglab(eeglab_set, preload=True, eog="auto", verbose="ERROR")
    return raw.crop(0, duration).load_data()


def _eeg_names(raw) -> list[str]:
    return [raw.ch_names[i] for i in mne.pick_types(raw.info, eeg=True)]


def _export(raw, path, fmt: str):
    mne.export.export_raw(path, raw, fmt=fmt, overwrite=True)
    return path


def _duplicate_events_set(eeglab_set, tmp_path):
    raw = _eeglab_crop(eeglab_set, 10.0)
    raw.set_annotations(mne.Annotations(
        onset=[1.0, 1.0, 3.0, 5.0, 7.0],
        duration=[0.0] * 5,
        description=["T0", "T1", "T0", "T1", "T0"],
    ))
    return _export(raw, tmp_path / "duplicate_events.set", "eeglab")


def _single_empty_condition_set(eeglab_set, tmp_path):
    raw = _eeglab_crop(eeglab_set, 10.0)
    raw.set_annotations(mne.Annotations(
        onset=[0.0, 1.0, 3.0, 5.0, 7.0],
        duration=[0.0] * 5,
        description=["empty", "T0", "T1", "T0", "T1"],
    ))
    return _export(raw, tmp_path / "single_empty_condition.set", "eeglab")


def _status_bdf_with_residual_bad(eeglab_set, tmp_path) -> tuple[Path, str]:
    """63 个 EEG + 非末尾 Status；1 个坏道不插值，S12 只剩 62 个可用通道。"""
    import numpy as np

    base = _eeglab_crop(eeglab_set, 4.0)
    eeg = base.get_data(picks=mne.pick_types(base.info, eeg=True))
    standard = list(mne.channels.make_standard_montage("standard_1020").ch_names[:63])
    names = standard[:]
    names.insert(10, "Status")
    data = np.vstack([eeg[i % eeg.shape[0]] for i in range(64)])
    types = ["eeg"] * 64
    types[10] = "stim"
    data[10] = 0.0
    bad_index = 30
    data[bad_index] += np.random.default_rng(11).normal(
        scale=3e-4, size=data.shape[1]
    )
    data[10, 100] = 1.0
    data[10, 300] = 2.0
    info = mne.create_info(names, float(base.info["sfreq"]), types)
    raw = mne.io.RawArray(data, info, verbose="ERROR")
    raw.set_annotations(mne.Annotations([], [], []))
    path = tmp_path / "status_residual_bad.bdf"
    mne.export.export_raw(path, raw, fmt="bdf", overwrite=True, verbose="ERROR")
    return path, names[bad_index]


def _assert_runs_without_failure(result) -> None:
    assert all(r.status in VALID_STATUS for r in result.records)
    assert not any(r.status == "failed" for r in result.records)


def test_fr11_probe_empty_file_readable_error(tmp_path, default_config):
    path = tmp_path / "empty.edf"
    path.write_bytes(b"")
    with pytest.raises(InputError) as excinfo:
        run_pipeline(path, default_config)
    assert "文件为空" in str(excinfo.value)


def test_fr11_isolated_eeg_readable_error(tmp_path, default_config):
    path = tmp_path / "lonely.eeg"
    path.write_bytes(b"not a BrainVision header")
    with pytest.raises(InputError) as excinfo:
        load(path, default_config)
    message = str(excinfo.value)
    assert ".eeg" in message and ".vhdr" in message
    assert "不含头信息" in message


def test_fr11_brainvision_vhdr_missing_eeg(tmp_path, default_config):
    path = tmp_path / "lonely.vhdr"
    path.write_text("Brain Vision Core Data Format 1.0\n", encoding="utf-8")
    with pytest.raises(InputError) as excinfo:
        load(path, default_config)
    message = str(excinfo.value)
    assert ".eeg" in message and "同时上传" in message


def test_fr11_isolated_companion_files(tmp_path, default_config):
    for suffix in (".fdt", ".vmrk"):
        path = tmp_path / f"lonely{suffix}"
        path.write_bytes(b"companion")
        with pytest.raises(InputError) as excinfo:
            load(path, default_config)
        assert "不能单独读取" in str(excinfo.value)


def test_fr11_neuracle_evt_bdf_only_readable_error(tmp_path, default_config):
    event = tmp_path / "evt.bdf"
    event.write_bytes(b"event-only placeholder")
    with pytest.raises(InputError) as excinfo:
        load(event, default_config)
    message = str(excinfo.value)
    assert "检测到事件文件 evt.bdf" in message
    assert "data.bdf" in message

    with pytest.raises(InputError) as excinfo:
        select_upload_entry([event])
    assert "检测到事件文件 evt.bdf" in str(excinfo.value)


def test_fr11_nonterminal_status_bad_full_flow(
    eeglab_set, tmp_path, default_config
):
    """BDF 的 Status 在非末尾、且残留 1 个坏道时，全流程不得数组越界。"""
    path, bad_name = _status_bdf_with_residual_bad(eeglab_set, tmp_path)
    config = deepcopy(default_config)
    config["preprocess"]["bads"]["interpolate"] = False
    result = run_pipeline(path, config, figures_dir=tmp_path / "figures")
    _assert_runs_without_failure(result)
    assert result.meta["event_source"].startswith("刺激通道")
    assert bad_name in result.record("S05_bads_detect").metrics_after["bads_for_interpolation"]

    spectrum = result.analysis["spectrum"]
    record = result.record("S12_spectrum")
    excluded = record.metrics_after["excluded_bads"]
    assert bad_name in excluded
    assert len(spectrum["ch_names"]) == 63 - len(excluded)
    assert spectrum["psd_shape"][0] == len(spectrum["ch_names"])
    assert len(record.metrics_after["aperiodic_fit"]) == len(spectrum["ch_names"])
    assert all(
        len(values) == len(spectrum["ch_names"])
        for values in spectrum["band_power_absolute_uv2"].values()
    )

    assert interpret(result, config)
    report = build_report(result, config)
    assert "个坏道未参与频谱" in report.html
    assert build_bundle(result, path, tmp_path / "bdf.zip").path.is_file()


def test_fr11_corrupt_bdf_gdf_cnt_readable_error(tmp_path, default_config):
    for suffix, label in ((".bdf", "BDF"), (".gdf", "GDF"), (".cnt", "CNT")):
        path = tmp_path / f"broken{suffix}"
        path.write_bytes(b"not a valid eeg file" * 20)
        with pytest.raises(InputError) as excinfo:
            load(path, default_config)
        message = str(excinfo.value)
        assert f"{label} 读取失败" in message
        assert "Traceback" not in message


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

def test_fr11_duplicate_events_full_flow_report(
    eeglab_set, tmp_path, default_config
):
    """用户实测：同采样点重复事件默认 drop，全流程、界面与报告均显式说明。"""
    config = deepcopy(default_config)
    assert config["preprocess"]["epoch"]["event_repeated"] == "drop"
    path = _duplicate_events_set(eeglab_set, tmp_path)
    result = run_pipeline(path, config)
    _assert_runs_without_failure(result)

    record = result.record("S11_epoch")
    assert record.status == "degraded"
    assert record.params["event_repeated"] == "drop"
    assert record.metrics_after["n_total"] == 5
    assert record.metrics_after["n_repeated_events"] == 1
    assert record.metrics_after["n_repeated_event_samples"] == 1
    assert record.metrics_after["repeated_event_labels"] == ["T0", "T1"]
    assert record.metrics_after["n_repeated_events_dropped"] == 1
    assert "检测到 1 个同采样点重复事件" in record.reason
    assert "已按 drop 策略保留首个并丢弃其余" in record.reason

    items = interpret(result, config)
    assert items
    bundle = build_report(result, config)
    for token in (
        "同采样点重复事件策略",
        "同采样点丢弃重复事件数",
        "检测到 1 个同采样点重复事件",
        "已按 drop 策略保留首个并丢弃其余",
    ):
        assert token in bundle.html, token

    view = build_view(result, True, True, "novice", config)
    s11 = next(section for section in view.step_sections if section.step_id == "S11_epoch")
    assert "同采样点重复事件" in s11.reason


def test_fr11_all_epochs_rejected_full_flow_bundle(
    eeglab_set, tmp_path, default_config
):
    """全部 epoch 被拒绝：S11 拒绝原因图、S13 skipped、报告与复现包均成功。"""
    config = deepcopy(default_config)
    config["preprocess"]["epoch"]["reject_peak_to_peak_uv"] = 1.0
    result = run_pipeline(eeglab_set, config, figures_dir=tmp_path)
    _assert_runs_without_failure(result)

    s11 = result.record("S11_epoch")
    assert s11.status == "degraded"
    assert s11.metrics_after["M-EPO-01"] == 0.0
    assert s11.metrics_after["M-EPO-02"]
    assert "所有候选 epoch 均被丢弃" in s11.reason
    assert s11.figures
    image = Path(s11.figures[0]["path"])
    assert image.is_file() and image.stat().st_size > 0
    assert result.record("S13_erp").status == "skipped"

    assert interpret(result, config)
    bundle = build_report(result, config)
    assert bundle.html
    repro = build_bundle(result, eeglab_set, tmp_path / "all_rejected_bundle.zip")
    assert repro.path.is_file()


def test_fr11_single_empty_condition_full_flow_bundle(
    eeglab_set, tmp_path, default_config
):
    """单条件为空：S11/S13 标记、报告跳过平均、复现包成功。"""
    config = deepcopy(default_config)
    path = _single_empty_condition_set(eeglab_set, tmp_path)
    result = run_pipeline(path, config, figures_dir=tmp_path)
    _assert_runs_without_failure(result)

    s11 = result.record("S11_epoch")
    assert s11.status == "degraded"
    assert "empty" in s11.metrics_after["empty_conditions"]
    s13 = result.record("S13_erp")
    assert s13.status == "degraded"
    assert "empty" in s13.metrics_after["empty_conditions"]
    assert s13.metrics_after["per_condition"]["empty"]["n_trials"] == 0
    assert s13.metrics_after["per_condition"]["empty"]["peaks"] == []

    assert interpret(result, config)
    bundle = build_report(result, config)
    erp_row = next(
        row for row in bundle.context["erp"]["conditions"]
        if row["condition"] == "empty"
    )
    assert erp_row["n_trials"] == "0"
    assert bundle.context["erp"]["image"]
    repro = build_bundle(result, path, tmp_path / "single_empty_bundle.zip")
    assert repro.path.is_file()


def _assert_psd_refusal_and_report(result, config):
    items = interpret(result, config)
    psd = [item for item in items if item.rule_id == "R-PSD-03"]
    assert psd, [item.rule_id for item in items]
    assert psd[0].is_refusal
    bundle = build_report(result, config)
    assert bundle.context["spectrum"]["band_rows"]
    assert all(row["relative"] == "不可用" for row in bundle.context["spectrum"]["band_rows"])
    assert bundle.html


def test_fr11_all_flat_8ch_interpret_report(
    make_synthetic_raw, tmp_path, default_config
):
    path = _export(make_synthetic_raw(n_channels=8, kind="flat"), tmp_path / "flat8.edf", "edf")
    result = run_pipeline(path, default_config)
    _assert_psd_refusal_and_report(result, default_config)


def test_fr11_no_events_8ch_all_bad_interpret_report(
    make_synthetic_raw, tmp_path, default_config
):
    path = _export(make_synthetic_raw(n_channels=8, kind="noise"), tmp_path / "noise8.edf", "edf")
    result = run_pipeline(path, default_config)
    assert result.summary["n_events"] == 0
    assert result.record("S05_bads_detect").status == "degraded"
    _assert_psd_refusal_and_report(result, default_config)


def test_fr11_all_epochs_rejected_interpret_report(
    eeglab_set, default_config
):
    config = deepcopy(default_config)
    config["preprocess"]["epoch"]["reject_peak_to_peak_uv"] = 1.0
    result = run_pipeline(eeglab_set, config)
    assert result.record("S11_epoch").metrics_after["M-EPO-01"] == 0.0
    _assert_psd_refusal_and_report(result, config)


def test_fr11_single_flat_channel_interpret_report(
    eeglab_set, tmp_path, default_config
):
    raw = mne.io.read_raw_eeglab(eeglab_set, preload=True, eog="auto", verbose="ERROR")
    raw.crop(0, 10).load_data()
    picks = mne.pick_types(raw.info, eeg=True)
    raw.pick([raw.ch_names[picks[0]]])
    raw._data[:] = 0.0
    path = _export(raw, tmp_path / "single_flat.edf", "edf")
    result = run_pipeline(path, default_config)
    _assert_psd_refusal_and_report(result, default_config)


def test_fr11_streamlit_corrupt_file_readable_error(corrupt_edf):
    """FR-11：界面读取坏文件时只显示自然语言错误，不暴露 traceback。"""
    app = AppTest.from_file(str(APP), default_timeout=180)
    app.run()
    app.file_uploader[0].upload(Path(corrupt_edf).name, Path(corrupt_edf).read_bytes())
    app.run()
    next(button for button in app.button if button.label == "一键分析").click()
    app.run()
    assert not app.exception
    assert app.error
    assert any("读取失败" in item.value or "损坏" in item.value for item in app.error)


def test_fr11_streamlit_isolated_eeg_readable_error(tmp_path):
    path = tmp_path / "lonely.eeg"
    path.write_bytes(b"not a BrainVision header")
    app = AppTest.from_file(str(APP), default_timeout=60)
    app.run()
    app.file_uploader[0].upload(path.name, path.read_bytes())
    app.run()
    next(button for button in app.button if button.label == "一键分析").click()
    app.run()
    assert not app.exception
    assert any(
        ".eeg" in item.value and ".vhdr" in item.value for item in app.error
    )


@pytest.mark.parametrize(
    "dotted,value,needle",
    [
        ("preprocess.ica.n_components", 0, "ICA 成分数"),
        ("preprocess.epoch.tmin", 0.8, "tmin"),
        ("preprocess.epoch.reject_peak_to_peak_uv", -100, "峰峰值"),
        ("preprocess.epoch.event_repeated", "skip", "event_repeated"),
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
