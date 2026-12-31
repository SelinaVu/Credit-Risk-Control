# -*- coding: utf-8 -*-
"""
test_error_report_31dec2026.py
------------------------------
Bộ kiểm thử hồi quy & bất biến liên bước (Cross-Step Invariant Tests) cho toàn bộ 8 slides
trong báo cáo lỗi ErrorReporting_31Dec2026.pptx:

- Slide 1:
  (a) Chuẩn hóa Mã số BCTC theo Thông tư 200 (270 Tổng TS, 320 Vay ngắn hạn, 10 DT thuần, 11 Giá vốn, 22 CP tài chính).
  (b) Hỗ trợ nhập số âm kế toán trong ngoặc đơn `(6.9)` hoặc `(6,9)` tương đương `-6.9`.
  (c) Cô lập tuyệt đối dữ liệu từng năm: sửa dòng OCF của năm 2020 thành `-6.0` không làm năm 2021 (`-5.8`) bị ghi đè.
- Slide 2: Sau khi sửa số & xác nhận lý do + lưu (hoặc bấm nút 1-click), tự động chuyển sang Tab 6. Tổng Quan & Kết Luận.
- Slide 3: Tab 2.5 Đối chiếu thuế & ngân hàng hiện trung thực `"⚪ Chưa đối chiếu"` khi chưa tải chứng từ.
- Slide 4: Tab 3.4 BCTC gốc hiển thị đầy đủ tất cả các năm đã nạp (VD 2021-2025) và đúng mã số Thông tư 200 (270, 320, 330, 10, 11, 22, 25+26).
- Slide 5: Đổi niên độ thẩm định ở Bước 1 (`selected_bctc_year`) làm thay đổi thực tế kết quả tính toán từ Bước 2 -> Bước 6.
- Slide 6: Bất biến số đếm EWS giữa Bước 3 và Bước 6 (Hồ sơ Gỗ: 5 Đỏ / 3 Vàng / 2 an toàn; Hồ sơ FPT: 0 Đỏ / 1 Vàng / 9 an toàn).
- Slide 7 & Slide 8: Bất biến Xếp hạng Hybrid, Trần LTV (Hồ sơ Gỗ: 45% ở cả Bước 4, 5, 6), Hạn mức TT39 (54.4 tỷ ở cả Bước 5 & Bước 6, không còn 102.8 tỷ) và Cảnh báo vượt nhu cầu vay (60.0 tỷ > 54.4 tỷ).
"""

from __future__ import annotations

import copy
import html
import io
import os

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.core.bctc_extractor import (
    FINTRUST_12_SCHEMA,
    extract_bctc_from_uploaded_files,
    normalize_bctc_rows_schema,
    parse_accounting_billion_input,
)
from src.core.financial_analytics import (
    compute_dynamic_appraisal_metrics,
    compute_hybrid_rating_and_ltv,
    compute_tt39_working_capital_limit,
)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STREAMLIT_APP_PATH = os.path.join(ROOT_DIR, "streamlit_app.py")

STEP_1 = "1. Nạp BCTC & Hồ Sơ"
STEP_2 = "2. Rà Soát Tài Chính & CCC"
STEP_3 = "3. Ma Trận Cảnh Báo Sớm EWS"
STEP_4 = "4. Khảo Sát Định Tính 5Cs & Hybrid"
STEP_5 = "5. Nhu Cầu Vay Vốn & Tờ Trình"
STEP_6 = "6. Tổng Quan & Kết Luận"


def _boot_luong_a() -> AppTest:
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception
    return at


def _load_sample(at: AppTest, ticker: str) -> None:
    if at.session_state["workflow_stepper_control"] != STEP_1:
        at.segmented_control(key="workflow_stepper_control").set_value(STEP_1).run()
        assert not at.exception
    at.selectbox(key="step1_sample_picker").set_value(ticker).run()
    assert not at.exception
    btn = next(b for b in at.button if f"Nạp hồ sơ mẫu {ticker}" in (b.label or ""))
    btn.click().run()
    assert not at.exception


def test_slide1_tt200_codes_parenthesized_negative_parser_and_legacy_upgrade():
    """Slide 1a & 1b: Bộ mã chuẩn Thông tư 200 (270, 320, 10, 11, 22) và parser số âm trong ngoặc `(6.9)`."""
    codes = [c for c, _ in FINTRUST_12_SCHEMA]
    assert codes == ["110", "130", "140", "270", "310", "320", "400", "10", "11", "22", "60", "OCF"]
    for bad_legacy in ("200", "311", "511", "632", "635"):
        assert bad_legacy not in codes

    # Kiểm tra parser ngoặc đơn kế toán
    assert parse_accounting_billion_input("(6.9)") == (pytest.approx(-6.9), True)
    assert parse_accounting_billion_input("(6,9)") == (pytest.approx(-6.9), True)
    assert parse_accounting_billion_input(" ( 1,234.5 ) ") == (pytest.approx(-1234.5), True)
    assert parse_accounting_billion_input("-6.9") == (pytest.approx(-6.9), True)
    assert parse_accounting_billion_input("abc_invalid", default=2.3) == (pytest.approx(2.3), False)

    # Kiểm tra tự nâng cấp hồ sơ cũ (mã 200/311/511/632/635) lên mã chuẩn Thông tư 200
    legacy_rows = [
        {"Mã Số": "200", "Khoản Mục Kế Toán": "Tổng Tài sản", "Số Gốc OCR (tỷ VNĐ)": 120.0, "Số Áp Dụng (tỷ VNĐ)": 120.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "311", "Khoản Mục Kế Toán": "Vay và nợ thuê tài chính ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 30.0, "Số Áp Dụng (tỷ VNĐ)": 30.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "511", "Khoản Mục Kế Toán": "Doanh thu thuần bán hàng & CCDV", "Số Gốc OCR (tỷ VNĐ)": 180.0, "Số Áp Dụng (tỷ VNĐ)": 180.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "632", "Khoản Mục Kế Toán": "Giá vốn hàng bán", "Số Gốc OCR (tỷ VNĐ)": 140.0, "Số Áp Dụng (tỷ VNĐ)": 140.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "635", "Khoản Mục Kế Toán": "Chi phí tài chính (Lãi vay)", "Số Gốc OCR (tỷ VNĐ)": 3.5, "Số Áp Dụng (tỷ VNĐ)": 3.5, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "OCF", "Khoản Mục Kế Toán": "Lưu chuyển tiền thuần từ HĐKD", "Số Gốc OCR (tỷ VNĐ)": "(6.9)", "Số Áp Dụng (tỷ VNĐ)": "(6.9)", "Lý Do Điều Chỉnh (Remark)": ""},
    ]
    upgraded = normalize_bctc_rows_schema(legacy_rows)
    up_codes = [r["Mã Số"] for r in upgraded]
    assert up_codes == ["110", "130", "140", "270", "310", "320", "400", "10", "11", "22", "60", "OCF"]
    dyn = compute_dynamic_appraisal_metrics(upgraded)
    assert dyn["raw_bil"]["ta"] == pytest.approx(120.0)
    assert dyn["raw_bil"]["st_debt"] == pytest.approx(30.0)
    assert dyn["raw_bil"]["sales"] == pytest.approx(180.0)
    assert dyn["raw_bil"]["cogs"] == pytest.approx(140.0)
    assert dyn["raw_bil"]["interest"] == pytest.approx(3.5)
    assert dyn["raw_bil"]["ocf"] == pytest.approx(-6.9)


def test_slide1c_and_slide2_multiyear_ocf_isolation_and_auto_jump_to_step6(isolated_cloud_db):
    """
    Slide 1c & Slide 2:
    - Sửa OCF năm 2020 thành -6.0 KHÔNG làm OCF năm 2021 (-5.8) bị đổi thành -6.0.
    - Thêm năm mới tạo bảng 0.0 sạch (không nhân bản số liệu năm 2024).
    - Sau khi sửa số, xác nhận lý do & lưu -> tự động chuyển sang Tab 6. Tổng Quan & Kết Luận.
    """
    db_cloud, _ = isolated_cloud_db
    at = _boot_luong_a()
    _load_sample(at, "SME_MECH")

    # Thiết lập hồ sơ có 2 năm 2020 và 2021 với số liệu OCF khác nhau (2020 gốc 2.3, 2021 gốc -5.8)
    base_2020 = copy.deepcopy(at.session_state["bctc_override_data"])
    base_2021 = copy.deepcopy(at.session_state["bctc_override_data"])
    for r in base_2020:
        if r["Mã Số"] == "OCF":
            r["Số Gốc OCR (tỷ VNĐ)"] = 2.3
            r["Số Áp Dụng (tỷ VNĐ)"] = -6.0
            r["Lý Do Điều Chỉnh (Remark)"] = ""
    for r in base_2021:
        if r["Mã Số"] == "270":
            r["Số Gốc OCR (tỷ VNĐ)"] = 160.0
            r["Số Áp Dụng (tỷ VNĐ)"] = 160.0
        if r["Mã Số"] == "OCF":
            r["Số Gốc OCR (tỷ VNĐ)"] = -5.8
            r["Số Áp Dụng (tỷ VNĐ)"] = -5.8
            r["Lý Do Điều Chỉnh (Remark)"] = ""

    at.session_state["bctc_by_year"] = {"2020": base_2020, "2021": base_2021}
    at.session_state["selected_bctc_year"] = "2020"
    at.run()
    assert not at.exception

    # Điền lý do bắt buộc cho OCF năm 2020 và bấm nút "🚀 Xác nhận, Lưu & Xem Kết Quả Sơ Bộ"
    at.text_input(key="mandatory_rem_2020_OCF").set_value("App trích thiếu ngoặc âm năm 2020").run()
    at.button(key="btn_apply_and_go_overview_2020").click().run()
    assert not at.exception

    # Slide 2: Tự động chuyển thẳng sang Bước 6. Tổng Quan & Kết Luận
    assert at.session_state["workflow_stepper_control"] == STEP_6

    # Slide 1c: Kiểm tra CSDL đã lưu năm 2020 OCF = -6.0 còn năm 2021 OCF vẫn giữ nguyên -5.8!
    saved = db_cloud.load_company_profile("SME_MECH")
    assert saved is not None
    ocf_2020 = next(r["Số Áp Dụng (tỷ VNĐ)"] for r in saved["bctc_by_year"]["2020"] if r["Mã Số"] == "OCF")
    ocf_2021 = next(r["Số Áp Dụng (tỷ VNĐ)"] for r in saved["bctc_by_year"]["2021"] if r["Mã Số"] == "OCF")
    assert ocf_2020 == pytest.approx(-6.0)
    assert ocf_2021 == pytest.approx(-5.8)

    # Quay về Bước 1, chuyển sang năm 2021 -> bảng hiển thị đúng -5.8, không bị dính -6.0 của năm 2020
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_1).run()
    at.selectbox(key="bctc_year_selector").set_value("2021").run()
    assert not at.exception
    editor_df_2021 = next(df.value for df in at.dataframe if df.key == "bctc_data_editor")
    ocf_ui_2021 = float(editor_df_2021[editor_df_2021["Mã Số"] == "OCF"].iloc[0]["Số Áp Dụng (tỷ VNĐ)"])
    assert ocf_ui_2021 == pytest.approx(-5.8)

    # Thêm năm 2022 mới -> phải khởi tạo 0.0 chứ không copy số của năm 2021
    at.selectbox(key="bctc_add_year_picker").set_value("2022").run()
    at.button(key="btn_add_bctc_year").click().run()
    assert not at.exception
    rows_2022 = at.session_state["bctc_by_year"]["2022"]
    assert all(float(r["Số Áp Dụng (tỷ VNĐ)"]) == 0.0 for r in rows_2022)


def test_slide3_tab2_5_tax_and_bank_reconciliation_honest_unverified_default(isolated_cloud_db):
    """Slide 3: Khi chưa tải tờ khai thuế hay thư xác nhận NH, Tab 2.5 phải hiện 'Chưa đối chiếu'."""
    at = _boot_luong_a()
    _load_sample(at, "SME_WOOD")

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_2).run()
    assert not at.exception

    valid_df = next(
        df.value
        for df in at.dataframe
        if "Nội Dung Kiểm Tra" in df.value.columns and "Kết Luận" in df.value.columns
    )
    concl_by_item = dict(zip(valid_df["Nội Dung Kiểm Tra"], valid_df["Kết Luận"]))

    for doc_check_title in (
        "Đối soát Doanh thu BCTC vs Tờ khai Thuế GTGT 4 Quý",
        "Đối chiếu Chi phí Lãi vay vs Tờ khai Quyết toán Thuế TNDN",
        "Kiểm tra số dư Tiền gửi cuối kỳ với Thư xác nhận Ngân hàng",
    ):
        assert "Chưa đối chiếu" in concl_by_item[doc_check_title]
        assert "Khớp hoàn toàn" not in concl_by_item[doc_check_title]
        assert "Xác thực thành công" not in concl_by_item[doc_check_title]

    # Sau khi cán bộ cập nhật dữ liệu chứng từ đã tải -> chuyển sang trạng thái đối chiếu thực tế
    at.session_state["underwriting_inputs"]["tax_bank_docs"] = {
        "vat_uploaded": True,
        "vat_filename": "VAT_4Q.pdf",
        "vat_sales_bil": 215.0,
        "cit_uploaded": True,
        "cit_filename": "CIT_2024.pdf",
        "cit_interest_bil": 7.8,
        "bank_uploaded": True,
        "bank_filename": "Bank_Confirm.pdf",
        "bank_cash_bil": 6.2,
    }
    at.run()
    assert not at.exception
    valid_df_after = next(
        df.value
        for df in at.dataframe
        if "Nội Dung Kiểm Tra" in df.value.columns and "Kết Luận" in df.value.columns
    )
    concl_after = dict(zip(valid_df_after["Nội Dung Kiểm Tra"], valid_df_after["Kết Luận"]))
    assert "Khớp hoàn toàn" in concl_after["Đối soát Doanh thu BCTC vs Tờ khai Thuế GTGT 4 Quý"]
    assert "Khớp hoàn toàn" in concl_after["Đối chiếu Chi phí Lãi vay vs Tờ khai Quyết toán Thuế TNDN"]
    assert "Xác thực thành công" in concl_after["Kiểm tra số dư Tiền gửi cuối kỳ với Thư xác nhận Ngân hàng"]


def test_slide4_and_slide5_multiyear_2021_2025_tab3_4_and_year_switching_changes_results(isolated_cloud_db):
    """
    Slide 4 & Slide 5:
    - Import BCTC 5 năm (2021-2025) -> Tab 3.4 hiển thị đủ 5 cột năm (2021..2025) và mã chuẩn TT200.
    - Thay đổi niên độ ở Bước 1 (VD 2021 vs 2025) làm thay đổi thực sự kết quả ở Bước 2, 3, 4, 6.
    """
    panel_rows = []
    for idx, yr in enumerate((2021, 2022, 2023, 2024, 2025)):
        scale = 1.0 + idx * 0.25
        panel_rows.append(
            {
                "Mã chứng khoán": "MULTI5",
                "Tên doanh nghiệp": "CTCP Kiểm Thử Đa Niên Độ",
                "Ngành": "Sản xuất Công nghiệp",
                "Năm tài chính": yr,
                "Cash_Equivalents [110]": (5.0 + idx * 4.0) * 1e9,
                "Current_Receivables [130]": (60.0 - idx * 5.0) * 1e9,
                "Inventories [140]": (40.0 + idx * 2.0) * 1e9,
                "Total_Assets [270]": (150.0 * scale) * 1e9,
                "Current_Liabilities [310]": (95.0 - idx * 4.0) * 1e9,
                "Short_Term_Borrowings [320]": (60.0 - idx * 5.0) * 1e9,
                "Equity [400]": (50.0 + idx * 35.0) * 1e9,
                "Net_Sales [10]": (140.0 * scale) * 1e9,
                "COGS [11]": (115.0 * scale) * 1e9,
                "Interest_Expense [23]": (6.0 - idx * 0.5) * 1e9,
                "Net_Income [60]": (4.0 + idx * 8.0) * 1e9,
                "OCF [20 LCTT]": (-5.0 + idx * 9.0) * 1e9,
            }
        )
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame(panel_rows).to_excel(writer, sheet_name="Panel5Y", index=False)

    latest_rows, ext_info = extract_bctc_from_uploaded_files([("MULTI5_2021_2025.xlsx", buf.getvalue())], seed_ticker="MULTI5")
    assert sorted(ext_info["bctc_by_year"].keys()) == ["2021", "2022", "2023", "2024", "2025"]

    at = _boot_luong_a()
    at.session_state["profile_loaded"] = True
    at.session_state["active_company"] = {
        "name": "CTCP Kiểm Thử Đa Niên Độ",
        "ticker": "MULTI5",
        "industry": "Sản xuất Công nghiệp",
        "age": 12,
        "quant_score": 80.0,
        "segment": "SME",
    }
    at.session_state["bctc_by_year"] = copy.deepcopy(ext_info["bctc_by_year"])
    at.session_state["bctc_override_data"] = copy.deepcopy(latest_rows)
    at.session_state["selected_bctc_year"] = "2025"

    # Kiểm tra Bước 3.4 hiển thị đủ 5 cột năm (2021 -> 2025) và mã chuẩn Thông tư 200
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_3).run()
    assert not at.exception

    raw_34_df = next(
        df.value for df in at.dataframe if "Chỉ Tiêu BCTC (Đơn vị: Tỷ VNĐ)" in df.value.columns
    )
    col_joined = " | ".join(raw_34_df.columns)
    for yr_expect in ("2021", "2022", "2023", "2024", "2025"):
        assert f"Năm {yr_expect}" in col_joined, f"Thiếu cột Năm {yr_expect} trên bảng 3.4: {raw_34_df.columns}"

    codes_34 = set(raw_34_df["Mã Số"])
    assert {"270", "320", "330", "10", "11", "22", "25+26"}.issubset(codes_34)
    for wrong_code in ("200", "511", "632", "635", "641+642"):
        assert wrong_code not in codes_34

    # Slide 5: So sánh kết quả khi chọn niên độ 2025 vs khi đổi niên độ về 2021
    dyn_2025 = compute_dynamic_appraisal_metrics(
        ext_info["bctc_by_year"]["2025"],
        at.session_state["active_company"],
        at.session_state["qual_criteria_state"],
        bctc_by_year=ext_info["bctc_by_year"],
        selected_year="2025",
    )
    dyn_2021 = compute_dynamic_appraisal_metrics(
        ext_info["bctc_by_year"]["2021"],
        at.session_state["active_company"],
        at.session_state["qual_criteria_state"],
        bctc_by_year=ext_info["bctc_by_year"],
        selected_year="2021",
    )
    assert dyn_2025["eval_year"] == 2025 and dyn_2021["eval_year"] == 2021
    assert dyn_2025["ccc"]["ccc"] != dyn_2021["ccc"]["ccc"]
    assert dyn_2025["ews"]["Altman_Z_Prime"]["score"] != dyn_2021["ews"]["Altman_Z_Prime"]["score"]
    assert dyn_2025["quant_score"] != dyn_2021["quant_score"]

    # Đổi niên độ ngay trên UI Bước 1 từ 2025 sang 2021 rồi sang Bước 6 -> KPI trên Bước 6 đổi sang đúng số năm 2021!
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_1).run()
    at.selectbox(key="bctc_year_selector").set_value("2021").run()
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_6).run()
    assert not at.exception
    md_2021 = html.unescape("\n".join(m.value for m in at.markdown))
    assert f"{dyn_2021['ccc']['ccc']:.1f}" in md_2021
    assert f"{dyn_2021['ews']['Altman_Z_Prime']['score']:.2f}" in md_2021


@pytest.mark.parametrize(
    "ticker,expected_red,expected_yellow,expected_safe",
    [
        ("SME_WOOD", 5, 3, 2),
        ("FPT", 0, 1, 9),
    ],
)
def test_slide6_cross_step_ews_counts_match_exactly_between_step3_and_step6(
    isolated_cloud_db,
    ticker,
    expected_red,
    expected_yellow,
    expected_safe,
):
    """
    Slide 6: Số đếm Đỏ / Vàng / Xanh trên bảng 10 chỉ số EWS ở Bước 3 phải khớp 100%
    với thẻ Cảnh báo EWS & Cảnh báo sớm (EWS) ở Bước 6 cho cả Hồ sơ Gỗ (5/3/2) và FPT (0/1/9).
    """
    at = _boot_luong_a()
    _load_sample(at, ticker)

    # 1. Đếm trực tiếp số chấm 🔴 / 🟡 / 🟢 hiển thị trên bảng Bước 3.1
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_3).run()
    assert not at.exception
    ews_df_s3 = next(df.value for df in at.dataframe if "Đánh Giá Rủi Ro" in df.value.columns and len(df.value) == 10)
    red_s3 = sum(1 for v in ews_df_s3["Đánh Giá Rủi Ro"] if "🔴" in str(v))
    yel_s3 = sum(1 for v in ews_df_s3["Đánh Giá Rủi Ro"] if "🟡" in str(v))
    grn_s3 = sum(1 for v in ews_df_s3["Đánh Giá Rủi Ro"] if "🟢" in str(v))

    assert (red_s3, yel_s3, grn_s3) == (expected_red, expected_yellow, expected_safe)

    # 2. Mở Bước 6 và kiểm tra thẻ tổng hợp khớp 100% với Bước 3
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_6).run()
    assert not at.exception
    md_s6 = html.unescape("\n".join(m.value for m in at.markdown))

    assert f"{red_s3} Đỏ / {yel_s3} Vàng" in md_s6
    assert f"{grn_s3} / 10 an toàn" in md_s6
    if red_s3 >= 3:
        assert f"{red_s3} chỉ báo EWS vượt ngưỡng rủi ro cao" in md_s6


def test_slides7_and_8_cross_step_ltv_ceiling_tt39_limit_and_over_need_warning_on_wood(isolated_cloud_db):
    """
    Slide 7 & Slide 8 trên Hồ sơ Gỗ (SME_WOOD):
    - Trần LTV đồng nhất là 45% (Hạng BB) xuyên suốt Bước 4, Bước 5 và Bước 6 (không còn 60% vs 45%).
    - Nhu cầu vay ngắn hạn tối đa hợp lý theo TT39 đồng nhất là 54.4 tỷ ở cả Bước 5 và thẻ Hạn mức Khối Thẩm định ở Bước 6 (không còn 102.80 tỷ).
    - Khi hạn mức đề xuất (60.0 tỷ) > nhu cầu vay tối đa hợp lý (54.4 tỷ), cả Bước 5 và Bước 6 đều phát cảnh báo vượt nhu cầu.
    """
    at = _boot_luong_a()
    _load_sample(at, "SME_WOOD")

    # Bước 4: Hạng BB & Trần LTV 45%
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_4).run()
    assert not at.exception
    md_s4 = html.unescape("\n".join(m.value for m in at.markdown))
    assert "45%" in md_s4

    # Bước 5: Trần LTV 45%, Nhu cầu vay tối đa hợp lý 54.4 tỷ, Cảnh báo vượt LTV VÀ Cảnh báo vượt nhu cầu vay tối đa
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_5).run()
    assert not at.exception
    md_s5 = html.unescape("\n".join(m.value for m in at.markdown))
    err_s5 = "\n".join(e.value for e in at.error)

    assert "54.4 tỷ VNĐ" in md_s5
    assert "Trần khuyến nghị 45%" in err_s5
    assert "CẢNH BÁO VƯỢT NHU CẦU VAY TỐI ĐA" in err_s5
    assert "+5.6 tỷ VNĐ" in err_s5

    # Bước 6: Trần LTV 45%, Hạn mức Khối Thẩm định = 54.4 tỷ (không còn 102.80 tỷ), Điểm cần chú ý cảnh báo vượt nhu cầu
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_6).run()
    assert not at.exception
    md_s6 = html.unescape("\n".join(m.value for m in at.markdown))

    assert "LTV 45%" in md_s6
    assert "54.4 tỷ" in md_s6
    assert "102.80" not in md_s6 and "102.8" not in md_s6
    assert "vượt Nhu cầu vay ngắn hạn tối đa hợp lý" in md_s6
