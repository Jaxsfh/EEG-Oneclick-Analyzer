"""EDF / SET 读取、通道名规范化、EOG 识别、输入校验。

规范来源：specs/02-pipeline.md 第 1 节（FR-01），1.5 节（FR-11 读取失败提示）。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import mne
import numpy as np

from core.config import get
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from reading.companions import find_bdf_event_file, is_neuracle_event_filename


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
    file_path: Path, suffix: str, event_path: Path | None = None
) -> tuple[
    mne.io.BaseRaw | mne.BaseEpochs,
    str,
    bool,
    str,
    dict[str, Any] | None,
]:
    """返回 (数据对象, 读取入口, 是否已分段, 事件来源, BDF 事件合并信息)。"""
    if suffix == ".edf":
        try:
            raw = mne.io.read_raw_edf(file_path, preload=True, verbose="ERROR")
            return raw, "read_raw_edf", False, "", None
        except Exception as exc:
            raise InputError(
                f"EDF 读取失败：{file_path.name}。文件可能损坏或不完整。"
                "请重新导出后重试。"
            ) from exc
    if suffix == ".bdf":
        if event_path is None and is_neuracle_event_filename(file_path.name):
            raise InputError(
                f"检测到事件文件 {file_path.name}，请同时选中对应的脑电数据文件"
                "（如 data.bdf）一起上传。"
            )
        try:
            raw = mne.io.read_raw_bdf(file_path, preload=True, verbose="ERROR")
        except Exception as exc:
            raise InputError(
                f"BDF 读取失败：{file_path.name}。文件可能损坏、不完整或不是 BDF 文件。"
                "请重新导出后重试。"
            ) from exc
        event_info = _merge_bdf_events(raw, file_path, event_path)
        if event_info is None:
            raw, source = _ensure_bdf_events(raw)
        else:
            source = str(event_info["source"])
        return raw, "read_raw_bdf", False, source, event_info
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
        return raw, "read_raw_brainvision", False, "", None
    if suffix == ".fif":
        try:
            raw = mne.io.read_raw_fif(file_path, preload=True, verbose="ERROR")
            return raw, "read_raw_fif", False, "", None
        except Exception:
            try:
                epochs = mne.read_epochs(file_path, preload=True, verbose="ERROR")
                return epochs, "read_epochs_fif", True, "", None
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
        return raw, f"read_raw_{suffix[1:]}", False, "", None
    if suffix != ".set":
        raise InputError(
            f"不支持的格式「{suffix or '无扩展名'}」。请上传 EDF、BDF、SET、"
            "BrainVision（.vhdr）、FIF、GDF 或 CNT 文件。"
        )
    try:
        raw = mne.io.read_raw_eeglab(file_path, preload=True, eog="auto", verbose="ERROR")
        return raw, "read_raw_eeglab", False, "", None
    except Exception as raw_exc:
        if ".fdt" in str(raw_exc):
            raise InputError(
                f"SET 文件缺少伴随数据文件 {file_path.with_suffix('.fdt').name}。"
                "请把同名 .fdt 与 .set 放在同一目录后重试。"
            ) from raw_exc
        try:
            epochs = mne.read_epochs_eeglab(file_path, verbose="ERROR")
            return epochs, "read_epochs_eeglab", True, "", None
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


def _has_valid_annotations(annotations: mne.Annotations) -> bool:
    return any(
        not str(description).startswith("BAD")
        for description in annotations.description
    )


def _bdf_event_annotations(event_path: Path) -> tuple[mne.Annotations, Any]:
    try:
        annotations = mne.read_annotations(event_path)
    except Exception as exc:
        raise InputError(
            f"事件文件读取失败：{event_path.name}。"
            "请确认它是有效的 BDF+ 事件文件，并与 data.bdf 一起上传。"
        ) from exc
    event_meas_date = annotations.orig_time
    if event_meas_date is None:
        try:
            event_raw = mne.io.read_raw_bdf(
                event_path, preload=False, verbose="ERROR"
            )
            event_meas_date = event_raw.info.get("meas_date")
        except Exception:
            event_meas_date = None
    return annotations, event_meas_date


def _merge_bdf_events(
    raw: mne.io.BaseRaw,
    data_path: Path,
    event_path: Path | None,
) -> dict[str, Any] | None:
    """读取 Neuracle evt.bdf 标注，按 meas_date 校准后合并进主 BDF。"""
    main_has_events = _has_valid_annotations(raw.annotations)
    candidate = event_path
    if candidate is None:
        if main_has_events:
            return None
        candidate = find_bdf_event_file(data_path)
        if candidate is None:
            return None
    else:
        candidate = Path(candidate)
        if not candidate.is_file():
            raise InputError(
                f"事件文件不存在：{candidate.name}。请与主数据文件一起上传。"
            )
        if candidate.suffix.lower() != ".bdf":
            raise InputError("事件伴随文件必须是 .bdf（通常为 evt.bdf）。")
        if candidate.resolve() == data_path.resolve():
            raise InputError(
                "事件文件不能与主数据文件相同，请同时选择 data.bdf 与 evt.bdf。"
            )

    annotations, event_meas_date = _bdf_event_annotations(candidate)
    main_meas_date = raw.info.get("meas_date")
    shift_s = 0.0
    if event_meas_date is not None and main_meas_date is not None:
        shift_s = (event_meas_date - main_meas_date).total_seconds()
    duration = float(raw.times[-1])
    event_rows: list[tuple[float, float, str]] = []
    dropped = 0
    for onset, duration_s, description in zip(
        annotations.onset, annotations.duration, annotations.description
    ):
        description = str(description)
        if description.startswith("BAD"):
            continue
        adjusted = float(onset) + shift_s
        if adjusted < 0 or adjusted > duration:
            dropped += 1
            continue
        event_rows.append((adjusted, float(duration_s), description))
    if not event_rows:
        raise InputError(
            f"事件文件 {candidate.name} 没有落入主数据时间范围的有效事件。"
            "请检查 evt.bdf 与 data.bdf 的 meas_date 是否一致。"
        )

    existing_rows = [
        (float(annotation["onset"]), float(annotation["duration"]),
         str(annotation["description"]))
        for annotation in raw.annotations
    ]
    existing_event_count = sum(
        1 for _, _, description in existing_rows
        if not description.startswith("BAD")
    )
    merged_rows: list[tuple[float, float, str]] = []
    seen: set[tuple[float, float, str]] = set()
    for onset, duration_s, description in [*existing_rows, *event_rows]:
        key = (round(onset, 6), round(duration_s, 6), description)
        if key in seen:
            continue
        seen.add(key)
        merged_rows.append((onset, duration_s, description))
    raw.set_annotations(mne.Annotations(
        onset=[row[0] for row in merged_rows],
        duration=[row[1] for row in merged_rows],
        description=[row[2] for row in merged_rows],
        orig_time=main_meas_date,
    ))
    total_event_count = sum(
        1 for _, _, description in merged_rows
        if not description.startswith("BAD")
    )
    if existing_event_count:
        source = (
            f"annotation 事件 + 事件文件 {candidate.name}"
            f"（合并后 {total_event_count} 个事件）"
        )
    else:
        source = f"事件文件 {candidate.name}（{len(event_rows)} 个事件）"
    return {
        "file": candidate.name,
        "event_count": len(event_rows),
        "main_existing_events": existing_event_count,
        "shift_s": round(shift_s, 6),
        "dropped": dropped,
        "source": source,
        "total_events": total_event_count,
    }


def parse_drop_channels(value: Any) -> list[str]:
    """把配置值统一为去重后的通道名列表；非法类型抛中文 ParamError。"""
    if value is None:
        return []
    if isinstance(value, str):
        parts = re.split(r"[,，;；\n]+", value)
    elif isinstance(value, (list, tuple, set)):
        parts = [str(item) for item in value]
    else:
        from preprocess.filters import ParamError

        raise ParamError("剔除电极配置必须是通道名列表或逗号分隔的字符串。")
    names: list[str] = []
    seen: set[str] = set()
    for part in parts:
        name = str(part).strip()
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            names.append(name)
    return names


def _apply_drop_channels(
    data: mne.io.BaseRaw | mne.BaseEpochs,
    requested: list[str],
) -> dict[str, Any]:
    """按原始通道名剔除；缺失项忽略，剩余 EEG < 2 时抛 ParamError。"""
    exact = set(data.ch_names)
    insensitive = {name.casefold(): name for name in data.ch_names}
    applied: list[str] = []
    missing: list[str] = []
    for requested_name in requested:
        actual = requested_name if requested_name in exact else insensitive.get(
            requested_name.casefold()
        )
        if actual is None:
            missing.append(requested_name)
        elif actual not in applied:
            applied.append(actual)
    n_before = len(data.ch_names)
    if applied:
        data.drop_channels(applied)
    n_after = len(data.ch_names)
    n_eeg = len(mne.pick_types(data.info, eeg=True, exclude=[]))
    if n_eeg < 2:
        from preprocess.filters import ParamError

        raise ParamError(
            f"剔除电极后剩余 EEG 通道不足 2 个（当前 {n_eeg} 个）。"
            "请减少剔除项，至少保留 2 个 EEG 通道。"
        )
    return {
        "requested": list(requested),
        "applied": applied,
        "missing": missing,
        "n_before": n_before,
        "n_after": n_after,
        "n_eeg": n_eeg,
    }


def _identify_eog(raw: mne.io.BaseRaw, config: dict[str, Any]) -> list[str]:
    """EEGLAB 默认把 EOG1/EOG2 读为 eeg，需显式识别（OI-21）。"""
    names = [ch for ch in raw.ch_names if ch.upper().startswith("EOG")]
    if names:
        raw.set_channel_types({ch: "eog" for ch in names})
    return names


def load(
    path: str | Path,
    config: dict[str, Any],
    order: int = 1,
    event_path: str | Path | None = None,
) -> tuple[Any, dict[str, Any], StepRecord]:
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
        if event_path is not None and suffix != ".bdf":
            raise InputError(
                "事件伴随文件仅适用于 BDF（如 Neuracle data.bdf + evt.bdf）。"
            )
        event_path_obj = Path(event_path) if event_path is not None else None
        data, reader, is_epoched, event_source, event_info = _read_raw(
            file_path, suffix, event_path_obj
        )
        drop_value = config.get("preprocess", {}).get("drop_channels", [])
        requested_drop = parse_drop_channels(drop_value)
        drop_info = _apply_drop_channels(data, requested_drop) if requested_drop else None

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
            "event_file": event_info["file"] if event_info else None,
            "event_file_events": int(event_info["event_count"]) if event_info else 0,
            "event_shift_s": float(event_info["shift_s"]) if event_info else 0.0,
            "input_hash": fingerprint(data),
            **({
                "drop_channels_requested": drop_info["requested"],
                "drop_channels_applied": drop_info["applied"],
                "drop_channels_missing": drop_info["missing"],
                "n_channels_before_drop": drop_info["n_before"],
                "n_dropped_channels": len(drop_info["applied"]),
            } if drop_info else {}),
        }
        status = "degraded" if (unmatched or not montage_available) else "ok"
        reason = f"读取成功（{reader}）：{n_channels} 个通道，{n_events} 个事件。"
        if status == "degraded":
            reason = (
                f"通道名规范化后仍有 {len(unmatched)} 个通道未匹配标准电极位置；"
                f"montage_available={montage_available}。拓扑图与空间插值将按降级策略处理。"
            )
        event_note = ""
        if event_info:
            event_note = (
                f"已合并事件文件 {event_info['file']}"
                f"（{event_info['event_count']} 个事件，"
                f"时间偏移 {event_info['shift_s']:+.3f} s）"
            )
            if event_info["dropped"]:
                event_note += (
                    f"；{event_info['dropped']} 个事件超出主文件时间范围已忽略"
                )
        drop_note = ""
        if drop_info:
            applied_text = "、".join(drop_info["applied"]) or "无"
            missing_text = "、".join(drop_info["missing"])
            drop_note = (
                f"用户手动剔除电极：{applied_text}"
                f"（{len(drop_info['applied'])} 个）。"
            )
            if missing_text:
                drop_note += f"未在数据中找到的忽略项：{missing_text}。"
        notes = [note for note in (
            entry_switch,
            f"事件来源：{event_source}" if event_source else "",
            event_note,
            drop_note,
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
                "event_file": event_info["file"] if event_info else None,
                "event_file_events": int(event_info["event_count"]) if event_info else 0,
                "event_shift_s": float(event_info["shift_s"]) if event_info else 0.0,
                **({
                    "drop_channels_requested": drop_info["requested"],
                    "drop_channels_applied": drop_info["applied"],
                    "drop_channels_missing": drop_info["missing"],
                } if drop_info else {}),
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
                **({
                    "n_channels_before_drop": drop_info["n_before"],
                    "n_dropped_channels": len(drop_info["applied"]),
                } if drop_info else {}),
            },
            duration_s=timer.elapsed,
            input_hash=meta["input_hash"],
            output_hash=meta["input_hash"],
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return data, meta, record


def read_channel_names(path: str | Path, config: dict[str, Any]) -> list[str]:
    """仅读文件头返回全部通道名，供专家模式剔除电极选择；不做完整读取。"""
    requested_path = validate_input(path, config)
    file_path = requested_path
    suffix = file_path.suffix.lower()
    if suffix == ".eeg":
        header = file_path.with_suffix(".vhdr")
        if not header.is_file():
            raise InputError(
                "BrainVision 的 .eeg 文件不含头信息，无法读取通道名。"
                "请同时上传对应的 .vhdr 文件。"
            )
        file_path = header
        suffix = ".vhdr"
    if suffix in (".fdt", ".vmrk"):
        raise InputError("该伴随文件不包含通道头；请选择主数据文件。")
    try:
        if suffix == ".edf":
            data = mne.io.read_raw_edf(file_path, preload=False, verbose="ERROR")
        elif suffix == ".bdf":
            data = mne.io.read_raw_bdf(file_path, preload=False, verbose="ERROR")
        elif suffix == ".vhdr":
            data = mne.io.read_raw_brainvision(
                file_path, preload=False, verbose="ERROR"
            )
        elif suffix == ".fif":
            try:
                data = mne.io.read_raw_fif(
                    file_path, preload=False, verbose="ERROR"
                )
            except Exception:
                data = mne.read_epochs(file_path, preload=False, verbose="ERROR")
        elif suffix == ".gdf":
            data = mne.io.read_raw_gdf(file_path, preload=False, verbose="ERROR")
        elif suffix == ".cnt":
            data = mne.io.read_raw_cnt(file_path, preload=False, verbose="ERROR")
        elif suffix == ".set":
            try:
                data = mne.io.read_raw_eeglab(
                    file_path, preload=False, verbose="ERROR"
                )
            except Exception:
                data = mne.read_epochs_eeglab(file_path, verbose="ERROR")
        else:
            raise InputError(f"不支持的格式：{suffix or '无扩展名'}")
    except InputError:
        raise
    except Exception as exc:
        raise InputError(
            f"读取通道头失败：{file_path.name}。可改为手动输入通道名。"
        ) from exc
    return list(data.ch_names)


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