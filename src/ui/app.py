"""Streamlit 界面入口（FR-06）。

启动：.venv/Scripts/python.exe -m streamlit run src/ui/app.py
上传 → 一键分析 → 体检概览/质量评级 → 步骤结果/执行日志（可关闭）→ 报告与复现包。
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from core.config import load_config
from core.pipeline import run_pipeline
from export.report import ReportError, build_report, export_pdf, write_report
from export.repro import build_bundle
from interpret.engine import interpret
from preprocess.filters import ParamError
from reading.loader import InputError
from ui.view import apply_param_overrides, build_param_controls, build_view

st.set_page_config(page_title="EEG 一键分析助手", layout="wide")


def _workdir() -> Path:
    if "workdir" not in st.session_state:
        st.session_state["workdir"] = tempfile.mkdtemp(prefix="eeg_ui_")
    return Path(st.session_state["workdir"])


def _save_upload(uploaded, directory: Path) -> Path:
    path = directory / uploaded.name
    path.write_bytes(uploaded.getvalue())
    return path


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


def main() -> None:
    st.title("EEG 一键分析助手")
    st.caption("上传 EDF/SET → 一键分析 → 质量评级 → 导出报告与复现包。不用于临床判断。")

    mode_label = st.radio("模式", ["初学者", "专家"], horizontal=True)
    mode = "expert" if mode_label == "专家" else "novice"
    show_steps = st.toggle("显示每一步结果", value=True)
    show_log = st.toggle("显示执行步骤", value=True)

    uploaded = st.file_uploader("上传脑电文件（.edf / .set）", type=["edf", "set"])
    companion = st.file_uploader("SET 配套 .fdt（仅 .set 需要）", type=["fdt"])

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
        if uploaded is None:
            st.warning("请先上传 EDF 或 SET 文件。")
        else:
            try:
                directory = _workdir()
                path = _save_upload(uploaded, directory)
                if companion is not None:
                    _save_upload(companion, directory)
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
    view = build_view(result, show_steps, show_log, mode, config)

    st.subheader("体检概览")
    st.dataframe(
        [{"项目": key, "值": str(value)} for key, value in result.summary.items()],
        use_container_width=True,
    )

    st.subheader("质量评级")
    st.dataframe(
        [
            {
                "指标": row["metric_id"],
                "名称": row["name"],
                "取值": str(row["value"]),
                "单位": row["unit"],
                "阈值": str(row["thresholds"]),
                "评级": row["rating"],
                "校准": row["calibration_note"],
                "说明": row["unavailable_reason"] or "",
            }
            for row in result.analysis["metrics"]["table"]
        ],
        use_container_width=True,
    )

    if view.step_sections:
        st.subheader("每一步结果")
        for section in view.step_sections:
            with st.expander(f"{section.step_id} {section.name}（{section.status}）"):
                if section.reason:
                    st.write(section.reason)
                for figure in section.figures:
                    st.image(figure["path"], caption=figure.get("caption", ""))
                if not section.figures and section.status == "ok":
                    st.caption("该步骤无前后对比图。")

    if view.log_rows:
        st.subheader("执行步骤")
        st.dataframe(
            [
                {
                    "步骤": row["step_id"],
                    "名称": row["name"],
                    "参数": str(row["params"]),
                    "理由": row["reason"],
                }
                for row in view.log_rows
            ],
            use_container_width=True,
        )

    st.subheader("规则化解读")
    try:
        for item in interpret(result, config):
            text = f"{item.rule_id}：{item.text}"
            if item.is_refusal:
                st.warning(text)
            else:
                st.write(text)
    except Exception as exc:  # 预览失败不泄露 traceback
        _show_error(exc)

    st.subheader("导出")
    report_bundle = None
    try:
        bundle = build_report(result, config)
        report_bundle = bundle
        html_path = write_report(bundle, _workdir() / "report.html")
        st.download_button(
            "下载 HTML 报告", html_path.read_bytes(),
            file_name="eeg_report.html", mime="text/html",
        )
        try:
            pdf_path = export_pdf(bundle.html, _workdir() / "report.pdf")
            st.download_button(
                "下载 PDF 报告", pdf_path.read_bytes(),
                file_name="eeg_report.pdf", mime="application/pdf",
            )
        except ReportError as exc:
            st.info(str(exc))
    except ReportError as exc:
        _show_error(exc)

    try:
        zip_bundle = build_bundle(
            result, st.session_state["input_path"], _workdir() / "repro_bundle.zip",
            records=report_bundle.records if report_bundle is not None else None,
        )
        st.download_button(
            "下载复现包", zip_bundle.path.read_bytes(),
            file_name="repro_bundle.zip", mime="application/zip",
        )
    except Exception as exc:  # 复现包失败需可读提示，不抛出 traceback
        _show_error(exc)


main()