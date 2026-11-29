"""流水线运行器：按固定顺序执行步骤并收集步骤记录。

规范来源：specs/02-pipeline.md 第 0 节步骤链。
覆盖完整步骤链 S01_read ~ S14_metrics；已分段输入只做读取、体检与 S12~S14。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import mne

from analysis.erp import run as run_erp
from analysis.spectrum import run as run_spectrum
from core.config import load_config, snapshot
from core.step_record import StepRecord
from healthcheck.checks import run as run_healthcheck
from metrics.rating import run as run_metrics
from preprocess.bads import run_detect, run_interpolate
from preprocess.epoch import run_epoch
from preprocess.filters import run_bandpass, run_notch
from preprocess.ica.run import run_apply, run_classify, run_fit
from preprocess.reference import run_rereference
from reading.loader import load


@dataclass
class PipelineResult:
    data: Any
    meta: dict[str, Any]
    summary: dict[str, Any]
    records: list[StepRecord] = field(default_factory=list)
    config_snapshot: dict[str, Any] = field(default_factory=dict)
    analysis: dict[str, Any] = field(default_factory=dict)
    processed_raw: Any = None

    def record(self, step_id: str) -> StepRecord:
        for item in self.records:
            if item.step_id == step_id:
                return item
        raise KeyError(f"步骤记录不存在：{step_id}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "meta": self.meta,
            "summary": self.summary,
            "records": [r.to_dict() for r in self.records],
            "config": self.config_snapshot,
        }


def _attach_drop_summary(summary: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    if "drop_channels_requested" not in meta:
        return summary
    return {
        **summary,
        "drop_channels_requested": list(meta["drop_channels_requested"]),
        "drop_channels_applied": list(meta["drop_channels_applied"]),
        "drop_channels_missing": list(meta["drop_channels_missing"]),
        "n_channels_before_drop": int(meta["n_channels_before_drop"]),
        "n_dropped_channels": int(meta["n_dropped_channels"]),
    }


def run_pipeline(
    path: str | Path,
    config: dict[str, Any] | None = None,
    figures_dir: str | Path | None = None,
) -> PipelineResult:
    """默认配置下无需人工干预跑完完整步骤链 S01~S14（FR-03 验收）。"""
    cfg = config if config is not None else load_config()
    frozen = snapshot(cfg)

    raw, meta, read_record = load(path, frozen, order=1)
    records = [read_record]
    if not isinstance(raw, mne.io.BaseRaw):
        meta = {
            **meta,
            "preprocess_quality_assessable": False,
            "epoched_limitation_note": (
                "输入已是分段数据，本工具未对其做预处理，因此无法评价其预处理质量。"
            ),
        }
        summary, hc_record = _summarize_epoched(raw, meta, frozen)
        summary = _attach_drop_summary(summary, meta)
        records.append(hc_record)
        records.extend(_skipped_chain_for_epoched(raw, frozen))
        analysis_records, analysis = _run_analysis(
            raw, frozen, meta, figures_dir, start_order=12, prior_records=records
        )
        records.extend(analysis_records)
        return PipelineResult(raw, meta, summary, records, frozen, analysis)
    meta = {**meta, "preprocess_quality_assessable": True, "epoched_limitation_note": None}

    summary, hc_record = run_healthcheck(raw, meta, frozen, order=2)
    summary = _attach_drop_summary(summary, meta)
    records.append(hc_record)

    original = raw.copy()
    raw, notch_record = run_notch(raw, frozen, order=3, figures_dir=figures_dir)
    records.append(notch_record)
    raw, bandpass_record = run_bandpass(
        raw, frozen, order=4, reference_raw=original, figures_dir=figures_dir
    )
    records.append(bandpass_record)
    raw, detect_record, bads = run_detect(raw, frozen, order=5, figures_dir=figures_dir)
    records.append(detect_record)
    raw, interpolate_record = run_interpolate(
        raw, frozen, order=6, bads=bads, figures_dir=figures_dir
    )
    records.append(interpolate_record)
    raw, reference_record = run_rereference(raw, frozen, order=7, figures_dir=figures_dir)
    records.append(reference_record)
    raw, ica, fit_record = run_fit(raw, frozen, order=8, figures_dir=figures_dir)
    records.append(fit_record)
    classification, classify_record = run_classify(
        raw, ica, frozen, order=9, meta=meta, figures_dir=figures_dir
    )
    records.append(classify_record)
    raw, apply_record = run_apply(
        raw, ica, classification, frozen, order=10, meta=meta, figures_dir=figures_dir
    )
    records.append(apply_record)
    data, epoch_record = run_epoch(
        raw, frozen, order=11, meta=meta, figures_dir=figures_dir
    )
    records.append(epoch_record)
    analysis_meta = {
        **meta,
        "baseline_context": {
            "baseline_source": epoch_record.params.get("baseline_source"),
            "baseline_applied_by_tool": bool(
                epoch_record.params.get("baseline_applied_by_tool")
            ),
            "baseline_window": epoch_record.params.get("baseline"),
        },
    }
    analysis_records, analysis = _run_analysis(
        data, frozen, analysis_meta, figures_dir, start_order=12, prior_records=records
    )
    records.extend(analysis_records)

    return PipelineResult(data, meta, summary, records, frozen, analysis, processed_raw=raw)


def _run_analysis(
    data: Any,
    config: dict[str, Any],
    meta: dict[str, Any],
    figures_dir: str | Path | None,
    start_order: int,
    prior_records: list[StepRecord],
) -> tuple[list[StepRecord], dict[str, Any]]:
    """S12 频谱 / S13 ERP / S14 指标评级。Raw 与 Epochs 均支持（OI-24）。"""
    spectrum_result, spectrum_record = run_spectrum(
        data, config, order=start_order, meta=meta, figures_dir=figures_dir
    )
    erp_result, erp_record = run_erp(
        data, config, order=start_order + 1, meta=meta, figures_dir=figures_dir
    )
    all_records = prior_records + [spectrum_record, erp_record]
    metrics_result, metrics_record = run_metrics(all_records, config, order=start_order + 2)
    return (
        [spectrum_record, erp_record, metrics_record],
        {"spectrum": spectrum_result, "erp": erp_result, "metrics": metrics_result},
    )


def _skipped_chain_for_epoched(
    epochs: mne.BaseEpochs, config: dict[str, Any]
) -> list[StepRecord]:
    """已分段输入：阶段 1 的 Raw 步骤链不适用，逐步写 skipped 记录（P3 透明可控）。

    降级说明见 specs/open-issues.md OI-24：已分段数据的预处理链尚未实现。
    """
    from core.step_record import fingerprint, software_versions

    steps = [
        ("S03_notch", "工频陷波"), ("S04_bandpass", "带通滤波"),
        ("S05_bads_detect", "坏道检测"), ("S06_bads_interpolate", "坏道插值"),
        ("S07_rereference", "重参考"), ("S08_ica_fit", "ICA 拟合"),
        ("S09_ica_classify", "ICA 成分分类"), ("S10_ica_apply", "ICA 剔除应用"),
        ("S11_epoch", "分段"),
    ]
    reason = "输入已是分段数据（SET epochs），阶段 1 的连续数据步骤链不适用，跳过。"
    digest = fingerprint(epochs)
    versions = software_versions()
    return [
        StepRecord(
            step_id=step_id, order=3 + index, name=name, requirement="FR-03",
            params={"input_is_epoched": True}, status="skipped", reason=reason,
            input_hash=digest, output_hash=digest, software=versions,
        )
        for index, (step_id, name) in enumerate(steps)
    ]


def _summarize_epoched(
    epochs: mne.BaseEpochs, meta: dict[str, Any], config: dict[str, Any]
) -> tuple[dict[str, Any], StepRecord]:
    """输入已是分段数据时的体检摘要（降级路径）。"""
    from core.step_record import Timer, fingerprint, software_versions

    with Timer() as timer:
        summary = {
            "n_channels": len(epochs.ch_names),
            "sfreq": float(epochs.info["sfreq"]),
            "duration_s": float(meta["duration_s"]),
            "n_events": int(meta["n_events"]),
            "event_types": dict(meta["event_types"]),
            "raw_screen_kind": "原始数据初筛",
            "raw_screen_flat_channels": None,
            "raw_screen_noisy_channels": None,
            "raw_screen_channels": list(epochs.info["bads"]),
            "raw_screen_ratio": len(epochs.info["bads"]) / max(1, len(epochs.ch_names)),
            "max_variance_z": None,
            "uncomputed_fields": [
                "raw_screen_flat_channels", "raw_screen_noisy_channels", "max_variance_z",
            ],
            "uncomputed_note": "已分段输入未计算",
            "effective_duration_s": float(meta["duration_s"]),
            "montage_available": bool(meta["montage_available"]),
            "is_epoched": True,
            "eog_channels": list(meta["eog_channels"]),
        }
        record = StepRecord(
            step_id="S02_healthcheck", order=2, name="数据体检", requirement="FR-02",
            params={"input_is_epoched": True}, status="degraded",
            reason="输入已是分段数据，体检按 epochs 口径输出，连续数据判据不适用。",
            metrics_after={
                "M-HC-02": None,
                "M-HC-03": None,
                "M-HC-03_unavailable_reason": "已分段输入未计算",
                "M-HC-04": summary["effective_duration_s"],
                "raw_screen_ratio": summary["raw_screen_ratio"],
            },
            duration_s=timer.elapsed, input_hash=fingerprint(epochs),
            output_hash=fingerprint(epochs), software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return summary, record

def capture_step_raws(
    path: str | Path,
    config: dict[str, Any],
    step_id: str,
) -> tuple[mne.io.BaseRaw, mne.io.BaseRaw] | None:
    """按需重建某个时域对比步骤的 before/after Raw；不进入默认流水线。

    仅供界面在用户主动启动交互绘图时调用。所有步骤使用原函数，不改变算法；
    不生成图表、不运行 S12–S14，返回值只用于临时构建压缩交互数据。
    """
    if step_id not in {
        "S03_notch", "S04_bandpass", "S06_bads_interpolate",
        "S07_rereference", "S10_ica_apply",
    }:
        return None
    frozen = snapshot(config)
    raw, meta, _ = load(path, frozen, order=1)
    if not isinstance(raw, mne.io.BaseRaw):
        return None

    before = raw
    raw, _ = run_notch(raw, frozen, order=3)
    if step_id == "S03_notch":
        return before, raw

    before = raw
    raw, _ = run_bandpass(raw, frozen, order=4, reference_raw=before)
    if step_id == "S04_bandpass":
        return before, raw

    raw, _, bads = run_detect(raw, frozen, order=5)
    before = raw
    raw, _ = run_interpolate(raw, frozen, order=6, bads=bads)
    if step_id == "S06_bads_interpolate":
        return before, raw

    before = raw
    raw, _ = run_rereference(raw, frozen, order=7)
    if step_id == "S07_rereference":
        return before, raw

    before = raw
    raw, ica, _ = run_fit(raw, frozen, order=8)
    classification, _ = run_classify(raw, ica, frozen, order=9, meta=meta)
    raw, _ = run_apply(raw, ica, classification, frozen, order=10, meta=meta)
    if step_id == "S10_ica_apply":
        return before, raw
    return None
