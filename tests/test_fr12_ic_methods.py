"""FR-12 ICLabel 默认路径、降级边界与权重/输入频带披露（阶段 5 对照仍待做）。"""

from __future__ import annotations

from copy import deepcopy

from preprocess.ica.classify import choose_method, iclabel_weight_info


def test_fr12_iclabel_default(eeglab_raw, default_config):
    raw, _ = eeglab_raw
    method, reason = choose_method(raw, True, default_config)
    assert method == "iclabel"
    assert "默认" in reason


def test_fr12_rule_method_switch(eeglab_raw, default_config):
    raw, _ = eeglab_raw
    config = deepcopy(default_config)
    config["dl"]["ic_method"] = "rule"
    method, reason = choose_method(raw, True, config)
    assert method == "rule"
    assert "配置指定" in reason


def test_fr12_fallback_without_montage(eeglab_raw, default_config):
    raw, _ = eeglab_raw
    method, reason = choose_method(raw, False, default_config)
    assert method == "rule"
    assert "电极位置缺失" in reason


def test_fr12_iclabel_fallback_8_to_15_channels(make_synthetic_raw, default_config):
    """审查 02 M14：8–15 通道统一退回规则法，16 通道才用 ICLabel。"""
    for n_channels in (8, 12, 15):
        raw = make_synthetic_raw(n_channels=n_channels)
        method, reason = choose_method(raw, True, default_config)
        assert method == "rule", n_channels
        assert "16" in reason
    raw16 = make_synthetic_raw(n_channels=16)
    method, _ = choose_method(raw16, True, default_config)
    assert method == "iclabel"


def test_fr12_iclabel_weight_pinned():
    """审查 02 M14：已安装 mne-icalabel 的权重文件须可定位并计算 SHA256。"""
    info = iclabel_weight_info()
    assert info["model_name"] == "ICLabel"
    assert info["status"] == "pinned"
    assert info["backend"] in ("onnx", "torch")
    assert info["weight_file"]
    assert len(info["sha256"]) == 64


def test_fr12_model_name_and_version_recorded(eeglab_pipeline):
    record = eeglab_pipeline.record("S09_ica_classify")
    assert record.metrics_after["method"] == "iclabel"
    assert record.metrics_after["model_name"] == "ICLabel"
    assert record.metrics_after["model_version"]
    weight = record.metrics_after["iclabel_weight"]
    assert weight["status"] == "pinned"
    assert weight["sha256"]


def test_fr12_input_band_disclosed(eeglab_pipeline):
    """审查 02 M14：S09 记录须披露 1–100 Hz 设计频带与 1–40 Hz 实际输入。"""
    weight = eeglab_pipeline.record("S09_ica_classify").metrics_after["iclabel_weight"]
    assert "1–100" in weight["input_band_assumption"]
    assert "1–40" in weight["input_band_assumption"]
    assert "人工金标准" in weight["validation_scope"]