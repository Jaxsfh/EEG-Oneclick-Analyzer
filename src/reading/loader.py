"""EDF / SET 读取、通道名规范化、EOG 识别、输入校验。

规范来源：specs/02-pipeline.md 第 1 节（FR-01），1.5 节（FR-11 读取失败提示）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mne
import numpy as np

from core.config import get
from core.step_record import StepRecord, Timer, fingerprint, software_versions


class InputError(ValueError):
    """用户可读的输入错误。界面不得显示 traceback（FR-11）。"""


def _normalization_map(ch_names: list[str]) -> tuple[dict[str, str], list[str]]:
    """去尾点 + 大小写不敏感匹配 standard_1020（实测方案，OI-20）。"""
    standard = mne.channels.make_standard_montage("standard_1020")
    lookup = {name.upper(): name for name in standard.ch_names}
    mapping: dict[str, str] = {}
    unmatched: list[str] = []
    for name in ch_names:
        key = name.rstrip(".").upper()
        if key in lookup:
            mapping[name] = lookup[key]
        else:
            unmatched.append(name)
    return mapping, unmatched


def validate_input(path: str | Path, config: dict[str, Any]) -> Path:
    """FR-11：大小上限、扩展名白名单、存在性。全部转为可读消息。"""
    file_path = Path(path)
    allowed = [str(ext).lower() for ext in get(config, "io.allowed_extensions")]
    if not file_path.exists():
        raise InputError(f"文件不存在：{file_path}。请确认路径后重试。")
    if not file_path.is_file():
        raise InputError(f"路径不是文件：{file_path}。请上传单个 EDF 或 SET 文件。")
    suffix = file_path.suffix.lower()
    if suffix not in allowed:
        raise InputError(
            f"不支持的格式「{suffix or '无扩展名'}」。当前支持：{', '.join(allowed)}。"
            "其他格式（BDF、BrainVision 等）尚未纳入范围。"
        )
    limit_mb = float(get(config, "io.max_file_size_mb"))
    size_mb = file_path.stat().st_size / (1024 * 1024)
    if size_mb > limit_mb:
        raise InputError(
            f"文件大小 {size_mb:.1f} MB 超过上限 {limit_mb:.0f} MB。"
            "请截取较短片段后重试。"
        )
    if file_path.stat().st_size == 0:
        raise InputError(f"文件为空（0 字节）：{file_path}。请重新导出或更换文件。")
    return file_path


def _read_raw(file_path: Path, suffix: str) -> tuple[mne.io.BaseRaw | mne.BaseEpochs, str, bool]:
    """返回 (数据对象, 实际使用的读取入口, 是否已分段)。"""
    if suffix == ".edf":
        try:
            return mne.io.read_raw_edf(file_path, preload=True, verbose="ERROR"), "read_raw_edf", False
        except Exception as exc:
            raise InputError(
                f"EDF 读取失败：{file_path.name}。文件可能损坏或不完整（{exc}）。"
                "请重新导出后重试。"
            ) from exc
    try:
        raw = mne.io.read_raw_eeglab(file_path, preload=True, eog="auto", verbose="ERROR")
        return raw, "read_raw_eeglab", False
    except Exception as raw_exc:
        if ".fdt" in str(raw_exc):
            raise InputError(
                f"SET 文件缺少伴随数据文件 {file_path.with_suffix('.fdt').name}。"
                "请把同名 .fdt 与 .set 放在同一目录后重试。"
            ) from raw_exc
        try:
            epochs = mne.read_epochs_eeglab(file_path, verbose="ERROR")
            return epochs, "read_epochs_eeglab", True
        except Exception:
            raise InputError(
                f"SET 读取失败：{file_path.name}。文件可能损坏、版本不兼容或缺少数据（{raw_exc}）。"
                "请确认 .set 与 .fdt 完整后重试。"
            ) from raw_exc


def _identify_eog(raw: mne.io.BaseRaw, config: dict[str, Any]) -> list[str]:
    """EEGLAB 默认把 EOG1/EOG2 读为 eeg，需显式识别（OI-21）。"""
    names = [ch for ch in raw.ch_names if ch.upper().startswith("EOG")]
    if names:
        raw.set_channel_types({ch: "eog" for ch in names})
    return names


def load(path: str | Path, config: dict[str, Any], order: int = 1) -> tuple[Any, dict[str, Any], StepRecord]:
    """S01_read：读取 + 规范化 + 元信息。失败抛 InputError（可读消息）。"""
    with Timer() as timer:
        file_path = validate_input(path, config)
        suffix = file_path.suffix.lower()
        data, reader, is_epoched = _read_raw(file_path, suffix)

        mapping: dict[str, str] = {}
        unmatched: list[str] = []
        montage_available = False
        eog_channels: list[str] = []

        if isinstance(data, mne.io.BaseRaw):
            eog_channels = _identify_eog(data, config)
            eeg_names = [ch for ch in data.ch_names if ch not in eog_channels]
            mapping, unmatched = _normalization_map(eeg_names)
            if mapping:
                data.rename_channels(mapping)
            try:
                standard = mne.channels.make_standard_montage("standard_1020")
                data.set_montage(standard, on_missing="raise", verbose="ERROR")
                montage_available = True
            except Exception:
                montage_available = data.get_montage() is not None
            if len(data.annotations) == 0:
                events = np.empty((0, 3), dtype=int)
            else:
                try:
                    events = mne.events_from_annotations(data, verbose="ERROR")[0]
                except ValueError as exc:
                    descriptions = [str(desc) for desc in data.annotations.description]
                    if any(not desc.startswith("BAD") for desc in descriptions):
                        raise InputError(
                            f"事件标注解析失败：{file_path.name}（{exc}）。"
                            "请检查事件标注后重试。"
                        ) from exc
                    events = np.empty((0, 3), dtype=int)
            event_types = _event_type_counts(data)
            n_events = len(events)
            duration_s = float(data.times[-1])
            sfreq = float(data.info["sfreq"])
            n_channels = len(data.ch_names)
        else:
            eog_channels = [
                ch for ch, kind in zip(data.ch_names, data.get_channel_types()) if kind == "eog"
            ]
            if not eog_channels:
                eog_channels = [ch for ch in data.ch_names if ch.upper().startswith("EOG")]
                if eog_channels:
                    data.set_channel_types({ch: "eog" for ch in eog_channels})
            mapping, unmatched = _normalization_map(
                [ch for ch in data.ch_names if ch not in eog_channels]
            )
            if mapping:
                data.rename_channels(mapping)
            try:
                standard = mne.channels.make_standard_montage("standard_1020")
                data.set_montage(standard, on_missing="raise", verbose="ERROR")
                montage_available = True
            except Exception:
                montage_available = data.get_montage() is not None
            event_types = {str(k): int(v) for k, v in data.event_id.items()}
            n_events = len(data)
            duration_s = float(len(data) * (data.times[-1] - data.times[0]))
            sfreq = float(data.info["sfreq"])
            n_channels = len(data.ch_names)

        meta = {
            "format": suffix.lstrip("."),
            "reader_used": reader,
            "path": str(file_path),
            "n_channels": n_channels,
            "sfreq": sfreq,
            "duration_s": duration_s,
            "n_events": n_events,
            "event_types": event_types,
            "is_epoched": is_epoched,
            "montage_available": montage_available,
            "ch_names": list(data.ch_names),
            "ch_name_mapping": mapping,
            "ch_names_unmatched": unmatched,
            "eog_channels": eog_channels,
            "input_hash": fingerprint(data),
        }
        status = "degraded" if (unmatched or not montage_available) else "ok"
        reason = f"读取成功（{reader}）：{n_channels} 个通道，{n_events} 个事件。"
        if status == "degraded":
            reason = (
                f"通道名规范化后仍有 {len(unmatched)} 个通道未匹配标准电极位置；"
                f"montage_available={montage_available}。拓扑图与空间插值将按降级策略处理。"
            )
        record = StepRecord(
            step_id="S01_read",
            order=order,
            name="读取与通道名规范化",
            requirement="FR-01",
            params={
                "reader": reader,
                "allowed_extensions": get(config, "io.allowed_extensions"),
                "max_file_size_mb": get(config, "io.max_file_size_mb"),
                "eog_detection": "auto",
            },
            status=status,
            reason=reason,
            metrics_after={
                "n_channels": n_channels,
                "sfreq": sfreq,
                "duration_s": duration_s,
                "n_events": n_events,
                "montage_available": montage_available,
                "is_epoched": is_epoched,
            },
            duration_s=timer.elapsed,
            input_hash=meta["input_hash"],
            output_hash=meta["input_hash"],
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return data, meta, record


def _event_type_counts(raw: mne.io.BaseRaw) -> dict[str, int]:
    descriptions = [ann["description"] for ann in raw.annotations]
    counts: dict[str, int] = {}
    for desc in descriptions:
        counts[desc] = counts.get(desc, 0) + 1
    return counts


def eeg_data(raw: mne.io.BaseRaw) -> np.ndarray:
    """只取 EEG 通道数据，排除 EOG 等非 EEG 通道。"""
    picks = mne.pick_types(raw.info, eeg=True, exclude=[])
    return raw.get_data(picks=picks)


def eeg_names(raw: mne.io.BaseRaw) -> list[str]:
    picks = mne.pick_types(raw.info, eeg=True, exclude=[])
    return [raw.ch_names[i] for i in picks]