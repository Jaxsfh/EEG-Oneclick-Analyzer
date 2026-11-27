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


def _show_error(exc: Exception) -> None:
    st.error(str(exc))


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
        with st.expander("专家参数（修改后重跑）", expanded=False):
            overrides: dict[str, object] = {}
            for control in build_param_controls(config, mode):
                if control["kind"] == "int":
                    overrides[control["key"]] = st.number_input(
                        control["label"], value=int(control["value"]), step=1, key=f"param_{control['key']}"
                    )
                else:
                    overrides[control["key"]] = st.number_input(
                        control["label"], value=float(control["value"]), step=0.1, key=f"param_{control['key']}"
                    )
            if st.button("应用参数并重跑"):
                try:
                    config = apply_param_overrides(config, overrides)
                    st.session_state["config"] = config
                    if "input_path" in st.session_state:
                        st.session_state["result"] = _run(Path(st.session_state["input_path"]), config)
                        st.success("已按新参数重跑。")
                    else:
                        st.info("参数已保存；上传文件后可一键分析。")
                except KeyError as exc:
                    _show_error(exc)
                except ParamError as exc:
                    _show_error(exc)
                except InputError as exc:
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
                st.session_state["result"] = _run(path, config)
            except (InputError, ParamError) as exc:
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

    st.subheader("导出")
    try:
        bundle = build_report(result, config)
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
        zip_path = build_bundle(
            result, st.session_state["input_path"], _workdir() / "repro_bundle.zip"
        )
        st.download_button(
            "下载复现包", zip_path.read_bytes(),
            file_name="repro_bundle.zip", mime="application/zip",
        )
    except Exception as exc:  # 复现包失败需可读提示，不抛出 traceback
        _show_error(exc)


main()