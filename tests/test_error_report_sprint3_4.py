# -*- coding: utf-8 -*-
"""
test_error_report_sprint3_4.py
------------------------------
Bộ kiểm thử QA độc lập cho Đợt 3 & 4 (sửa lỗi Trang 7 & Trang 8 trong ErrorReporting_3Dec2026.pdf):

1. src/core/theme.py (Mục 13 - Bold Table Headers):
   - CUSTOM_CSS chứa quy tắc in đậm tiêu đề bảng (`font-weight: 700`) cho
     `[data-testid="stDataFrame"] [role="columnheader"]` và `[data-testid="stTable"] th`.
   - Khi khởi động app, `CUSTOM_CSS` được nạp hợp lệ không lỗi.
2. Bước 1 sau khi nạp `FPT` / `VNM` (Audit Trail `bctc_data_editor`):
   - `st.data_editor(..., key="bctc_data_editor")` hiển thị đủ 12 dòng (`len == 12`) không lỗi.
   - Tham số `height=468` được truyền đúng khi gọi `st.data_editor`.
   - Cột `Số Áp Dụng (tỷ VNĐ)` và `Lý Do Điều Chỉnh (Remark)` vẫn cho phép chỉnh sửa và lưu vết bình thường vào CSDL cô lập.
3. Bước 2.1 sau khi nạp `FPT` và `SME_WOOD` (Bảng Diễn biến CCC 3 năm):
   - `ccc_trend_df` hiển thị trên `at.dataframe` có đủ 5 dòng chỉ tiêu (`DSO`, `DSI`, `DPO`, `CCC`, `WCTR`).
   - Cột `"Diễn Biến (22→24)"` cấu hình `LineChartColumn` và mỗi dòng chứa đủ 3 điểm `[2022, 2023, 2024]`.
   - Cột `"Biến Động 22→24"` chứa mũi tên `▲` / `▼` / `▬` phản ánh đúng chiều biến động, kể cả trường hợp biên đi ngang `▬`.
"""

from __future__ import annotations

import copy
import json
import os

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.core.financial_analytics import compute_dynamic_appraisal_metrics
from src.core.theme import CUSTOM_CSS

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STREAMLIT_APP_PATH = os.path.join(ROOT_DIR, "streamlit_app.py")

STEP_1 = "1. Nạp BCTC & Hồ Sơ"
STEP_2 = "2. Rà Soát Tài Chính & CCC"


def _load_sample_from_step1(at: AppTest, ticker: str) -> None:
    """Chuyển về Bước 1 (nếu cần), chọn mã mẫu và bấm nút Nạp hồ sơ mẫu."""
    if at.session_state["workflow_stepper_control"] != STEP_1:
        at.segmented_control(key="workflow_stepper_control").set_value(STEP_1).run()
        assert not at.exception, f"Lỗi khi chuyển về Bước 1: {at.exception}"

    picker = at.selectbox(key="step1_sample_picker")
    picker.set_value(ticker).run()
    assert not at.exception, f"Lỗi khi chọn mã {ticker}: {at.exception}"

    load_btn = next((b for b in at.button if f"Nạp hồ sơ mẫu {ticker}" in (b.label or "")), None)
    assert load_btn is not None, f"Không tìm thấy nút nạp hồ sơ mẫu {ticker}"
    load_btn.click().run()
    assert not at.exception, f"Lỗi khi nạp hồ sơ mẫu {ticker}: {at.exception}"


# =========================================================================
# 1. CSS THEME: BOLD TABLE HEADERS
# =========================================================================


def test_theme_css_contains_bold_table_headers():
    """Kiểm tra CUSTOM_CSS trong theme.py chứa quy tắc in đậm tiêu đề bảng (font-weight: 700)."""
    assert "<style>" in CUSTOM_CSS and "</style>" in CUSTOM_CSS
    assert "font-weight: 700" in CUSTOM_CSS
    assert '[data-testid="stDataFrame"] [role="columnheader"]' in CUSTOM_CSS
    assert '[data-testid="stTable"] th' in CUSTOM_CSS


@pytest.mark.slow
def test_app_boot_injects_bold_table_header_css(isolated_cloud_db):
    """Ứng dụng khởi động tiêm đầy đủ CUSTOM_CSS có quy tắc font-weight: 700 cho bảng."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception, f"Lỗi khi khởi động app: {at.exception}"
    all_md = "\n".join(m.value for m in at.markdown)
    assert "font-weight: 700 !important;" in all_md
    assert '[data-testid="stDataFrame"] [role="columnheader"]' in all_md


# =========================================================================
# 2. BƯỚC 1: BẢNG AUDIT TRAIL `bctc_data_editor` (12 DÒNG, HEIGHT=468, LƯU VẾT)
# =========================================================================


@pytest.mark.slow
@pytest.mark.parametrize("ticker", ["FPT", "VNM"])
def test_step1_bctc_data_editor_12_rows_height_468_and_audit_trail_save(
    isolated_cloud_db,
    monkeypatch,
    ticker,
):
    """
    Bước 1 sau khi nạp FPT / VNM:
    - `bctc_data_editor` hiển thị đủ 12 dòng (`len == 12`) không lỗi.
    - `st.data_editor` được gọi với `height=468`.
    - Cột `Số Áp Dụng (tỷ VNĐ)` và `Lý Do Điều Chỉnh (Remark)` không bị khóa và lưu vết bình thường.
    """
    db_cloud, _ = isolated_cloud_db
    editor_calls = []
    orig_data_editor = st.data_editor

    def _spy_data_editor(*args, **kwargs):
        editor_calls.append(
            {
                "key": kwargs.get("key"),
                "height": kwargs.get("height"),
                "disabled": kwargs.get("disabled"),
                "hide_index": kwargs.get("hide_index"),
                "column_config": kwargs.get("column_config"),
            }
        )
        return orig_data_editor(*args, **kwargs)

    monkeypatch.setattr(st, "data_editor", _spy_data_editor)

    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    _load_sample_from_step1(at, ticker)

    # Quay về Bước 1 để render bảng Audit Trail
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_1).run()
    assert not at.exception, f"{ticker}: Lỗi khi mở lại Bước 1: {at.exception}"

    # 1. Kiểm tra spy st.data_editor nhận đúng key & height=468
    bctc_calls = [c for c in editor_calls if c["key"] == "bctc_data_editor"]
    assert bctc_calls, f"{ticker}: Không thấy lệnh gọi st.data_editor(key='bctc_data_editor')"
    last_call = bctc_calls[-1]
    assert last_call["height"] == 468, f"{ticker}: Mong đợi height=468, thực tế={last_call['height']}"
    assert "Số Áp Dụng (tỷ VNĐ)" not in (last_call["disabled"] or [])
    assert "Lý Do Điều Chỉnh (Remark)" not in (last_call["disabled"] or [])

    # 2. Kiểm tra phần tử bctc_data_editor trong at.dataframe có đủ 12 dòng và đủ cột
    editor_el = next((df for df in at.dataframe if df.key == "bctc_data_editor"), None)
    assert editor_el is not None, f"{ticker}: Không tìm thấy phần tử bctc_data_editor trong at.dataframe"
    editor_df = editor_el.value
    assert len(editor_df) == 12, f"{ticker}: Bảng Audit Trail phải có 12 dòng, thực tế={len(editor_df)}"

    expected_cols = [
        "Mã Số",
        "Khoản Mục Kế Toán",
        "Số Gốc OCR (tỷ VNĐ)",
        "Số Áp Dụng (tỷ VNĐ)",
        "Chênh Lệch (tỷ VNĐ)",
        "Nguồn Gốc",
        "Lý Do Điều Chỉnh (Remark)",
    ]
    assert list(editor_df.columns) == expected_cols

    # Kiểm tra cấu hình cột cho phép sửa `Số Áp Dụng (tỷ VNĐ)` và `Lý Do Điều Chỉnh (Remark)`
    col_cfg_proto = json.loads(editor_el.proto.columns)
    assert col_cfg_proto["Số Áp Dụng (tỷ VNĐ)"].get("disabled", False) is False
    assert col_cfg_proto["Lý Do Điều Chỉnh (Remark)"].get("disabled", False) is False
    assert col_cfg_proto["Mã Số"].get("disabled") is True
    assert col_cfg_proto["Số Gốc OCR (tỷ VNĐ)"].get("disabled") is True

    # 3. Kiểm tra lưu vết thay đổi Số Áp Dụng & Lý Do Điều Chỉnh (Remark) vào CSDL cô lập
    updated_rows = copy.deepcopy(at.session_state["bctc_override_data"])
    target_row = next(r for r in updated_rows if r["Mã Số"] == "140")
    new_inv_val = float(target_row["Số Gốc OCR (tỷ VNĐ)"]) + 123.5
    new_remark = f"QA Đợt 3-4 kiểm tra lưu vết {ticker}"
    target_row["Số Áp Dụng (tỷ VNĐ)"] = new_inv_val
    target_row["Lý Do Điều Chỉnh (Remark)"] = new_remark
    at.session_state["bctc_override_data"] = updated_rows

    save_btn = next((b for b in at.button if "Lưu Vết" in (b.label or "")), None)
    assert save_btn is not None, f"{ticker}: Không tìm thấy nút Lưu Vết ở Bước 1"
    save_btn.click().run()
    assert not at.exception, f"{ticker}: Lỗi khi bấm nút Lưu Vết: {at.exception}"

    # Xác nhận đã lưu xuống SQLite cô lập đầy đủ cả số mới và Remark
    saved_profile = db_cloud.load_company_profile(ticker)
    assert saved_profile is not None, f"{ticker}: Không tải lại được hồ sơ vừa lưu từ SQLite cô lập"
    saved_row_140 = next(r for r in saved_profile["bctc_override_data"] if r["Mã Số"] == "140")
    assert saved_row_140["Số Áp Dụng (tỷ VNĐ)"] == pytest.approx(new_inv_val)
    assert saved_row_140["Lý Do Điều Chỉnh (Remark)"] == new_remark

    # Xác nhận bảng Audit Trail render lại sau rerun hiển thị đúng vết nhập tay & Remark
    refreshed_editor = next((df for df in at.dataframe if df.key == "bctc_data_editor"), None)
    assert refreshed_editor is not None
    refreshed_df = refreshed_editor.value
    assert len(refreshed_df) == 12
    row_140_ui = refreshed_df[refreshed_df["Mã Số"] == "140"].iloc[0]
    assert float(row_140_ui["Số Áp Dụng (tỷ VNĐ)"]) == pytest.approx(new_inv_val)
    assert row_140_ui["Chênh Lệch (tỷ VNĐ)"] == pytest.approx(123.5)
    assert "Nhập tay" in str(row_140_ui["Nguồn Gốc"])
    assert row_140_ui["Lý Do Điều Chỉnh (Remark)"] == new_remark


# =========================================================================
# 3. BƯỚC 2.1: BẢNG DIỄN BIẾN CCC 3 NĂM (`ccc_trend_df` & `LineChartColumn`)
# =========================================================================


@pytest.mark.slow
@pytest.mark.parametrize("ticker", ["FPT", "SME_WOOD"])
def test_step2_1_ccc_trend_df_linechart_and_delta_arrows(isolated_cloud_db, ticker):
    """
    Bước 2.1 sau khi nạp FPT và SME_WOOD:
    - `ccc_trend_df` trên `at.dataframe` có đủ 5 dòng (`DSO`, `DSI`, `DPO`, `CCC`, `WCTR`).
    - Cột `"Diễn Biến (22→24)"` dùng `LineChartColumn` và chứa list 3 điểm `[2022, 2023, 2024]`.
    - Cột `"Biến Động 22→24"` chứa mũi tên `▲` / `▼` / `▬`.
    """
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    _load_sample_from_step1(at, ticker)

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_2).run()
    assert not at.exception, f"{ticker}: Lỗi khi mở Bước 2: {at.exception}"

    trend_el = next(
        (
            df
            for df in at.dataframe
            if {"Khoản Mục Đo Lường", "Diễn Biến (22→24)", "Biến Động 22→24"}.issubset(set(df.value.columns))
        ),
        None,
    )
    assert trend_el is not None, f"{ticker}: Không tìm thấy bảng ccc_trend_df ở Bước 2.1"

    trend_df = trend_el.value
    assert len(trend_df) == 5, f"{ticker}: ccc_trend_df phải có 5 dòng, thực tế={len(trend_df)}"

    # 1. Đủ 5 dòng chỉ tiêu theo đúng thứ tự DSO, DSI, DPO, CCC, WCTR
    expected_codes = ["DSO", "DSI", "DPO", "CCC", "WCTR"]
    labels = list(trend_df["Khoản Mục Đo Lường"])
    for code, label in zip(expected_codes, labels):
        assert code in label, f"{ticker}: Dòng '{label}' thiếu mã chỉ tiêu '{code}'"

    # 2. Cấu hình proto LineChartColumn cho cột "Diễn Biến (22→24)"
    col_cfg = json.loads(trend_el.proto.columns)
    assert "Diễn Biến (22→24)" in col_cfg
    assert col_cfg["Diễn Biến (22→24)"].get("type_config", {}).get("type") == "line_chart"

    # 3. Cột "Diễn Biến (22→24)" chứa đúng 3 điểm [2022, 2023, 2024] khớp engine
    dyn = compute_dynamic_appraisal_metrics(
        at.session_state["bctc_override_data"],
        at.session_state["active_company"],
        at.session_state["qual_criteria_state"],
    )
    tr = dyn["ccc"]["trend"]
    metric_keys = ["dso", "dsi", "dpo", "ccc", "wctr"]

    for idx, m_key in enumerate(metric_keys):
        series = trend_df["Diễn Biến (22→24)"].iloc[idx]
        pts = [float(x) for x in series]
        assert len(pts) == 3, f"{ticker}/{m_key}: Mong đợi 3 điểm 2022-2024, thực tế={pts}"
        expected_pts = [
            float(tr["2022"][m_key]),
            float(tr["2023"][m_key]),
            float(tr["2024"][m_key]),
        ]
        assert pts == pytest.approx(expected_pts), f"{ticker}/{m_key}: Sai lệch điểm sparkline"

    # 4. Cột "Biến Động 22→24" chứa mũi tên ▲ / ▼ / ▬
    arrows = ("▲", "▼", "▬")
    for idx, delta_txt in enumerate(trend_df["Biến Động 22→24"]):
        txt = str(delta_txt)
        assert any(arr in txt for arr in arrows), (
            f"{ticker}: Dòng {idx} cột 'Biến Động 22→24' thiếu mũi tên xu hướng: '{txt}'"
        )


@pytest.mark.slow
def test_step2_1_ccc_trend_flat_delta_shows_horizontal_marker(isolated_cloud_db):
    """Kiểm tra trường hợp biên: khi chỉ tiêu 2022 == 2024 (vd DSO = 0) thì hiển thị ký hiệu đi ngang `▬`."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    _load_sample_from_step1(at, "FPT")

    # Đặt Phải thu ngắn hạn (Mã 130) = 0 -> DSO 2022, 2023, 2024 đều = 0.0 -> delta = 0.0
    zero_ar_rows = copy.deepcopy(at.session_state["bctc_override_data"])
    for row in zero_ar_rows:
        if row["Mã Số"] == "130":
            row["Số Áp Dụng (tỷ VNĐ)"] = 0.0
    at.session_state["bctc_override_data"] = zero_ar_rows

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_2).run()
    assert not at.exception, f"Lỗi khi mở Bước 2 với AR=0: {at.exception}"

    trend_el = next(
        (df for df in at.dataframe if "Diễn Biến (22→24)" in df.value.columns),
        None,
    )
    assert trend_el is not None
    trend_df = trend_el.value
    dso_row = trend_df[trend_df["Khoản Mục Đo Lường"].str.contains("DSO")].iloc[0]
    assert [float(x) for x in dso_row["Diễn Biến (22→24)"]] == pytest.approx([0.0, 0.0, 0.0])
    assert "▬" in str(dso_row["Biến Động 22→24"])
