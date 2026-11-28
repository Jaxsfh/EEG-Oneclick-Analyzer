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
        raise InputError(
            f"路径不是文件：{file_path}。请上传一个主数据文件（EDF/BDF/SET/BrainVision/FIF/GDF/CNT）。"
        )
    suffix = file_path.suffix.lower()
    if suffix not in allowed:
        raise InputError(
            f"不支持的格式「{suffix or '无扩展名'}」。当前支持：{', '.join(allowed)}。"
            "请上传 EDF、BDF、SET、BrainVision（.vhdr）、FIF、GDF 或 CNT 文件。"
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


def _read_raw(
    file_path: Path, suffix: str
) -> tuple[mne.io.BaseRaw | mne.BaseEpochs, str, bool, str]:
    """返回 (数据对象, 实际读取入口, 是否已分段, 事件来源说明)。"""
    if suffix == ".edf":
        try:
            raw = mne.io.read_raw_edf(file_path, preload=True, verbose="ERROR")
            return raw, "read_raw_edf", False, ""
        except Exception as exc:
            raise InputError(
                f"EDF 读取失败：{file_path.name}。文件可能损坏或不完整。"
                "请重新导出后重试。"
            ) from exc
    if suffix == ".bdf":
        try:
            raw = mne.io.read_raw_bdf(file_path, preload=True, verbose="ERROR")
        except Exception as exc:
            raise InputError(
                f"BDF 读取失败：{file_path.name}。文件可能损坏、不完整或不是 BDF 文件。"
                "请重新导出后重试。"
            ) from exc
        raw, source = _ensure_bdf_events(raw)
        return raw, "read_raw_bdf", False, source
    if suffix == ".vhdr":
        eeg_path = file_path.with_suffix(".eeg")
        if not eeg_path.is_file():
            raise InputError(
                f"BrainVision 缺少数据文件 {eeg_path.name}。"
                "请同时上传同名 .vhdr、.eeg 与可选的 .vmrk 文件。"
            )
        try:
            raw = mne.io.read_raw_brainvision(file_path, preload=True, verbose="ERROR")
        except Exception as exc:
            raise InputError(
                f"BrainVision 读取失败：{file_path.name}。请确认 .vhdr、.eeg 与 .vmrk 完整且相互匹配。"
            ) from exc
        return raw, "read_raw_brainvision", False, ""
    if suffix == ".fif":
        try:
            raw = mne.io.read_raw_fif(file_path, preload=True, verbose="ERROR")
            return raw, "read_raw_fif", False, ""
        except Exception:
            try:
                epochs = mne.read_epochs(file_path, preload=True, verbose="ERROR")
                return epochs, "read_epochs_fif", True, ""
            except Exception as exc:
                raise InputError(
                    f"FIF 读取失败：{file_path.name}。文件可能损坏、不是 FIF，或缺少 split 文件。"
                    "请确认文件完整后重试。"
                ) from exc
    if suffix in (".gdf", ".cnt"):
        reader = mne.io.read_raw_gdf if suffix == ".gdf" else mne.io.read_raw_cnt
        label = "GDF" if suffix == ".gdf" else "CNT"
        try:
            raw = reader(file_path, preload=True, verbose="ERROR")
        except Exception as exc:
            raise InputError(
                f"{label} 读取失败：{file_path.name}。文件可能损坏或不是有效的 {label} 文件。"
                "请重新导出后重试。"
            ) from exc
        return raw, f"read_raw_{suffix[1:]}", False, ""
    if suffix != ".set":
        raise InputError(
            f"不支持的格式「{suffix or '无扩展名'}」。请上传 EDF、BDF、SET、"
            "BrainVision（.vhdr）、FIF、GDF 或 CNT 文件。"
        )
    try:
        raw = mne.io.read_raw_eeglab(file_path, preload=True, eog="auto", verbose="ERROR")
        return raw, "read_raw_eeglab", False, ""
    except Exception as raw_exc:
        if ".fdt" in str(raw_exc):
            raise InputError(
                f"SET 文件缺少伴随数据文件 {file_path.with_suffix('.fdt').name}。"
                "请把同名 .fdt 与 .set 放在同一目录后重试。"
            ) from raw_exc
        try:
            epochs = mne.read_epochs_eeglab(file_path, verbose="ERROR")
            return epochs, "read_epochs_eeglab", True, ""
        except Exception:
            raise InputError(
                f"SET 读取失败：{file_path.name}。文件可能损坏、版本不兼容或缺少数据。"
                "请确认 .set 与 .fdt 完整后重试。"
            ) from raw_exc


def _ensure_bdf_events(raw: mne.io.BaseRaw) -> tuple[mne.io.BaseRaw, str]:
    """BDF 的 annotation 为空时，从 Status/STIM 刺激通道提取事件。"""
    descriptions = [] if raw.annotations is None else [
        str(item["description"]) for item in raw.annotations
    ]
    if any(not description.startswith("BAD") for description in descriptions):
        return raw, "annotation 事件"
    candidates = [
        name for name in raw.ch_names
        if any(token in name.upper() for token in ("STATUS", "STIM", "TRIGGER"))
        or name.upper().startswith("STI")
    ]
    for channel in candidates:
        try:
            events = mne.find_events(
                raw, stim_channel=channel, shortest_event=1, verbose="ERROR"
            )
        except Exception:
            continue
        if len(events) == 0:
            continue
        sfreq = float(raw.info["sfreq"])
        raw.set_annotations(mne.Annotations(
            onset=events[:, 0] / sfreq,
            duration=[0.0] * len(events),
            description=[str(int(code)) for code in events[:, 2]],
        ))
        return raw, f"刺激通道 {channel}（{len(events)} 个事件）"
    return raw, "未找到事件标注或可解析的刺激通道"


def _identify_eog(raw: mne.io.BaseRaw, config: dict[str, Any]) -> list[str]:
    """EEGLAB 默认把 EOG1/EOG2 读为 eeg，需显式识别（OI-21）。"""
    names = [ch for ch in raw.ch_names if ch.upper().startswith("EOG")]
    if names:
        raw.set_channel_types({ch: "eog" for ch in names})
    return names


def load(path: str | Path, config: dict[str, Any], order: int = 1) -> tuple[Any, dict[str, Any], StepRecord]:
    """S01_read：读取 + 规范化 + 元信息。失败抛 InputError（可读消息）。"""
    with Timer() as timer:
        requested_path = validate_input(path, config)
        file_path = requested_path
        suffix = file_path.suffix.lower()
        entry_switch = ""
        if suffix == ".eeg":
            header = file_path.with_suffix(".vhdr")
            if not header.is_file():
                raise InputError(
                    "BrainVision 的 .eeg 文件不含头信息，请同时上传对应的 .vhdr 与 .vmrk 文件；"
                    "若为其他设备专有 .eeg 格式，请先导出为 EDF/BDF/SET。"
                )
            entry_switch = (
                f"已从单独的 {file_path.name} 自动切换到同名 {header.name} 读取。"
            )
            file_path = header
            suffix = ".vhdr"
        if suffix == ".fdt":
            raise InputError(
                "不能单独读取 .fdt 文件；请同时上传同名的 .set 与 .fdt。"
            )
        if suffix == ".vmrk":
            raise InputError(
                "不能单独读取 BrainVision .vmrk 标记文件；请同时上传同名的 .vhdr 与 .eeg。"
            )
        data, reader, is_epoched, event_source = _read_raw(file_path, suffix)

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
            "requested_path": str(requested_path),
            "entry_switch": entry_switch,
            "event_source": event_source,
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
        notes = [note for note in (
            entry_switch,
            f"事件来源：{event_source}" if event_source else "",
        ) if note]
        if notes:
            reason += " " + " ".join(notes)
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
                "requested_path": requested_path.name,
                "entry_switch": entry_switch,
                "event_source": event_source,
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