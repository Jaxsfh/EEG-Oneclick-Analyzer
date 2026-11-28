"""文档一致性自动测试（审查 01 第 7 项；NFR-04 可维护）。

拦截三类漂移：
1. 追溯矩阵中「已验证 / 部分已验证」行登记的测试名，在 `pytest --collect-only` 中必须存在；
2. 04-interpretation 的规则表编号数必须等于「规则总数：N 条」声明；
3. config 的逐项校准标记必须与 03-validation §3 的机器可读登记表一致。
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from core.config import get, load_config

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TRACEABILITY = PROJECT_ROOT / "specs" / "traceability.md"
INTERPRETATION = PROJECT_ROOT / "specs" / "04-interpretation.md"
VALIDATION = PROJECT_ROOT / "specs" / "03-validation.md"


@pytest.fixture(scope="session")
def collected_node_bases() -> set[str]:
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        capture_output=True, text=True, cwd=str(PROJECT_ROOT), timeout=600,
    )
    assert completed.returncode == 0, completed.stderr[-800:]
    bases: set[str] = set()
    for line in completed.stdout.splitlines():
        node = line.strip()
        if not node.startswith("tests/") or "::" not in node:
            continue
        bases.add(node)
        if "[" in node:
            bases.add(node.split("[", 1)[0])
    return bases


def _matrix_test_refs() -> list[tuple[int, str, list[str]]]:
    """返回 [(行号, 行首单元格, 测试 node 基名)]，仅含状态为已验证的行。"""
    rows = []
    last_file: str | None = None
    for number, line in enumerate(TRACEABILITY.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip().startswith("|"):
            last_file = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        status = cells[-1]
        # 部分已验证行即使注明「阶段 4/5 未实现」也须校验测试名；仅整行未实现的计划行跳过
        if "已验证" not in status or status.lstrip("*").startswith("未实现"):
            continue
        refs: list[str] = []
        for cell in cells:
            for token in re.findall(r"`([^`]+)`", cell):
                if "::" in token:
                    if token.startswith("tests/"):
                        last_file = token.split("::")[0]
                        refs.append(token)
                    elif last_file:
                        refs.append(f"{last_file}{token}")
                elif token.startswith("tests/") and token.endswith(".py"):
                    last_file = token
        if refs:
            rows.append((number, cells[0], refs))
    return rows


def test_nfr04_matrix_test_names_exist(collected_node_bases):
    missing = [
        (number, row, ref)
        for number, row, refs in _matrix_test_refs()
        for ref in refs
        if ref not in collected_node_bases
    ]
    assert missing == [], f"矩阵登记但 collect-only 不存在的测试：{missing}"


def test_nfr04_rule_count_matches_spec():
    text = INTERPRETATION.read_text(encoding="utf-8")
    declared = re.search(r"规则总数：(\d+)\s*条", text)
    assert declared, "04-interpretation 缺少「规则总数：N 条」机器可读声明"
    table_text = text.split("## 4. 规则清单", 1)[1].split("## 5.", 1)[0]
    rule_ids = set(re.findall(r"^\|\s*(R-[A-Z]+-\d+)\s*\|", table_text, flags=re.M))
    assert rule_ids, "04-interpretation 规则表未解析到任何规则编号"
    assert len(rule_ids) == int(declared.group(1)), (
        f"规则表 {len(rule_ids)} 条，声明 {declared.group(1)} 条"
    )


def _calibration_registry() -> dict[str, bool]:
    """解析 03-validation §3 的登记表：config 键 → 是否已校准。"""
    text = VALIDATION.read_text(encoding="utf-8")
    section = text.split("**当前校准状态（机器可读", 1)[1].split("V-01~V-04", 1)[0]
    registry: dict[str, bool] = {}
    for line in section.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        key = re.search(r"`([^`]+)`", cells[0])
        if not key:
            continue
        registry[key.group(1)] = "已校准" in cells[1]
    return registry


def test_nfr04_config_calibration_flags_match_spec():
    registry = _calibration_registry()
    assert "metrics.thresholds.*.calibrated" in registry
    assert "preprocess.epoch.reject_peak_to_peak_uv_calibrated" in registry

    config = load_config()
    assert "uncalibrated" not in get(config, "metrics"), "不得使用全局校准布尔值"

    for key, expected in registry.items():
        if key.endswith(".*.calibrated"):
            entries = get(config, key[: -len(".*.calibrated")])
            assert entries, f"config 缺少 {key}"
            for metric_id, spec in entries.items():
                assert spec.get("calibrated") is expected, (
                    f"{metric_id} 的 calibrated 应为 {expected}，实际 {spec.get('calibrated')}"
                )
        else:
            assert get(config, key) is expected, f"{key} 应为 {expected}"


def _strict_forbidden_words() -> list[str]:
    for line in INTERPRETATION.read_text(encoding="utf-8").splitlines():
        if line.startswith("- **严格禁用词**"):
            return [
                word for word in re.findall(r"`([^`]+)`", line)
                if "." not in word
            ]
    raise AssertionError("04-interpretation 缺少「严格禁用词」条目")


def test_nfr04_forbidden_words_match_spec():
    config = load_config()
    assert set(get(config, "interpret.forbidden_words")) == set(_strict_forbidden_words())


def test_nfr04_rule_templates_avoid_forbidden_words():
    forbidden = _strict_forbidden_words()
    text = INTERPRETATION.read_text(encoding="utf-8")
    table_text = text.split("## 4. 规则清单", 1)[1].split("## 5.", 1)[0]
    violations = []
    for line in table_text.splitlines():
        match = re.match(r"\|\s*(R-[A-Z]+-\d+)\s*\|", line)
        if not match:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        template = cells[2] if len(cells) > 2 else ""
        for word in forbidden:
            if word in template:
                violations.append((match.group(1), word))
    assert violations == [], f"规则模板含严格禁用词：{violations}"


def _conditional_forbidden_words() -> list[str]:
    for line in INTERPRETATION.read_text(encoding="utf-8").splitlines():
        if line.startswith("- **条件式禁用词**"):
            return [
                word for word in re.findall(r"`([^`]+)`", line)
                if "." not in word and "_" not in word
            ]
    raise AssertionError("04-interpretation 缺少「条件式禁用词」条目")


def test_nfr04_conditional_forbidden_words_match_spec():
    config = load_config()
    registered = get(config, "interpret.conditional_forbidden")
    assert set(registered["words"]) == set(_conditional_forbidden_words())
    assert registered["enforcement"] == "manual_review"
    assert not set(registered["words"]) & set(get(config, "interpret.forbidden_words"))