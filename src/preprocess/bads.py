"""S05 坏道检测 / S06 坏道插值（FR-03）。

规范来源：specs/02-pipeline.md 3.3。检测判据与体检共用（OI-05）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mne
import numpy as np

from core.config import get
from core.figures import save_comparison, save_figure
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from healthcheck.checks import detect_bad_channels
from metrics.values import neighbor_correlation
from preprocess.filters import ParamError
from reading.loader import eeg_names


def _neighbor_counts(raw: mne.io.BaseRaw, bads: list[str], n_neighbors: int) -> dict[str, int]:
    montage = raw.get_montage()
    if montage is None:
        return {ch: 0 for ch in bads}
    positions = montage.get_positions()["ch_pos"]
    good = [ch for ch in eeg_names(raw) if ch not in bads and ch in positions]
    counts: dict[str, int] = {}
    for ch in bads:
        if ch not in positions:
            counts[ch] = 0
            continue
        distances = sorted(
            good, key=lambda other: float(np.linalg.norm(positions[other] - positions[ch]))
        )
        counts[ch] = len(distances[:n_neighbors])
    return counts


def _save_bads_figure(
    raw: mne.io.BaseRaw,
    detection: dict[str, Any],
    bads: list[str],
    corr_values: dict[str, float | None],
    z_threshold: float,
    corr_threshold: float,
    out_dir: str | Path | None,
) -> list[dict[str, str]]:
    if out_dir is None:
        return []
    import matplotlib.pyplot as plt

    names = eeg_names(raw)
    figure, axes = plt.subplots(2, 1, figsize=(12, 7), constrained_layout=True)
    z_scores = detection.get("variance_z") or {}
    if z_scores:
        values = [float(z_scores.get(ch, 0.0)) for ch in names]
        colors = ["#c0392b" if ch in bads else "#7f8c8d" for ch in names]
        axes[0].bar(range(len(names)), values, color=colors)
        axes[0].axhline(z_threshold, color="#e67e22", linestyle="--", linewidth=1,
                        label=f"z 阈值 {z_threshold}")
        axes[0].set_ylabel("variance z-score")
        axes[0].legend(loc="upper right", fontsize=8)
    else:
        axes[0].text(
            0.5, 0.5, "方差 z 分数不可用（通道数 < 3 或方差相等）",
            ha="center", va="center", transform=axes[0].transAxes,
        )
    axes[0].set_title("通道方差 z 分数（红色=检出坏道）")
    axes[0].set_xticks(range(len(names)))
    axes[0].set_xticklabels(names, rotation=90, fontsize=6)

    available = [(ch, corr_values.get(ch)) for ch in names if corr_values.get(ch) is not None]
    if available:
        positions = [names.index(ch) for ch, _ in available]
        values = [float(value) for _, value in available]
        colors = [
            "#c0392b" if value < corr_threshold else "#7f8c8d"
            for _, value in available
        ]
        axes[1].bar(positions, values, color=colors)
        axes[1].axhline(corr_threshold, color="#e67e22", linestyle="--", linewidth=1,
                        label=f"相关阈值 {corr_threshold}")
        axes[1].set_ylabel("neighbor correlation (r)")
        axes[1].legend(loc="upper right", fontsize=8)
    else:
        axes[1].text(
            0.5, 0.5, "无电极位置或邻域相关不可用",
            ha="center", va="center", transform=axes[1].transAxes,
        )
    axes[1].set_title("通道与空间邻域的平均相关（红色=低于阈值）")
    axes[1].set_xlabel("channel")
    axes[1].set_xticks(range(len(names)))
    axes[1].set_xticklabels(names, rotation=90, fontsize=6)
    return save_figure(
        figure, out_dir, "S05_bads_detect.png",
        "坏道检测：方差 z 分数与邻域相关（阈值线、坏道高亮）",
    )


def run_detect(
    raw: mne.io.BaseRaw,
    config: dict[str, Any],
    order: int,
    figures_dir: str | Path | None = None,
) -> tuple[mne.io.BaseRaw, StepRecord, list[str]]:
    with Timer() as timer:
        corr_threshold = float(get(config, "preprocess.bads.corr_threshold"))
        z_threshold = float(get(config, "healthcheck.noisy_z_threshold"))
        if not 0.0 <= corr_threshold <= 1.0:
            raise ParamError(
                f"坏道检测邻域相关阈值必须在 [0, 1] 内，当前为 {corr_threshold}。请修改后重试。"
            )
        if z_threshold <= 0:
            raise ParamError(
                f"高噪声通道 z 阈值必须大于 0，当前为 {z_threshold}。请修改后重试。"
            )
        detection = detect_bad_channels(raw, config)
        bads = list(detection["bad_channels"])
        n_neighbors = int(get(config, "preprocess.bads.n_neighbors_for_metric"))
        low_corr: list[str] = []
        corr_values: dict[str, float | None] = {}
        if raw.get_montage() is not None:
            for ch in eeg_names(raw):
                value = neighbor_correlation(raw, ch, n_neighbors)
                corr_values[ch] = value
                if ch not in bads and value is not None and value < corr_threshold:
                    low_corr.append(ch)
        bads = sorted(set(bads) | set(low_corr))
        figures = _save_bads_figure(
            raw, detection, bads, corr_values, z_threshold, corr_threshold, figures_dir
        )
        n_eeg = len(eeg_names(raw))
        all_bad = n_eeg > 0 and len(bads) >= n_eeg
        working = raw.copy()
        working.info["bads"] = [ch for ch in bads if ch in working.ch_names]
        record = StepRecord(
            step_id="S05_bads_detect",
            order=order,
            name="坏道检测",
            requirement="FR-03",
            params={
                "z_threshold": z_threshold,
                "z_threshold_source": "healthcheck.noisy_z_threshold",
                "corr_threshold": corr_threshold,
                "flat_std_uv": get(config, "healthcheck.flat_std_uv"),
            },
            status="degraded" if all_bad else "ok",
            reason=(
                f"判定坏道 {len(bads)} 个：平坦 {len(detection['flat_channels'])}、"
                f"高噪声 {len(detection['noisy_channels'])}、低邻域相关 {len(low_corr)}。"
                + ("全部 EEG 通道被判为坏道，无可用 EEG 通道；后续依赖通道的步骤降级或跳过。"
                   if all_bad else "")
            ),
            metrics_before={"M-HC-01": detection["bad_ratio"]},
            metrics_after={
                "bads_kind": "用于插值的坏道",
                "bads_for_interpolation": bads,
                "M-HC-01": len(bads) / max(1, n_eeg),
                "n_bad": len(bads),
                "n_total": n_eeg,
                "low_correlation_channels": low_corr,
                "all_channels_bad": all_bad,
            },
            figures=figures,
            duration_s=timer.elapsed,
            input_hash=fingerprint(raw),
            output_hash=fingerprint(working),
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return working, record, bads


def run_interpolate(
    raw: mne.io.BaseRaw,
    config: dict[str, Any],
    order: int,
    bads: list[str],
    figures_dir: str | Path | None = None,
) -> tuple[mne.io.BaseRaw, StepRecord]:
    with Timer() as timer:
        working = raw.copy()
        n_neighbors = int(get(config, "preprocess.bads.n_neighbors_for_metric"))
        min_neighbors = int(get(config, "preprocess.bads.min_neighbors"))
        interpolate_enabled = bool(get(config, "preprocess.bads.interpolate"))
        interpolate_method = str(get(config, "preprocess.bads.interpolate_method"))
        if interpolate_method not in ("spline", "MNE"):
            raise ParamError(
                f"插值方法「{interpolate_method}」不支持；可选 spline / MNE。请修改后重试。"
            )
        if n_neighbors < 1:
            raise ParamError(
                f"插值邻域通道数必须 ≥ 1，当前为 {n_neighbors}。请修改后重试。"
            )
        if min_neighbors < 0 or min_neighbors > n_neighbors:
            raise ParamError(
                f"插值最少邻域数必须满足 0 ≤ min_neighbors ≤ n_neighbors，"
                f"当前 min_neighbors={min_neighbors}, n_neighbors={n_neighbors}。"
            )
        montage_available = working.get_montage() is not None
        usable = [ch for ch in eeg_names(raw) if ch not in bads]
        did_interpolate = False

        if not bads:
            status, reason = "skipped", "未检出坏道，无需插值。"
            skipped: list[str] = []
        elif not usable:
            status, reason = "degraded", (
                f"全部 {len(eeg_names(raw))} 个 EEG 通道均为坏道，无可用邻近通道，未执行插值。"
            )
            skipped = list(bads)
        elif not interpolate_enabled:
            status, reason = "disabled", "配置 preprocess.bads.interpolate=false，仅标记坏道不插值。"
            skipped = list(bads)
        elif not montage_available:
            status, reason = "degraded", (
                "电极位置缺失（规范化后仍无 montage），无法进行空间插值；"
                "仅标记坏道并在后续步骤排除。"
            )
            skipped = list(bads)
        else:
            counts = _neighbor_counts(working, bads, n_neighbors)
            eligible = [ch for ch in bads if counts.get(ch, 0) >= min_neighbors]
            skipped = [ch for ch in bads if ch not in eligible]
            if eligible:
                working.info["bads"] = eligible
                working.interpolate_bads(
                    reset_bads=True, method=interpolate_method, verbose="ERROR"
                )
                did_interpolate = True
            working.info["bads"] = skipped
            if skipped and eligible:
                status, reason = "degraded", (
                    f"已插值 {len(eligible)} 个坏道；{skipped} 邻近可用通道不足 "
                    f"{min_neighbors} 个，未插值仅标记。"
                )
            elif skipped:
                status, reason = "degraded", (
                    f"坏道 {skipped} 邻近可用通道不足 {min_neighbors} 个，未插值仅标记。"
                )
            else:
                status, reason = "ok", (
                    f"已对 {len(eligible)} 个坏道执行 {interpolate_method} 插值。"
                )

        correlations = {
            ch: neighbor_correlation(working, ch, n_neighbors)
            for ch in bads
            if ch not in skipped
        }
        valid = [v for v in correlations.values() if v is not None]
        figures = (
            save_comparison(raw, working, "S06_bads_interpolate", figures_dir, "坏道插值前后")
            if did_interpolate else []
        )
        record = StepRecord(
            step_id="S06_bads_interpolate",
            order=order,
            name="坏道插值",
            requirement="FR-03",
            params={
                "interpolate": interpolate_enabled,
                "interpolate_method": interpolate_method,
                "min_neighbors": min_neighbors,
                "n_neighbors_for_metric": n_neighbors,
            },
            status=status,
            reason=reason,
            metrics_before={"bad_channels": list(bads)},
            metrics_after={
                "M-BAD-01": min(valid) if valid else None,
                "interpolated_channels": [ch for ch in bads if ch not in skipped],
                "not_interpolated": skipped,
                "neighbor_correlations": correlations,
            },
            figures=figures,
            duration_s=timer.elapsed,
            input_hash=fingerprint(raw),
            output_hash=fingerprint(working),
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return working, record