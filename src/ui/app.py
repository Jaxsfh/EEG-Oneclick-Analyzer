"""Streamlit 界面入口（FR-06）。

启动：.venv/Scripts/python.exe -m streamlit run src/ui/app.py
上传 → 一键分析 → 体检概览/质量评级 → 步骤结果/执行日志（可关闭）→ 报告与复现包。
"""

from __future__ import annotations

import html
import tempfile
from pathlib import Path
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from core.config import load_config
from core.figures import select_channel_indices
from core.pipeline import capture_step_raws, run_pipeline
from export.report import (
    build_report,
    display_pairs,
    metric_table_rows,
    summary_rows,
    write_report,
)
from export.repro import build_bundle
from interpret.engine import interpret
from preprocess.filters import ParamError
from reading.loader import InputError, parse_drop_channels, read_channel_names
from ui.interactive_eeg import build_payload, component_html
from ui.lightbox import LIGHTBOX_HTML
from ui.theme import BACKGROUND_PATH, background_data_uri, build_theme_css
from ui.view import (
    UPLOAD_TYPES,
    apply_param_overrides,
    auto_drop_candidates,
    build_param_controls,
    build_view,
    erp_condition_rows,
    erp_peak_rows,
    interpretation_rows,
    limitation_rows,
    select_upload_entry,
    spectrum_band_rows,
    spectrum_channel_rows,
    spectrum_fit_rows,
    with_drop_channels,
)

st.set_page_config(page_title="EEG 一键分析助手", layout="wide")
st.markdown(
    """
    <style>
    [data-testid="stAppDeployButton"], .stAppDeployButton { display: none !important; }
    [data-testid="stImage"] img { width: 100%; height: auto; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(show_spinner=False)
def _background_uri(path: str) -> str | None:
    return background_data_uri(path)


def _render_sidebar() -> tuple[bool, float, float]:
    with st.sidebar:
        st.markdown(
            """
            <div class="eeg-brand">
              <div class="eeg-brand-mark">EEG</div>
              <h2>一键分析助手</h2>
              <p>本地离线脑电工作台<br>S01–S17 全链路可追溯</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.markdown("**界面外观**")
        show_background = st.checkbox(
            "显示背景图",
            value=True,
            key="show_background",
            help="关闭后使用暮蓝渐变纯净背景；背景图不会写入报告。",
        )
        card_alpha = st.slider(
            "卡片不透明度",
            min_value=0.15,
            max_value=0.98,
            value=0.62,
            step=0.05,
            key="card_bg_alpha",
            help="默认 0.62；同时驱动主内容、上传卡、标签页和数据的玻璃表面。",
        )
        scrim_alpha = st.slider(
            "背景遮罩暗度",
            min_value=0.00,
            max_value=0.85,
            value=0.18,
            step=0.05,
            key="bg_scrim_alpha",
            help="0.00 时背景原图完全清晰；提高后背景更暗、数据更聚焦。",
        )
        st.caption("滑块即时生效；背景只影响工作台，不影响分析、报告与复现包。")
        st.markdown(
            """
            <div class="eeg-side-card">
              <strong>输入</strong><br>
              EDF · BDF · SET · BrainVision<br>
              FIF · GDF · CNT
            </div>
            <div class="eeg-side-card">
              <strong>范围</strong><br>
              预处理 · 频谱 · ERP · 质量指标<br>
              <span class="accent">不用于临床判断</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.caption("v1.2 · 本地临时目录处理")
    return bool(show_background), float(card_alpha), float(scrim_alpha)


_RATING_CLASS = {
    "绿": "green",
    "黄": "yellow",
    "红": "red",
    "信息项": "info",
    "不可用": "unavailable",
}


def _quality_summary_html(rows: list[dict[str, str]]) -> str:
    badges = []
    for row in rows:
        rating = row.get("评级", "")
        css_class = _RATING_CLASS.get(rating, "unavailable")
        title = (
            f"{row.get('指标', '')} {row.get('名称', '')}："
            f"{row.get('取值', '')} {row.get('单位', '')}（{rating}）"
        )
        badges.append(
            f'<span class="eeg-quality-badge {css_class}" '
            f'title="{html.escape(title, quote=True)}">'
            f'<span class="q-id">{html.escape(row.get("指标", ""))}</span>'
            f"{html.escape(rating)}</span>"
        )
    legend = (
        '<div class="eeg-quality-legend">'
        '<span class="green">绿</span><span class="yellow">黄</span>'
        '<span class="red">红</span><span class="info">信息项</span>'
        '<span class="unavailable">不可用</span>'
        "</div>"
    )
    return f'<div class="eeg-quality-strip">{"".join(badges)}</div>{legend}'


def _interpretation_cards_html(items: list[Any], kind: str) -> str:
    rows = interpretation_rows(items)
    parts = []
    for item, row in zip(items, rows):
        if kind == "limitation" and not item.rule_id.startswith("R-LIM-"):
            continue
        if kind == "refusal" and not item.is_refusal:
            continue
        if kind == "descriptive" and (
            item.is_refusal or item.rule_id.startswith("R-LIM-")
        ):
            continue
        evidence = (
            f'<div class="evidence">证据：{html.escape(str(row.get("证据", "")))}</div>'
            if row.get("证据") else ""
        )
        parts.append(
            f'<div class="eeg-interpret-card {kind}">'
            f'<div class="rule">{html.escape(item.rule_id)}</div>'
            f'<div class="copy">{html.escape(str(row.get("文本", "")))}</div>'
            f"{evidence}</div>"
        )
    return "".join(parts)


def _workdir() -> Path:
    if "workdir" not in st.session_state:
        st.session_state["workdir"] = tempfile.mkdtemp(prefix="eeg_ui_")
    return Path(st.session_state["workdir"])


def _save_upload(uploaded, directory: Path) -> Path:
    path = directory / uploaded.name
    path.write_bytes(uploaded.getvalue())
    return path


def _uploaded_files(*values) -> list:
    files = []
    for value in values:
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            files.extend(value)
        else:
            files.append(value)
    return files


def _save_uploads(files: list, directory: Path) -> list[Path]:
    return [_save_upload(uploaded, directory) for uploaded in files]


def _header_channels(files: list, config: dict) -> list[str]:
    """轻量缓存：仅读文件头获取通道名；失败返回空列表供手动输入回退。"""
    if not files:
        return []
    signature = tuple(sorted(
        (uploaded.name, int(getattr(uploaded, "size", 0) or 0))
        for uploaded in files
    ))
    cache = st.session_state.setdefault("header_channels_cache", {})
    if signature in cache:
        return list(cache[signature])
    try:
        with tempfile.TemporaryDirectory(prefix="eeg_header_") as tmp:
            paths = _save_uploads(files, Path(tmp))
            main_path = select_upload_entry(paths)
            names = read_channel_names(main_path, config)
    except Exception:
        names = []
    if len(cache) >= 8:
        cache.clear()
    cache[signature] = list(names)
    return list(names)


def _render_drop_channels(config: dict, files: list, channels: list[str]) -> list[str]:
    """专家模式剔除电极：multiselect + 自动辅助通道 + 手动输入兜底。"""
    current = parse_drop_channels(
        config.get("preprocess", {}).get("drop_channels", [])
    )
    options = sorted(channels)
    signature = tuple(sorted(
        (uploaded.name, int(getattr(uploaded, "size", 0) or 0))
        for uploaded in files
    ))
    if st.session_state.get("drop_channels_signature") != signature:
        st.session_state["drop_channels_signature"] = signature
        st.session_state["drop_channels_multiselect"] = [
            channel for channel in current if channel in options
        ]
        st.session_state["drop_channels_manual"] = ", ".join(
            channel for channel in current if channel not in options
        )
    with st.expander("剔除无用电极（可选）", expanded=False):
        if options:
            st.caption(
                f"已读取当前文件 {len(options)} 个通道；可直接搜索勾选，"
                "自动按钮仅匹配实际存在的辅助通道。"
            )
            if st.button(
                "自动勾选常见非脑电/辅助通道",
                key="drop_channels_auto_button",
            ):
                automatic = auto_drop_candidates(options)
                selected_now = st.session_state.get("drop_channels_multiselect", [])
                st.session_state["drop_channels_multiselect"] = [
                    channel for channel in options
                    if channel in set(selected_now) | set(automatic)
                ]
                st.rerun()
            selected = st.multiselect(
                "选择要剔除的通道",
                options=options,
                key="drop_channels_multiselect",
            )
        else:
            selected = []
            st.caption(
                "未能读取通道头，请在下方手动输入。"
                if files else "上传文件后可读取通道名。"
            )
        manual = st.text_input(
            "或手动输入通道名（逗号分隔，可选）",
            key="drop_channels_manual",
        )
        merged: list[str] = []
        seen: set[str] = set()
        for channel in [*selected, *parse_drop_channels(manual)]:
            key = channel.casefold()
            if channel and key not in seen:
                seen.add(key)
                merged.append(channel)
        if merged:
            st.caption("将剔除：" + "、".join(merged))
        st.caption("剔除在 S01 读取后、S02 体检前执行；未找到的名称会安全忽略并记录。")
    return merged


def _run(path: Path, config: dict):
    figures = _workdir() / "figures"
    figures.mkdir(exist_ok=True)
    return run_pipeline(path, config, figures_dir=figures)


def _run_with_status(path: Path, config: dict):
    with st.status("正在执行分析（S01–S14）...", expanded=True) as status:
        progress = st.progress(0)
        st.write("读取 → 体检 → 预处理 → 频谱 / ERP → 质量指标")
        try:
            result = _run(path, config)
        except Exception:
            status.update(label="分析失败", state="error", expanded=True)
            raise
        progress.progress(100)
        status.update(label="分析完成", state="complete", expanded=False)
        return result


def _show_error(exc: Exception) -> None:
    st.error(str(exc))


def _render_control(control: dict):
    key = control["key"]
    kind = control["kind"]
    value = control["value"]
    widget_key = f"param_{key}"
    if kind == "bool":
        return st.checkbox(control["label"], value=bool(value), key=widget_key)
    if kind == "int":
        return st.number_input(
            control["label"], min_value=int(control.get("min", 1)),
            max_value=int(control.get("max", 10000)),
            value=int(value), step=int(control.get("step", 1)), key=widget_key,
        )
    if kind == "float":
        return st.number_input(
            control["label"], min_value=float(control.get("min", -1e6)),
            max_value=float(control.get("max", 1e6)),
            value=float(value), step=float(control.get("step", 0.1)), key=widget_key,
        )
    if kind == "choice":
        options = list(control["options"])
        index = options.index(value) if value in options else 0
        return st.selectbox(control["label"], options, index=index, key=widget_key)
    if kind == "choice_list":
        options = list(control["options"])
        current = value[0] if isinstance(value, (list, tuple)) and value else options[0]
        index = options.index(current) if current in options else 0
        return [st.selectbox(control["label"], options, index=index, key=widget_key)]
    if kind == "range":
        low, high = float(value[0]), float(value[1])
        columns = st.columns(2)
        low_value = columns[0].number_input(
            f"{control['label']} 下限", min_value=float(control.get("min", -1e6)),
            max_value=float(control.get("max", 1e6)), value=low,
            step=float(control.get("step", 0.1)), key=f"{widget_key}_low",
        )
        high_value = columns[1].number_input(
            f"{control['label']} 上限", min_value=float(control.get("min", -1e6)),
            max_value=float(control.get("max", 1e6)), value=high,
            step=float(control.get("step", 0.1)), key=f"{widget_key}_high",
        )
        return [low_value, high_value]
    raise ValueError(f"未知控件类型：{kind}")


def _table_height(n_rows: int, expand: bool):
    if expand:
        return "auto"
    return min(600, max(120, 35 * (n_rows + 1)))


def _show_table(rows: list[dict], key: str, expand: bool) -> None:
    if not rows:
        st.caption("暂无可展示数据。")
        return
    st.dataframe(
        rows,
        width="stretch",
        height=_table_height(len(rows), expand),
        hide_index=True,
        key=key,
    )


def _render_figure(figure: dict) -> None:
    path = Path(str(figure.get("path", "")))
    caption = figure.get("caption", "")
    if not path.is_file():
        st.caption(f"图片不可用：{caption}")
        return
    st.image(str(path), caption=caption, width="stretch")


def _render_interactive_viewer(
    result, step_id: str, input_path: str | None, config: dict
) -> None:
    with st.expander("查看全部通道 / 指定时间段"):
        enabled = st.checkbox(
            "启动交互绘图", value=False, key=f"interactive_enabled_{step_id}"
        )
        if not enabled:
            st.caption("按需启动；默认不序列化信号，不影响一键分析耗时。")
            return
        if not input_path:
            st.info("当前会话缺少输入文件路径，无法重建步骤前后信号。")
            return
        record = result.record(step_id)
        cache = st.session_state.setdefault("eeg_interactive_payloads", {})
        key = f"{result.meta.get('input_hash', '')}|{record.output_hash}|{step_id}"
        payload = cache.get(key)
        if payload is None:
            try:
                with st.spinner("正在按需构建步骤前后波形（不重跑默认分析）..."):
                    captured = capture_step_raws(input_path, config, step_id)
                    if captured is not None:
                        payload = build_payload(captured[0], captured[1], step_id)
                if payload is not None:
                    if len(cache) >= 5:
                        cache.clear()
                    cache[key] = payload
            except Exception as exc:  # 可读提示，不泄露 traceback
                st.info(f"交互波形构建失败：{exc}")
                return
        if payload is None:
            st.info("该步骤没有可用的公共 EEG 通道，或前后采样率不一致，未生成交互波形。")
            return
        estimate = payload.get("estimate", {})
        st.caption(
            f"公共 EEG 通道 {len(payload['channels'])} 个 · "
            f"总时长 {payload['duration_s']:.1f} s · "
            f"包络约 {estimate.get('base64_mib', 0):.2f} MiB（Base64）"
        )
        components.html(component_html(payload), height=580, scrolling=False)


def _pairs_text(pairs: list[dict[str, str]]) -> str:
    return "；".join(f"{row['项目']}={row['值']}" for row in pairs)


def _render_record_tables(record, expand: bool) -> None:
    for title, mapping in (
        ("参数", record.params),
        ("处理前指标", record.metrics_before),
        ("处理后指标", record.metrics_after),
    ):
        st.markdown(f"**{title}**")
        _show_table(
            display_pairs(mapping, record.step_id),
            key=f"{record.step_id}_{title}",
            expand=expand,
        )


def _prepare_exports(result, config, input_path: str | None):
    report_bundle = None
    repro_bundle = None
    errors: list[str] = []
    items = None
    try:
        items = interpret(result, config)
    except Exception as exc:
        errors.append(f"解读预览失败：{exc}")
    if items is not None:
        try:
            report_bundle = build_report(result, config, interpretations=items)
        except Exception as exc:
            errors.append(f"报告生成失败：{exc}")
    if report_bundle is not None and input_path:
        try:
            repro_bundle = build_bundle(
                result, input_path,
                _workdir() / "repro_bundle.zip",
                records=report_bundle.records,
            )
        except Exception as exc:
            errors.append(f"复现包生成失败：{exc}")
    records = (
        repro_bundle.records if repro_bundle is not None
        else report_bundle.records if report_bundle is not None
        else result.records
    )
    return report_bundle, repro_bundle, records, items, errors


def _render_spectrum_tab(result, expand: bool) -> None:
    spectrum = result.analysis.get("spectrum") or {}
    if not spectrum:
        st.info("本次未产出频谱分析结果。")
        return
    st.subheader("频段均值")
    _show_table(spectrum_band_rows(spectrum), "spectrum_band_means", expand)
    st.subheader("逐通道绝对功率（µV²）")
    _show_table(
        spectrum_channel_rows(spectrum, relative=False),
        "spectrum_channel_absolute", expand,
    )
    st.subheader("逐通道相对功率（%）")
    _show_table(
        spectrum_channel_rows(spectrum, relative=True),
        "spectrum_channel_relative", expand,
    )
    st.subheader("逐通道 1/f 拟合参数")
    _show_table(spectrum_fit_rows(spectrum), "spectrum_fit", expand)
    if spectrum.get("truncation_note"):
        st.caption(spectrum["truncation_note"])
    if spectrum.get("excluded_bads"):
        st.caption(
            f"{len(spectrum['excluded_bads'])} 个坏道未参与频谱："
            f"{spectrum['excluded_bads']}。"
        )


def _render_erp_tab(result, config, expand: bool) -> None:
    erp = result.analysis.get("erp")
    if not erp:
        st.info("本次未产出 ERP 分析结果。")
        return
    source = erp.get("baseline_source")
    window = erp.get("baseline_applied")
    if source == "tool_applied":
        baseline_note = f"本工具按配置施加基线 {window} s（ERP 步骤未重复施加）"
    elif source == "input":
        baseline_note = "输入已带基线，未重复施加"
    else:
        baseline_note = "基线不可用（窗口超出数据范围）"
    st.write(f"基线口径：{baseline_note}")
    sem = erp.get("event_semantics") or {}
    st.write(f"事件语义：{sem.get('note', '事件语义未识别。')}")
    if sem.get("conditions"):
        st.subheader("逐条件事件语义")
        _show_table(
            [
                {"条件": condition, "事件语义": meaning}
                for condition, meaning in sem["conditions"].items()
            ],
            "erp_semantics", expand,
        )
    st.subheader("条件汇总")
    _show_table(erp_condition_rows(erp, config), "erp_conditions", expand)
    st.subheader("全部峰值明细")
    _show_table(erp_peak_rows(erp, config), "erp_all_peaks", expand)


def _render_interpretation_tab(
    items: list[Any] | None, error: str | None, expand: bool
) -> None:
    if error:
        _show_error(RuntimeError(error))
        return
    if not items:
        st.info("本次没有可展示的解读。")
        return
    st.subheader("规则化解读")
    descriptive = [
        item for item in items
        if not item.is_refusal and not item.rule_id.startswith("R-LIM-")
    ]
    refusals = [item for item in items if item.is_refusal]
    limitations_items = [
        item for item in items if item.rule_id.startswith("R-LIM-")
    ]
    st.caption("左侧色条：蓝色=描述性解读，琥珀=拒绝解读，灰蓝=局限性。")
    if descriptive:
        st.markdown("**描述性解读**")
        st.markdown(
            _interpretation_cards_html(descriptive, "descriptive"),
            unsafe_allow_html=True,
        )
    if refusals:
        st.markdown("**拒绝解读**")
        st.markdown(
            _interpretation_cards_html(refusals, "refusal"),
            unsafe_allow_html=True,
        )
    st.markdown("**完整规则明细**")
    _show_table(interpretation_rows(items), "interpretation_rules", expand)
    limitations = limitation_rows(items)
    st.subheader("局限性")
    if limitations_items:
        st.markdown(
            _interpretation_cards_html(limitations_items, "limitation"),
            unsafe_allow_html=True,
        )
    _show_table(limitations, "interpretation_limitations", expand)


def main() -> None:
    show_background, card_alpha, scrim_alpha = _render_sidebar()
    background_uri = _background_uri(str(BACKGROUND_PATH))
    if show_background and background_uri is None:
        st.sidebar.caption("背景资产缺失，已回退暮蓝渐变。")
    st.markdown(
        f"<style>{build_theme_css(background_uri if show_background else None, card_alpha, scrim_alpha)}</style>",
        unsafe_allow_html=True,
    )
    components.html(LIGHTBOX_HTML, height=0, scrolling=False)

    st.markdown(
        '<div class="eeg-eyebrow">EEG WORKBENCH · LOCAL ANALYSIS</div>',
        unsafe_allow_html=True,
    )
    st.title("EEG 一键分析助手")
    st.markdown(
        '<p class="eeg-hero-sub">'
        "上传 EDF / SET 等脑电文件，一键完成预处理、频谱与 ERP 分析，"
        "导出带解读的报告和可复现包。全程在本机临时目录处理，"
        '<span class="eeg-version-chip">v1.2 · S01–S17 审计链</span>'
        "</p>",
        unsafe_allow_html=True,
    )

    with st.container(border=True, key="upload_panel"):
        st.markdown(
            '<div class="eeg-eyebrow">01 · 数据与运行选项</div>',
            unsafe_allow_html=True,
        )
        mode_label = st.radio("模式", ["初学者", "专家"], horizontal=True)
        mode = "expert" if mode_label == "专家" else "novice"
        option_columns = st.columns(2)
        with option_columns[0]:
            show_steps = st.toggle("显示每一步结果", value=True)
        with option_columns[1]:
            show_log = st.toggle("显示执行步骤", value=True)

        uploaded = st.file_uploader(
            "上传脑电文件（可多选配套文件）",
            type=list(UPLOAD_TYPES),
            accept_multiple_files=True,
        )
        st.caption(
            "多文件规则：.set 需同时选择同名 .fdt；BrainVision 需同时选择 "
            ".vhdr + .eeg（可选 .vmrk）；Neuracle/博睿康需同时选择 "
            "data.bdf + evt.bdf；单传 .eeg/.fdt/.vmrk/evt.bdf 会提示补传。"
        )
        companion = st.file_uploader(
            "补充配套文件（可选，可多选）",
            type=list(UPLOAD_TYPES),
            accept_multiple_files=True,
        )

        config = st.session_state.get("config") or load_config()
        drop_selected = parse_drop_channels(
            config.get("preprocess", {}).get("drop_channels", [])
        )

        if mode == "expert":
            controls = build_param_controls(config, mode)
            overrides: dict[str, object] = {}
            group_names = list(dict.fromkeys(control["group"] for control in controls))
            for group_name in group_names:
                with st.expander(group_name, expanded=False):
                    for control in controls:
                        if control["group"] == group_name:
                            overrides[control["key"]] = _render_control(control)
            header_files = _uploaded_files(uploaded, companion)
            header_channels = _header_channels(header_files, config)
            drop_selected = _render_drop_channels(config, header_files, header_channels)
            if st.button("应用参数并重跑"):
                try:
                    new_config = apply_param_overrides(config, overrides)
                    new_config = with_drop_channels(new_config, drop_selected)
                    if "input_path" in st.session_state:
                        new_result = _run_with_status(
                            Path(st.session_state["input_path"]), new_config
                        )
                        st.session_state["config"] = new_config
                        st.session_state["result"] = new_result
                        st.success("已按新参数重跑。")
                    else:
                        st.session_state["config"] = new_config
                        st.info("参数已保存；上传文件后可一键分析。")
                except Exception as exc:  # 可读提示，不泄露 traceback
                    _show_error(exc)

        analyze_clicked = st.button(
            "一键分析", type="primary", width="stretch"
        )
        if analyze_clicked:
            files = _uploaded_files(uploaded, companion)
            if not files:
                st.warning("请先上传脑电文件及必要的配套文件。")
            else:
                try:
                    directory = _workdir()
                    paths = _save_uploads(files, directory)
                    path = select_upload_entry(paths)
                    run_config = with_drop_channels(config, drop_selected)
                    st.session_state["input_path"] = str(path)
                    st.session_state["config"] = run_config
                    st.session_state["result"] = _run_with_status(path, run_config)
                except Exception as exc:  # 可读提示，不泄露 traceback
                    _show_error(exc)

    result = st.session_state.get("result")
    if result is None:
        st.info("上传文件后点击「一键分析」。")
        return

    config = st.session_state.get("config") or config
    input_path = st.session_state.get("input_path")
    report_bundle, repro_bundle, display_records, interpret_items, export_errors = (
        _prepare_exports(result, config, input_path)
    )
    view = build_view(
        result, show_steps, show_log, mode, config, records=display_records
    )
    records_by_step = {record.step_id: record for record in display_records}
    interpret_error = next(
        (error for error in export_errors if error.startswith("解读预览失败")), None
    )
    expand_all = st.toggle("展开全部表格行", value=False, key="expand_all_tables")

    tabs = st.tabs([
        "概览与质量", "预处理全步骤", "频谱全量",
        "ERP 全量", "解读与局限", "导出",
    ])
    with tabs[0]:
        st.subheader("体检概览")
        metric_rows = metric_table_rows(result.analysis["metrics"]["table"])
        kpi_columns = st.columns(4)
        with kpi_columns[0]:
            st.metric("通道数", str(int(result.summary["n_channels"])))
        with kpi_columns[1]:
            st.metric("采样率", f"{float(result.summary['sfreq']):.1f} Hz")
        with kpi_columns[2]:
            st.metric("记录时长", f"{float(result.summary['duration_s']):.1f} s")
        with kpi_columns[3]:
            st.metric("事件数", str(int(result.summary["n_events"])))
        _show_table(summary_rows(result.summary), "summary_full", expand_all)
        st.markdown(
            '<div class="eeg-eyebrow">QUALITY SIGNALS · 18 项指标</div>',
            unsafe_allow_html=True,
        )
        st.markdown(_quality_summary_html(metric_rows), unsafe_allow_html=True)
        st.subheader("质量评级")
        _show_table(metric_rows, "metrics_full", expand_all)
        st.caption("以上为全部体检字段与 18 项质量指标，无隐藏行；不输出单一总分。")

    with tabs[1]:
        if view.step_sections:
            st.subheader("每一步结果")
            for section in view.step_sections:
                record = records_by_step.get(section.step_id)
                with st.expander(
                    f"{section.step_id} {section.name}（{section.status}）",
                    expanded=False,
                ):
                    if section.reason:
                        st.write(section.reason)
                    if record is not None:
                        _render_record_tables(record, expand_all)
                    for index, figure in enumerate(section.figures):
                        _render_figure(figure)
                    if any(
                        figure.get("kind") == "comparison"
                        for figure in section.figures
                    ):
                        _render_interactive_viewer(
                            result, section.step_id, input_path, config
                        )
                    if not section.figures and section.status == "ok":
                        st.caption("该步骤无前后对比图。")
        if view.log_rows:
            st.subheader("执行步骤")
            _show_table(
                [
                    {
                        "步骤": row["step_id"],
                        "名称": row["name"],
                        "参数": _pairs_text(display_pairs(row["params"], row["step_id"])),
                        "执行前指标": _pairs_text(display_pairs(
                            row.get("metrics_before"), row["step_id"]
                        )),
                        "执行后指标": _pairs_text(display_pairs(
                            row.get("metrics_after"), row["step_id"]
                        )),
                        "理由": row["reason"],
                    }
                    for row in view.log_rows
                ],
                "execution_log_full", expand_all,
            )
            st.caption("参数与指标明细见上方每一步结果；本表为 S01–S17 审计索引。")
        if not view.step_sections and not view.log_rows:
            st.info("两个显示开关均已关闭；审计记录仍在报告中保留。")

    with tabs[2]:
        _render_spectrum_tab(result, expand_all)

    with tabs[3]:
        _render_erp_tab(result, config, expand_all)

    with tabs[4]:
        _render_interpretation_tab(interpret_items, interpret_error, expand_all)

    with tabs[5]:
        st.subheader("导出")
        st.caption("两个文件均由本次运行结果生成；HTML 自包含，可直接打印或另存为 PDF。")
        for error in export_errors:
            st.error(error)
        if report_bundle is not None:
            html_path = write_report(report_bundle, _workdir() / "report.html")
            export_columns = st.columns(2)
            with export_columns[0]:
                st.markdown(
                    '<div class="eeg-export-note"><strong>HTML 报告</strong><br>'
                    "单文件分发，保留全部章节、图片与本地灯箱；可从顶部按钮打印/另存为 PDF。</div>",
                    unsafe_allow_html=True,
                )
                st.download_button(
                    "下载 HTML 报告", html_path.read_bytes(),
                    file_name="eeg_report.html", mime="text/html",
                    width="stretch", type="primary",
                )
            with export_columns[1]:
                if repro_bundle is not None:
                    st.markdown(
                        '<div class="eeg-export-note"><strong>复现包 (.zip)</strong><br>'
                        "配置、环境、哈希、获取脚本与复现脚本。</div>",
                        unsafe_allow_html=True,
                    )
                    st.download_button(
                        "下载复现包 (.zip)", repro_bundle.path.read_bytes(),
                        file_name="repro_bundle.zip", mime="application/zip",
                        width="stretch",
                    )
                else:
                    st.markdown(
                        '<div class="eeg-export-note">复现包未生成，'
                        "请查看上方错误提示。</div>",
                        unsafe_allow_html=True,
                    )
            st.caption(
                "如需 PDF，打开 HTML 报告后点击顶部「打印 / 另存为 PDF」按钮，"
                "或在浏览器中按 Ctrl+P 选择另存为 PDF。"
            )


main()