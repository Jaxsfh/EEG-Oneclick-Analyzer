"""Streamlit 界面入口（FR-06）。

启动：.venv/Scripts/python.exe -m streamlit run src/ui/app.py
上传 → 一键分析 → 体检概览/质量评级 → 步骤结果/执行日志（可关闭）→ 报告与复现包。
"""

from __future__ import annotations

import math
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import streamlit as st

from core.config import load_config
from core.figures import select_channel_indices
from core.pipeline import run_pipeline
from export.report import (
    ReportError,
    build_report,
    display_pairs,
    export_pdf,
    metric_table_rows,
    summary_rows,
    write_report,
)
from export.repro import build_bundle
from interpret.engine import interpret
from preprocess.filters import ParamError
from reading.loader import InputError, eeg_data, eeg_names
from ui.view import (
    UPLOAD_TYPES,
    apply_param_overrides,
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


def _render_figure(figure: dict, key: str) -> None:
    path = Path(str(figure.get("path", "")))
    caption = figure.get("caption", "")
    if not path.is_file():
        st.caption(f"图片不可用：{caption}")
        return
    st.image(str(path), caption=caption, width="stretch")
    with st.expander("高清原图预览与下载"):
        st.image(str(path), caption=caption, width="stretch")
        st.download_button(
            "下载高清 PNG",
            data=path.read_bytes(),
            file_name=f"{path.stem}.png",
            mime="image/png",
            key=f"download_{key}",
            width="stretch",
        )


def _interactive_trace_figure(
    raw, step_id: str, start: float, duration: float,
    page: int, all_channels: bool,
):
    import matplotlib.pyplot as plt

    names = eeg_names(raw)
    data = eeg_data(raw)
    if not names or data.size == 0:
        return None
    total = float(raw.times[-1] - raw.times[0]) if len(raw.times) else 0.0
    start = max(0.0, min(float(start), total))
    end = min(total, start + max(0.1, float(duration)))
    times = np.asarray(raw.times)
    indices = np.where((times >= start) & (times <= end))[0]
    if indices.size == 0:
        indices = np.arange(min(data.shape[1], len(times)))
    step = max(1, indices.size // 2000)
    indices = indices[::step]
    if all_channels:
        selected = list(range(len(names)))
    else:
        selected = list(range(page * 16, min((page + 1) * 16, len(names))))
    if not selected:
        return None
    selected_data = data[selected][:, indices]
    offsets = np.arange(len(selected), dtype=float) * 2.0
    scale = max(float(np.abs(selected_data).max()), 1e-12)
    figure, axis = plt.subplots(
        figsize=(11, max(3.0, 0.5 * len(selected))),
        constrained_layout=True,
    )
    for row in range(len(selected)):
        axis.plot(
            times[indices], selected_data[row] / scale + offsets[row],
            linewidth=0.5, color="#315d91",
        )
    axis.set_yticks(offsets)
    axis.set_yticklabels([names[index] for index in selected], fontsize=7)
    axis.set_xlabel("time (s)")
    axis.set_title(
        f"全通道交互查看（当前处理后 Raw）：{step_id}，"
        f"{len(selected)}/{len(names)} 通道，{start:.1f}–{end:.1f} s",
        fontsize=9,
    )
    axis.legend(["当前处理后 Raw"], loc="upper right", fontsize=8)
    return figure


def _render_interactive_viewer(result, step_id: str) -> None:
    raw = getattr(result, "processed_raw", None)
    if raw is None or not hasattr(raw, "times"):
        return
    with st.expander("查看全部通道 / 指定时间段"):
        enabled = st.checkbox(
            "启用交互绘图", value=False, key=f"interactive_enabled_{step_id}"
        )
        if not enabled:
            st.caption("按需启用；默认不绘制，不影响一键分析耗时。")
            return
        total = float(raw.times[-1] - raw.times[0]) if len(raw.times) else 0.0
        columns = st.columns(2)
        start = columns[0].number_input(
            "起点 (s)", min_value=0.0, max_value=max(total, 0.1),
            value=0.0, step=0.5, key=f"interactive_start_{step_id}",
        )
        duration = columns[1].number_input(
            "时长 (s)", min_value=0.5, max_value=max(total, 0.5),
            value=min(10.0, max(total, 0.5)), step=0.5,
            key=f"interactive_duration_{step_id}",
        )
        names = eeg_names(raw)
        all_channels = st.checkbox(
            "展开全部通道", value=False, key=f"interactive_all_{step_id}"
        )
        pages = max(1, math.ceil(len(names) / 16)) if names else 1
        page = 0
        if not all_channels:
            page = st.selectbox(
                "通道分页（每页 16 通道）",
                options=list(range(1, pages + 1)),
                key=f"interactive_page_{step_id}",
            ) - 1
        figure = _interactive_trace_figure(
            raw, step_id, start, duration, page, all_channels
        )
        if figure is not None:
            st.pyplot(figure, clear_figure=True)
        st.caption(
            "交互图基于当前处理后 Raw；静态步骤图保留该步骤滤波/重参考前后的均匀抽样短窗。"
        )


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
    _show_table(interpretation_rows(items), "interpretation_rules", expand)
    limitations = limitation_rows(items)
    st.subheader("局限性")
    _show_table(limitations, "interpretation_limitations", expand)


def main() -> None:
    st.title("EEG 一键分析助手")
    st.caption("上传 EDF/SET → 一键分析 → 质量评级 → 导出报告与复现包。不用于临床判断。")

    mode_label = st.radio("模式", ["初学者", "专家"], horizontal=True)
    mode = "expert" if mode_label == "专家" else "novice"
    show_steps = st.toggle("显示每一步结果", value=True)
    show_log = st.toggle("显示执行步骤", value=True)

    uploaded = st.file_uploader(
        "上传脑电文件（可多选配套文件）",
        type=list(UPLOAD_TYPES),
        accept_multiple_files=True,
    )
    st.caption(
        "多文件规则：.set 需同时选择同名 .fdt；BrainVision 需同时选择 "
        ".vhdr + .eeg（可选 .vmrk）；单传 .eeg/.fdt/.vmrk 会提示补传。"
    )
    companion = st.file_uploader(
        "补充配套文件（可选，可多选）",
        type=list(UPLOAD_TYPES),
        accept_multiple_files=True,
    )

    config = st.session_state.get("config") or load_config()

    if mode == "expert":
        controls = build_param_controls(config, mode)
        overrides: dict[str, object] = {}
        group_names = list(dict.fromkeys(control["group"] for control in controls))
        for group_name in group_names:
            with st.expander(group_name, expanded=False):
                for control in controls:
                    if control["group"] == group_name:
                        overrides[control["key"]] = _render_control(control)
        if st.button("应用参数并重跑"):
            try:
                new_config = apply_param_overrides(config, overrides)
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

    if st.button("一键分析", type="primary"):
        files = _uploaded_files(uploaded, companion)
        if not files:
            st.warning("请先上传脑电文件及必要的配套文件。")
        else:
            try:
                directory = _workdir()
                paths = _save_uploads(files, directory)
                path = select_upload_entry(paths)
                st.session_state["input_path"] = str(path)
                st.session_state["config"] = config
                st.session_state["result"] = _run_with_status(path, config)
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
        _show_table(summary_rows(result.summary), "summary_full", expand_all)
        st.subheader("质量评级")
        _show_table(
            metric_table_rows(result.analysis["metrics"]["table"]),
            "metrics_full", expand_all,
        )
        st.caption("以上为全部体检字段与 18 项质量指标，无隐藏行。")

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
                        _render_figure(figure, f"{section.step_id}_{index}")
                    if any(
                        figure.get("kind") == "comparison"
                        for figure in section.figures
                    ):
                        _render_interactive_viewer(result, section.step_id)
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
        for error in export_errors:
            st.error(error)
        if report_bundle is not None:
            html_path = write_report(report_bundle, _workdir() / "report.html")
            st.download_button(
                "下载 HTML 报告", html_path.read_bytes(),
                file_name="eeg_report.html", mime="text/html",
                width="stretch",
            )
            try:
                pdf_path = export_pdf(report_bundle.html, _workdir() / "report.pdf")
                st.download_button(
                    "下载 PDF 报告", pdf_path.read_bytes(),
                    file_name="eeg_report.pdf", mime="application/pdf",
                    width="stretch",
                )
            except ReportError as exc:
                st.info(str(exc))
            except Exception as exc:
                _show_error(exc)
        if repro_bundle is not None:
            st.download_button(
                "下载复现包", repro_bundle.path.read_bytes(),
                file_name="repro_bundle.zip", mime="application/zip",
                width="stretch",
            )


main()