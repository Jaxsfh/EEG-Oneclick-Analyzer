"""S08 ICA 拟合 / S09 成分分类 / S10 应用剔除（FR-03）。

规范来源：specs/02-pipeline.md 3.5。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mne
import numpy as np

from core.config import get
from core.figures import save_comparison, save_figure
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from metrics.values import (
    eog_projected_variance,
    frontal_variance,
    variance_reduction_ratio,
    variance_retention,
)
from preprocess.filters import ParamError
from preprocess.ica.classify import choose_method, classify_iclabel, classify_rule
from reading.loader import eeg_names


def _save_ica_figures(
    raw: mne.io.BaseRaw,
    ica: mne.preprocessing.ICA,
    out_dir: str | Path | None,
) -> list[dict[str, str]]:
    if out_dir is None:
        return []
    import matplotlib.pyplot as plt

    figures: list[dict[str, str]] = []
    sources = ica.get_sources(raw).get_data()
    variances = np.var(sources, axis=1)
    total = float(variances.sum())
    ratios = variances / total if total > 0 else np.zeros_like(variances)
    figure, axis = plt.subplots(figsize=(8, 3))
    axis.bar(range(len(ratios)), ratios, color="#4a7ebb")
    axis.set_xlabel("component index")
    axis.set_ylabel("variance contribution")
    axis.set_title("ICA 成分方差贡献")
    figures.extend(save_figure(
        figure, out_dir, "S08_ica_variance.png",
        "ICA 成分方差贡献柱状图",
    ))
    if raw.get_montage() is not None:
        try:
            plots = ica.plot_components(
                picks=list(range(min(5, int(ica.n_components_)))), show=False
            )
            if not isinstance(plots, list):
                plots = [plots]
            for index, plot in enumerate(plots):
                figures.extend(save_figure(
                    plot, out_dir, f"S08_ica_components_{index}.png",
                    "ICA 主要成分头皮地形图",
                    "topomap",
                ))
        except Exception:
            # 地形图失败时保留方差贡献图，不伪造
            pass
    return figures


def run_fit(
    raw: mne.io.BaseRaw,
    config: dict[str, Any],
    order: int,
    figures_dir: str | Path | None = None,
) -> tuple[mne.io.BaseRaw, mne.preprocessing.ICA | None, StepRecord]:
    with Timer() as timer:
        n_eeg = len(eeg_names(raw))
        min_channels = int(get(config, "preprocess.ica.min_channels"))
        enabled = bool(get(config, "preprocess.ica.enabled"))
        if min_channels < 1:
            raise ParamError(
                f"ICA 最低通道数必须 ≥ 1，当前为 {min_channels}。请修改后重试。"
            )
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
        nyquist = float(working.info["sfreq"]) / 2
        if n_components < 1:
            raise ParamError(
                f"ICA 成分数必须 ≥ 1，当前为 {n_components}。请修改后重试。"
            )
        if max_iter < 1:
            raise ParamError(
                f"ICA 最大迭代次数必须 ≥ 1，当前为 {max_iter}。请修改后重试。"
            )
        if not 0 <= fit_highpass < nyquist:
            raise ParamError(
                f"ICA 拟合高通必须满足 0 ≤ 值 < Nyquist({nyquist:.1f} Hz)，"
                f"当前为 {fit_highpass}。请修改后重试。"
            )
        if method not in {"infomax", "fastica", "picard"}:
            raise ParamError(
                f"不支持的 ICA 方法「{method}」；可选 infomax / fastica / picard。"
            )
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
        requested_components = n_components
        clamped = n_components > usable
        if clamped:
            n_components = usable
        fit_params = {"extended": True} if method == "infomax" else {}
        ica = mne.preprocessing.ICA(
            n_components=n_components, method=method, random_state=seed,
            max_iter=max_iter, fit_params=fit_params,
        )
        fit_copy = working.copy().filter(fit_highpass, None, verbose="ERROR")
        ica.fit(fit_copy, verbose="ERROR")
        figures = _save_ica_figures(working, ica, figures_dir)
        record = StepRecord(
            step_id="S08_ica_fit", order=order, name="ICA 拟合", requirement="FR-03",
            params={
                "n_components": n_components, "requested_n_components": requested_components,
                "method": method, "random_state": seed,
                "max_iter": max_iter, "fit_highpass_hz": fit_highpass,
                "min_channels": min_channels,
            },
            status="degraded" if clamped else "ok",
            reason=(
                f"以 {fit_highpass} Hz 高通副本拟合 ICA（{method}, {requested_components} 成分, "
                f"种子 {seed}），应用回原带通数据。"
                + (
                    f" 请求成分数 {requested_components} 超过可用通道/秩 {usable}，"
                    f"按 {n_components} 拟合（已显式记录，不静默）。"
                    if clamped else ""
                )
            ),
            metrics_after={
                "n_components": int(ica.n_components_),
                "requested_n_components": requested_components,
                "n_eeg_channels": n_eeg,
            },
            figures=figures,
            duration_s=timer.elapsed, input_hash=fingerprint(raw),
            output_hash=fingerprint(working), software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return working, ica, record


def _save_classification_figures(
    classification: dict[str, Any],
    out_dir: str | Path | None,
) -> list[dict[str, str]]:
    if out_dir is None:
        return []
    import matplotlib.pyplot as plt

    method = classification.get("method")
    rejected = set(classification.get("rejected") or [])
    if method == "iclabel":
        # scores = 每成分 × 7 类的完整概率矩阵；proba 只是预测类概率
        proba = np.asarray(classification.get("scores") or [], dtype=float)
        if proba.ndim != 2 or proba.shape[0] == 0:
            return []
        n_components = min(proba.shape[0], 20)
        classes = [
            "brain", "muscle artifact", "eye blink", "heart beat",
            "line noise", "channel noise", "other",
        ]
        classes = classes[: proba.shape[1]]
        figure, axes = plt.subplots(2, 1, figsize=(10, 7), constrained_layout=True)
        bottom = np.zeros(n_components)
        colors = plt.cm.tab10(np.linspace(0, 1, len(classes)))
        for index, label in enumerate(classes):
            axes[0].bar(
                range(n_components), proba[:n_components, index],
                bottom=bottom, label=label, color=colors[index],
            )
            bottom += proba[:n_components, index]
        axes[0].set_xticks(range(n_components))
        axes[0].set_xticklabels(
            [f"{i}*" if i in rejected else str(i) for i in range(n_components)],
            fontsize=7,
        )
        axes[0].set_xlabel("component index")
        axes[0].set_ylabel("class probability")
        axes[0].set_title("ICLabel 类别概率（* = 被判为伪迹）")
        axes[0].legend(fontsize=6, ncol=2)
        reject_classes = set(classification.get("reject_classes") or [])
        artifact_indices = [
            index for index, label in enumerate(classes) if label in reject_classes
        ]
        if artifact_indices:
            max_artifact = proba[:n_components][:, artifact_indices].max(axis=1)
        else:
            max_artifact = np.zeros(n_components)
        axes[1].bar(
            range(n_components), max_artifact,
            color=["#c0392b" if i in rejected else "#7f8c8d" for i in range(n_components)],
        )
        threshold = float(classification.get("threshold") or 0.0)
        axes[1].axhline(
            threshold, color="#e67e22", linestyle="--", linewidth=1,
            label=f"剔除阈值 {threshold}",
        )
        axes[1].set_xlabel("component index")
        axes[1].set_ylabel("max artifact probability")
        axes[1].set_title("伪迹类最大概率与阈值")
        axes[1].legend(fontsize=8)
        return save_figure(
            figure, out_dir, "S09_ica_classification.png",
            "ICA 成分分类概率、剔除阈值与伪迹标记",
        )

    correlations = classification.get("correlations") or []
    kurtoses = classification.get("kurtoses") or []
    if not correlations and not kurtoses:
        return []
    n_components = min(max(len(correlations), len(kurtoses)), 20)
    figure, axes = plt.subplots(2, 1, figsize=(9, 6), constrained_layout=True)
    corr_values = [0.0 if value is None else float(value) for value in correlations[:n_components]]
    axes[0].bar(
        range(len(corr_values)), corr_values,
        color=["#c0392b" if i in rejected else "#7f8c8d" for i in range(len(corr_values))],
    )
    axes[0].axhline(
        float(classification.get("threshold") or 0.0),
        color="#e67e22", linestyle="--", linewidth=1, label="相关阈值",
    )
    axes[0].set_ylabel("correlation (r)")
    axes[0].set_title("规则法：成分与眼电参考相关")
    axes[0].legend(fontsize=8)
    kurt_values = [float(value) for value in kurtoses[:n_components]]
    axes[1].bar(
        range(len(kurt_values)), kurt_values,
        color=["#c0392b" if i in rejected else "#7f8c8d" for i in range(len(kurt_values))],
    )
    axes[1].axhline(
        float(classification.get("kurtosis_threshold") or 0.0),
        color="#e67e22", linestyle="--", linewidth=1, label="峰度阈值",
    )
    axes[1].set_xlabel("component index")
    axes[1].set_ylabel("kurtosis")
    axes[1].set_title("规则法：成分峰度")
    axes[1].legend(fontsize=8)
    return save_figure(
        figure, out_dir, "S09_ica_rule_classification.png",
        "规则法成分判据（相关/峰度）与剔除标记",
    )


def run_classify(
    raw: mne.io.BaseRaw,
    ica: mne.preprocessing.ICA | None,
    config: dict[str, Any],
    order: int,
    meta: dict[str, Any],
    figures_dir: str | Path | None = None,
) -> tuple[dict[str, Any] | None, StepRecord]:
    with Timer() as timer:
        threshold = float(get(config, "dl.ic_threshold"))
        rule_corr = float(get(config, "dl.rule_corr_threshold"))
        rule_kurtosis = float(get(config, "dl.rule_kurtosis_threshold"))
        iclabel_min_channels = int(get(config, "dl.iclabel_min_channels"))
        if not 0.0 <= threshold <= 1.0:
            raise ParamError(
                f"ICLabel 剔除阈值必须在 [0, 1] 内，当前为 {threshold}。请修改后重试。"
            )
        if not 0.0 <= rule_corr <= 1.0:
            raise ParamError(
                f"规则法相关阈值必须在 [0, 1] 内，当前为 {rule_corr}。请修改后重试。"
            )
        if rule_kurtosis < 0:
            raise ParamError(
                f"规则法峰度阈值必须 ≥ 0，当前为 {rule_kurtosis}。请修改后重试。"
            )
        if iclabel_min_channels < 1:
            raise ParamError(
                f"ICLabel 最低通道数必须 ≥ 1，当前为 {iclabel_min_channels}。"
            )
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
        figures = _save_classification_figures(classification, figures_dir)
        record = StepRecord(
            step_id="S09_ica_classify", order=order, name="ICA 成分分类",
            requirement="FR-03",
            params={
                "requested_method": get(config, "dl.ic_method"),
                "used_method": method,
                "ic_threshold": threshold,
                "iclabel_min_channels": iclabel_min_channels,
                "rule_corr_threshold": rule_corr,
                "rule_kurtosis_threshold": rule_kurtosis,
                "reject_classes": classification["reject_classes"] if method == "iclabel" else None,
            },
            status=status, reason=reason,
            metrics_after={
                "M-ICA-01": len(classification["rejected"]),
                "M-ICA-02": classification["rejected_detail"],
                "method": method,
                "model_name": classification["model_name"],
                "model_version": classification["model_version"],
                "iclabel_weight": classification.get("weight_info"),
            },
            figures=figures,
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