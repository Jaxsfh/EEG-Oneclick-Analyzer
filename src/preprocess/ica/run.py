"""S08 ICA 拟合 / S09 成分分类 / S10 应用剔除（FR-03）。

规范来源：specs/02-pipeline.md 3.5。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mne

from core.config import get
from core.figures import save_comparison
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from metrics.values import (
    eog_projected_variance,
    frontal_variance,
    variance_reduction_ratio,
    variance_retention,
)
from preprocess.ica.classify import choose_method, classify_iclabel, classify_rule
from reading.loader import eeg_names


def run_fit(
    raw: mne.io.BaseRaw, config: dict[str, Any], order: int
) -> tuple[mne.io.BaseRaw, mne.preprocessing.ICA | None, StepRecord]:
    with Timer() as timer:
        n_eeg = len(eeg_names(raw))
        min_channels = int(get(config, "preprocess.ica.min_channels"))
        enabled = bool(get(config, "preprocess.ica.enabled"))
        working = raw.copy()
        if not enabled:
            record = StepRecord(
                step_id="S08_ica_fit", order=order, name="ICA 拟合", requirement="FR-03",
                params={"enabled": False}, status="disabled",
                reason="配置 preprocess.ica.enabled=false，未执行 ICA。",
                duration_s=timer.elapsed, input_hash=fingerprint(raw),
                output_hash=fingerprint(working), software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return working, None, record
        if n_eeg < min_channels:
            record = StepRecord(
                step_id="S08_ica_fit", order=order, name="ICA 拟合", requirement="FR-03",
                params={"n_eeg_channels": n_eeg, "min_channels": min_channels},
                status="skipped",
                reason=f"EEG 通道数 {n_eeg} 少于 ICA 最低要求 {min_channels}，跳过 ICA。",
                duration_s=timer.elapsed, input_hash=fingerprint(raw),
                output_hash=fingerprint(working), software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return working, None, record

        n_components = int(get(config, "preprocess.ica.n_components"))
        method = str(get(config, "preprocess.ica.method"))
        seed = int(get(config, "meta.seed"))
        max_iter = int(get(config, "preprocess.ica.max_iter"))
        fit_highpass = float(get(config, "preprocess.ica.fit_highpass_hz"))
        usable = len(mne.pick_types(working.info, eeg=True, exclude="bads"))
        if usable < 1:
            record = StepRecord(
                step_id="S08_ica_fit", order=order, name="ICA 拟合", requirement="FR-03",
                params={"n_eeg_channels": n_eeg, "n_usable_channels": usable},
                status="skipped",
                reason="全部 EEG 通道为坏道，无可用通道，跳过 ICA。",
                duration_s=timer.elapsed, input_hash=fingerprint(raw),
                output_hash=fingerprint(working), software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return working, None, record
        n_components = min(n_components, usable)
        fit_params = {"extended": True} if method == "infomax" else {}
        ica = mne.preprocessing.ICA(
            n_components=n_components, method=method, random_state=seed,
            max_iter=max_iter, fit_params=fit_params,
        )
        fit_copy = working.copy().filter(fit_highpass, None, verbose="ERROR")
        ica.fit(fit_copy, verbose="ERROR")
        record = StepRecord(
            step_id="S08_ica_fit", order=order, name="ICA 拟合", requirement="FR-03",
            params={
                "n_components": n_components, "method": method, "random_state": seed,
                "max_iter": max_iter, "fit_highpass_hz": fit_highpass,
            },
            status="ok",
            reason=(
                f"以 {fit_highpass} Hz 高通副本拟合 ICA（{method}, {n_components} 成分, "
                f"种子 {seed}），应用回原带通数据。"
            ),
            metrics_after={"n_components": int(ica.n_components_), "n_eeg_channels": n_eeg},
            duration_s=timer.elapsed, input_hash=fingerprint(raw),
            output_hash=fingerprint(working), software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return working, ica, record


def run_classify(
    raw: mne.io.BaseRaw,
    ica: mne.preprocessing.ICA | None,
    config: dict[str, Any],
    order: int,
    meta: dict[str, Any],
) -> tuple[dict[str, Any] | None, StepRecord]:
    with Timer() as timer:
        if ica is None:
            record = StepRecord(
                step_id="S09_ica_classify", order=order, name="ICA 成分分类",
                requirement="FR-03", params={}, status="skipped",
                reason="ICA 未拟合（上一步跳过或禁用），无成分可分类。",
                duration_s=timer.elapsed, input_hash=fingerprint(raw),
                output_hash=fingerprint(raw), software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return None, record
        method, reason = choose_method(raw, bool(meta["montage_available"]), config)
        if method == "iclabel":
            classification = classify_iclabel(raw, ica, config)
        else:
            classification = classify_rule(raw, ica, config, list(meta["eog_channels"]))
        status = "degraded" if method == "rule" and str(get(config, "dl.ic_method")) == "iclabel" else "ok"
        record = StepRecord(
            step_id="S09_ica_classify", order=order, name="ICA 成分分类",
            requirement="FR-03",
            params={
                "requested_method": get(config, "dl.ic_method"),
                "used_method": method,
                "ic_threshold": get(config, "dl.ic_threshold"),
                "reject_classes": classification["reject_classes"] if method == "iclabel" else None,
            },
            status=status, reason=reason,
            metrics_after={
                "M-ICA-01": len(classification["rejected"]),
                "M-ICA-02": classification["rejected_detail"],
                "method": method,
                "model_name": classification["model_name"],
                "model_version": classification["model_version"],
            },
            duration_s=timer.elapsed, input_hash=fingerprint(raw),
            output_hash=fingerprint(raw), software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return classification, record


def run_apply(
    raw: mne.io.BaseRaw,
    ica: mne.preprocessing.ICA | None,
    classification: dict[str, Any] | None,
    config: dict[str, Any],
    order: int,
    meta: dict[str, Any],
    figures_dir: str | Path | None = None,
) -> tuple[mne.io.BaseRaw, StepRecord]:
    with Timer() as timer:
        working = raw.copy()
        if ica is None or classification is None:
            record = StepRecord(
                step_id="S10_ica_apply", order=order, name="ICA 剔除应用",
                requirement="FR-03", params={}, status="skipped",
                reason="ICA 未拟合或无分类结果，未执行剔除。",
                duration_s=timer.elapsed, input_hash=fingerprint(raw),
                output_hash=fingerprint(working), software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return working, record
        rejected = list(classification["rejected"])
        if rejected:
            ica.apply(working, exclude=rejected, verbose="ERROR")
        eog_channels = list(meta["eog_channels"])
        has_real_eog = bool(eog_channels)
        frontal_var_before = frontal_variance(raw)
        frontal_var_after = frontal_variance(working)
        projected_before = eog_projected_variance(raw, eog_channels)
        projected_after = eog_projected_variance(working, eog_channels)
        reduction_ratio = variance_reduction_ratio(frontal_var_before, frontal_var_after)
        eog_variance_removed = (
            projected_before - projected_after
            if projected_before is not None and projected_after is not None
            else None
        )
        retention = variance_retention(raw, working)
        figures = save_comparison(raw, working, "S10_ica_apply", figures_dir, "ICA 剔除前后")
        record = StepRecord(
            step_id="S10_ica_apply", order=order, name="ICA 剔除应用",
            requirement="FR-03",
            params={"excluded_components": rejected, "method": classification["method"]},
            status="ok",
            reason=(
                f"已剔除 {len(rejected)} 个成分（{classification['method']}）；"
                "伪迹去除量用方差/功率口径（M-ICA-03/04），不用相关系数。"
            ),
            metrics_before={
                "frontal_variance": frontal_var_before,
                "eog_projected_variance": projected_before,
                "has_real_eog": has_real_eog,
            },
            metrics_after={
                "M-ICA-01": len(rejected),
                "M-ICA-02": classification["rejected_detail"],
                "M-ICA-03": reduction_ratio,
                "M-ICA-04": eog_variance_removed,
                "M-ICA-05": retention,
                "frontal_variance_before": frontal_var_before,
                "frontal_variance_after": frontal_var_after,
                "eog_projected_variance_before": projected_before,
                "eog_projected_variance_after": projected_after,
                "no_eog_limitation_note": (
                    None if has_real_eog else "前额方差下降不能区分眼电与脑活动"
                ),
                "M-ICA-04_unavailable_reason": (
                    None if has_real_eog else "无独立 EOG 通道，被剔除的 EOG 相关方差不可算。"
                ),
            },
            figures=figures,
            duration_s=timer.elapsed, input_hash=fingerprint(raw),
            output_hash=fingerprint(working), software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return working, record