"""配置加载与访问。规范来源：specs/02-pipeline.md 第 6 节。"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "default.yaml"

REQUIRED_SECTIONS = (
    "meta",
    "io",
    "healthcheck",
    "preprocess",
    "spectrum",
    "erp",
    "metrics",
    "interpret",
    "dl",
    "repro",
    "ui",
)


class ConfigError(ValueError):
    """配置缺失、非法或键不存在。不使用隐式默认值兜底。"""


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    config_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if not config_path.is_file():
        raise ConfigError(f"配置文件不存在：{config_path}")
    try:
        with config_path.open(encoding="utf-8") as handle:
            config = yaml.safe_load(handle)
    except yaml.YAMLError as exc:
        raise ConfigError(f"配置文件解析失败：{config_path}（{exc}）") from exc
    if not isinstance(config, dict):
        raise ConfigError(f"配置文件顶层必须是映射：{config_path}")
    validate_config(config)
    return config


def validate_config(config: dict[str, Any]) -> None:
    missing = [name for name in REQUIRED_SECTIONS if name not in config]
    if missing:
        raise ConfigError(f"配置缺少必需顶层节：{', '.join(missing)}")
    seed = config["meta"].get("seed")
    if not isinstance(seed, int):
        raise ConfigError("meta.seed 必须是整数（全局唯一随机种子来源）")


def get(config: dict[str, Any], dotted_key: str) -> Any:
    node: Any = config
    for part in dotted_key.split("."):
        if not isinstance(node, dict) or part not in node:
            raise ConfigError(f"配置键不存在：{dotted_key}（缺失于 {part}）")
        node = node[part]
    return node


def snapshot(config: dict[str, Any]) -> dict[str, Any]:
    """深拷贝，用于步骤记录与复现包，避免运行中修改污染快照。"""
    return copy.deepcopy(config)