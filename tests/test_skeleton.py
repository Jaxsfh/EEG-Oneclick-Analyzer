"""骨架冒烟测试：只验证配置管理与日志基础设施，不含业务逻辑。

业务测试从阶段 1 起按需求编号添加，见 specs/traceability.md。
"""

from __future__ import annotations

import logging

import pytest

from core.config import REQUIRED_SECTIONS, ConfigError, get, load_config, snapshot
from core.logging_setup import LOGGER_NAME, setup_logging


def test_skeleton_config_loads_required_sections(default_config):
    for section in REQUIRED_SECTIONS:
        assert section in default_config


def test_skeleton_config_missing_key_raises(default_config):
    with pytest.raises(ConfigError):
        get(default_config, "preprocess.bandpass.not_a_real_key")


def test_skeleton_config_missing_file_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.yaml")


def test_skeleton_seed_has_single_source(default_config):
    assert get(default_config, "preprocess.ica.random_state") == get(
        default_config, "meta.seed"
    )


def test_skeleton_snapshot_is_independent(default_config):
    copy = snapshot(default_config)
    copy["meta"]["seed"] = -1
    assert default_config["meta"]["seed"] != -1


def test_skeleton_thresholds_flagged_uncalibrated(default_config):
    """审查 01 M14：校准标记逐项登记，不再使用全局布尔值。"""
    thresholds = get(default_config, "metrics.thresholds")
    assert thresholds
    assert all(entry.get("calibrated") is False for entry in thresholds.values())
    assert get(default_config, "preprocess.epoch.reject_peak_to_peak_uv_calibrated") is True


def test_skeleton_logging_setup_writes_file(tmp_path):
    log_path = tmp_path / "run.log"
    logger = setup_logging(level=logging.INFO, log_file=log_path)
    logger.info("骨架自检")
    assert logger.name == LOGGER_NAME
    assert log_path.exists()
    assert "骨架自检" in log_path.read_text(encoding="utf-8")
    setup_logging(level=logging.INFO)