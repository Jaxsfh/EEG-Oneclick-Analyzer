"""FR-11 输入限制与错误提示（阶段 1 落地读取失败部分）。

规范：specs/01-requirements.md#FR-11、02-pipeline.md 1.5。
"""

from __future__ import annotations

import shutil

import pytest

from core.config import load_config
from reading.loader import InputError, load, validate_input


def test_fr11_corrupt_file_message(corrupt_edf, default_config):
    with pytest.raises(InputError) as excinfo:
        load(corrupt_edf, default_config)
    message = str(excinfo.value)
    assert "读取失败" in message
    assert "corrupt.edf" in message
    assert "Traceback" not in message


def test_fr11_empty_file_message(empty_edf, default_config):
    with pytest.raises(InputError) as excinfo:
        load(empty_edf, default_config)
    assert "为空" in str(excinfo.value)


def test_fr11_missing_file_message(tmp_path, default_config):
    with pytest.raises(InputError) as excinfo:
        load(tmp_path / "not_here.edf", default_config)
    assert "不存在" in str(excinfo.value)


def test_fr11_file_size_limit_message(physionet_r01, default_config):
    config = load_config()
    config["io"]["max_file_size_mb"] = 0.001
    with pytest.raises(InputError) as excinfo:
        validate_input(physionet_r01, config)
    message = str(excinfo.value)
    assert "超过上限" in message
    assert "MB" in message


def test_fr11_non_ascii_path(tmp_path, physionet_r01, default_config):
    target = tmp_path / "脑电 测试" / "被试001.edf"
    target.parent.mkdir(parents=True)
    shutil.copy(physionet_r01, target)
    raw, meta, record = load(target, default_config)
    assert meta["n_channels"] == 64
    assert record.status in ("ok", "degraded")


def test_fr11_unsupported_extension_lists_supported(unsupported_file, default_config):
    with pytest.raises(InputError) as excinfo:
        validate_input(unsupported_file, default_config)
    assert ".bdf" in str(excinfo.value)
    assert ".edf" in str(excinfo.value)