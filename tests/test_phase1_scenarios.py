# -*- coding: utf-8 -*-
"""
test_phase1_scenarios.py
------------------------
Kiểm thử QA độc lập & Kịch bản biên cho Giai đoạn 1 (Phase 1) của FinTrust EWS:
1. Tính toán động 100% từ `bctc_override_data` (Bước 1 -> Bước 2, 3, 4, 5 & PDF).
2. Xử lý các đầu vào cực đoan / 0 / âm trong `compute_dynamic_appraisal_metrics` & PDF.
3. Quy tắc quản trị Kiểm toán Big 4 Chấp nhận toàn phần (c3_audit_firm=100 & c3_audit_opinion=100)
   so với Doanh nghiệp chưa kiểm toán (c3_audit_firm=20).
4. Ý kiến bổ sung & Khuyến cáo Chuyên gia (`step5_expert_recommendations_input`):
   ký tự đặc biệt XML (&, <, >), lưu SQLite/JSON, in Mục IX PDF, và fallback khung dòng kẻ khi trống.
5. Kiểm tra rò rỉ trạng thái (stale state) khi chuyển đổi hồ sơ khách hàng trong UI.
"""

import copy
import math
import os
import fitz  # PyMuPDF
import pytest
from streamlit.testing.v1 import AppTest

import pdf_report_generator as prg
from src.core.financial_analytics import (
    compute_dynamic_appraisal_metrics,
    is_big4_unqualified_audit,
)
from src.core.pdf_payload import build_step5_pdf_payload

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STREAMLIT_APP_PATH = os.path.join(ROOT_DIR, "streamlit_app.py")


def _make_baseline_bctc_rows():
    """Tạo bộ 12 chỉ tiêu BCTC chuẩn (đơn vị: tỷ VNĐ) khớp DEFAULT_BCTC_OVERRIDE_DATA."""
    return [
        {"Mã Số": "110", "Khoản Mục Kế Toán": "Tiền và tương đương tiền", "Số Gốc OCR (tỷ VNĐ)": 18200.0, "Số Áp Dụng (tỷ VNĐ)": 18200.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "130", "Khoản Mục Kế Toán": "Các khoản phải thu ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 1950.0, "Số Áp Dụng (tỷ VNĐ)": 19500.0, "Lý Do Điều Chỉnh (Remark)": "Đối soát thuyết minh"},
        {"Mã Số": "140", "Khoản Mục Kế Toán": "Hàng tồn kho ròng", "Số Gốc OCR (tỷ VNĐ)": 8200.0, "Số Áp Dụng (tỷ VNĐ)": 8200.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "200", "Khoản Mục Kế Toán": "Tổng Tài sản", "Số Gốc OCR (tỷ VNĐ)": 72000.0, "Số Áp Dụng (tỷ VNĐ)": 72000.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "310", "Khoản Mục Kế Toán": "Nợ ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 29400.0, "Số Áp Dụng (tỷ VNĐ)": 29400.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "311", "Khoản Mục Kế Toán": "Vay và nợ thuê tài chính ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 15200.0, "Số Áp Dụng (tỷ VNĐ)": 15200.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "400", "Khoản Mục Kế Toán": "Vốn chủ sở hữu", "Số Gốc OCR (tỷ VNĐ)": 37100.0, "Số Áp Dụng (tỷ VNĐ)": 37100.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "511", "Khoản Mục Kế Toán": "Doanh thu thuần bán hàng & CCDV", "Số Gốc OCR (tỷ VNĐ)": 62800.0, "Số Áp Dụng (tỷ VNĐ)": 62800.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "632", "Khoản Mục Kế Toán": "Giá vốn hàng bán", "Số Gốc OCR (tỷ VNĐ)": 38900.0, "Số Áp Dụng (tỷ VNĐ)": 38900.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "635", "Khoản Mục Kế Toán": "Chi phí tài chính (Lãi vay)", "Số Gốc OCR (tỷ VNĐ)": 1120.0, "Số Áp Dụng (tỷ VNĐ)": 1120.0, "Lý Do Điều Chỉnh (Remark)": ""},
        {"Mã Số": "60", "Khoản Mục Kế Toán": "Lợi nhuận sau thuế TNDN", "Số Gốc OCR (tỷ VNĐ)": 5600.0, "Số Áp Dụng (tỷ VNĐ)": 6100.0, "Lý Do Điều Chỉnh (Remark)": "Quyết toán thuế"},
        {"Mã Số": "OCF", "Khoản Mục Kế Toán": "Lưu chuyển tiền thuần từ HĐKD", "Số Gốc OCR (tỷ VNĐ)": 10500.0, "Số Áp Dụng (tỷ VNĐ)": 10500.0, "Lý Do Điều Chỉnh (Remark)": ""},
    ]


def _set_bctc_val(rows, code: str, new_val: float):
    for r in rows:
        if r["Mã Số"] == code:
            r["Số Áp Dụng (tỷ VNĐ)"] = float(new_val)


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    assert isinstance(pdf_bytes, (bytes, bytearray))
    assert pdf_bytes[:4] == b"%PDF"
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        assert doc.page_count >= 1
        return "\n".join(page.get_text("text") for page in doc)
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# 1. KIỂM THỬ TÍNH TOÁN ĐỘNG & BIÊN CỰC ĐOAN (FINANCIAL ANALYTICS)
# ---------------------------------------------------------------------------
def test_dynamic_metrics_propagate_from_bctc_edits():
    """Sửa Phải thu (130) tăng mạnh và OCF giảm âm -> DSO, CCC, Altman Z', Beneish M, Dechow F, quant_score đều cập nhật động."""
    base_rows = _make_baseline_bctc_rows()
    base_dyn = compute_dynamic_appraisal_metrics(base_rows, {"age": 15}, {})

    edited_rows = copy.deepcopy(base_rows)
    _set_bctc_val(edited_rows, "130", 48000.0)   # Phải thu tăng vọt từ 19.500 -> 48.000 tỷ
    _set_bctc_val(edited_rows, "OCF", -4500.0)   # OCF giảm âm sâu
    _set_bctc_val(edited_rows, "310", 45000.0)   # Nợ ngắn hạn tăng
    _set_bctc_val(edited_rows, "400", 21500.0)   # VCSH giảm

    edited_dyn = compute_dynamic_appraisal_metrics(edited_rows, {"age": 15}, {})

    assert edited_dyn["ccc"]["dso"] > base_dyn["ccc"]["dso"]
    assert edited_dyn["ccc"]["ccc"] > base_dyn["ccc"]["ccc"]
    assert edited_dyn["ews"]["Altman_Z_Prime"]["score"] < base_dyn["ews"]["Altman_Z_Prime"]["score"]
    assert edited_dyn["ews"]["Beneish_M_Score"]["score"] > base_dyn["ews"]["Beneish_M_Score"]["score"]
    assert edited_dyn["ews"]["Dechow_F_Score"]["score"] > base_dyn["ews"]["Dechow_F_Score"]["score"]
    assert edited_dyn["ml_risk_prob"] > base_dyn["ml_risk_prob"]
    assert edited_dyn["quant_score"] < base_dyn["quant_score"]


@pytest.mark.parametrize(
    "overrides_patch",
    [
        # Toàn bộ chỉ tiêu = 0
        {"110": 0.0, "130": 0.0, "140": 0.0, "200": 0.0, "310": 0.0, "311": 0.0, "400": 0.0, "511": 0.0, "632": 0.0, "635": 0.0, "60": 0.0, "OCF": 0.0},
        # VCSH âm sâu, Lãi ròng âm, OCF âm, Giá vốn > Doanh thu
        {"110": 50.0, "130": 12000.0, "140": 9000.0, "200": 25000.0, "310": 32000.0, "311": 22000.0, "400": -12000.0, "511": 5000.0, "632": 8500.0, "635": 2500.0, "60": -6000.0, "OCF": -9500.0},
        # Doanh thu cực nhỏ, Nợ ngắn hạn cực lớn
        {"511": 0.0, "632": 0.0, "635": 0.0, "200": 100.0, "310": 5000.0, "400": -4900.0, "60": -1000.0, "OCF": -2000.0},
    ],
)
def test_extreme_zero_and_negative_inputs_never_crash_and_build_valid_pdf(overrides_patch):
    """Đầu vào 0 / âm / cực đoan không bao giờ gây ZeroDivisionError, ValueError, NaN hay crash PDF."""
    rows = _make_baseline_bctc_rows()
    for code, val in overrides_patch.items():
        _set_bctc_val(rows, code, val)

    dyn = compute_dynamic_appraisal_metrics(rows, {"age": 0}, {})
    assert 25.0 <= dyn["quant_score"] <= 98.0
    assert 0.03 <= dyn["ml_risk_prob"] <= 0.95

    for k, v in dyn["ews"].items():
        assert math.isfinite(v["score"]), f"{k} trả về giá trị không hữu hạn: {v}"
    for k, v in dyn["liquidity"].items():
        assert math.isfinite(v), f"Liquidity {k} không hữu hạn: {v}"
    for k in ("dso", "dsi", "dpo", "ccc", "wctr"):
        assert math.isfinite(dyn["ccc"][k]), f"CCC {k} không hữu hạn"

    payload = build_step5_pdf_payload(
        bctc_override_data=rows,
        qual_score=65.0,
        c_breakdown={"C1": 65.0, "C2": 65.0, "C3": 65.0, "C4": 65.0, "C5": 65.0},
        grade="BBB",
        rec_ltv_pct=60.0,
        proposed_limit_bil=50.0,
        rev_plan_bil=100.0,
        collateral_val_bil=100.0,
        evaluation_year=2024,
        company={"name": "CTCP Biên Cực Đoan", "ticker": "EXT", "industry": "Khác", "age": 3},
        qual_criteria_state={},
    )
    pdf_bytes = prg.generate_full_credit_appraisal_pdf_bytes(
        company_name="CTCP Biên Cực Đoan",
        ticker="EXT",
        extracted_data=payload["extracted_data"],
        ews_results=payload["ews_results"],
        wc_results=payload["wc_results"],
        qual_results=payload["qual_results"],
        underwriting_data=payload["underwriting_data"],
        evaluation_year=2024,
        audit_trail_logs=rows,
    )
    text = _extract_pdf_text(pdf_bytes)
    assert "EXT" in text


def test_empty_or_none_bctc_override_data_does_not_crash():
    """Truyền None hoặc danh sách rỗng vào compute_dynamic_appraisal_metrics vẫn chạy an toàn theo mặc định."""
    dyn_none = compute_dynamic_appraisal_metrics(None, None, None)
    dyn_empty = compute_dynamic_appraisal_metrics([], {}, {})
    assert dyn_none["quant_score"] == dyn_empty["quant_score"]
    assert math.isfinite(dyn_none["ccc"]["ccc"])


# ---------------------------------------------------------------------------
# 2. KIỂM THỬ QUY TẮC QUẢN TRỊ KIỂM TOÁN BIG 4 (CHẤP NHẬN TOÀN PHẦN)
# ---------------------------------------------------------------------------
def test_big4_unqualified_governance_rule_caps_error_flags_and_adds_pdf_note():
    """
    Khi c3_audit_firm=100 & c3_audit_opinion=100:
    - Dù Phải thu tăng vọt & OCF âm làm Beneish M >= -1.40 và Dechow F >= 1.85,
      trạng thái Beneish_M_Score, Beneish_M_Score_12, Dechow_F_Score bị chặn tối đa ở 'warning' (không bao giờ 'error').
    - PDF Mục V hiển thị Lưu ý Kiểm toán Big 4 và nhãn 'Vùng xám', không gắn cờ 'Nguy hiểm' cho các chỉ số trên.
    Khi c3_audit_firm=20 (chưa kiểm toán) hoặc c3_audit_opinion=70 (nhấn mạnh):
    - Cờ 'error' ('Nguy hiểm') kích hoạt bình thường.
    """
    spiked_rows = _make_baseline_bctc_rows()
    _set_bctc_val(spiked_rows, "130", 52000.0)
    _set_bctc_val(spiked_rows, "60", 12000.0)
    _set_bctc_val(spiked_rows, "OCF", -8000.0)

    qual_big4_clean = {
        "c3_audit_firm": {"val": 100},
        "c3_audit_opinion": {"val": 100},
    }
    qual_unaudited = {
        "c3_audit_firm": {"val": 20},
        "c3_audit_opinion": {"val": 100},
    }
    qual_big4_emphasis = {
        "c3_audit_firm": {"val": 100},
        "c3_audit_opinion": {"val": 70},
    }

    assert is_big4_unqualified_audit(qual_big4_clean) is True
    assert is_big4_unqualified_audit(qual_unaudited) is False
    assert is_big4_unqualified_audit(qual_big4_emphasis) is False

    dyn_big4 = compute_dynamic_appraisal_metrics(spiked_rows, {"age": 15}, qual_big4_clean)
    dyn_unau = compute_dynamic_appraisal_metrics(spiked_rows, {"age": 15}, qual_unaudited)
    dyn_emph = compute_dynamic_appraisal_metrics(spiked_rows, {"age": 15}, qual_big4_emphasis)

    # Điểm số thô vượt ngưỡng báo động đỏ
    assert dyn_big4["ews"]["Beneish_M_Score"]["score"] >= -1.40
    assert dyn_big4["ews"]["Dechow_F_Score"]["score"] >= 1.85

    # Big 4 Chấp nhận toàn phần -> chặn ở 'warning'
    assert dyn_big4["big4_unqualified"] is True
    assert dyn_big4["ews"]["Beneish_M_Score"]["status"] == "warning"
    assert dyn_big4["ews"]["Beneish_M_Score_12"]["status"] == "warning"
    assert dyn_big4["ews"]["Dechow_F_Score"]["status"] == "warning"
    assert dyn_big4["ews"]["Abnormal_CFO"]["status"] == "warning"

    # Chưa kiểm toán hoặc Ý kiến có nhấn mạnh -> kích hoạt 'error' bình thường
    for d_non in (dyn_unau, dyn_emph):
        assert d_non["big4_unqualified"] is False
        assert d_non["ews"]["Beneish_M_Score"]["status"] == "error"
        assert d_non["ews"]["Beneish_M_Score_12"]["status"] == "error"
        assert d_non["ews"]["Dechow_F_Score"]["status"] == "error"
        assert d_non["ews"]["Abnormal_CFO"]["status"] == "error"

    # Kiểm tra PDF Mục V cho Big 4 vs Chưa kiểm toán
    p_big4 = build_step5_pdf_payload(
        bctc_override_data=spiked_rows,
        qual_score=85.0,
        c_breakdown={"C1": 85, "C2": 85, "C3": 95, "C4": 80, "C5": 80},
        grade="AA",
        rec_ltv_pct=75.0,
        proposed_limit_bil=200.0,
        rev_plan_bil=4500.0,
        collateral_val_bil=300.0,
        qual_criteria_state=qual_big4_clean,
    )
    pdf_big4 = _extract_pdf_text(
        prg.generate_full_credit_appraisal_pdf_bytes(
            company_name="CTCP Big4 Sạch",
            ticker="BIG4",
            extracted_data=p_big4["extracted_data"],
            ews_results=p_big4["ews_results"],
            wc_results=p_big4["wc_results"],
            qual_results=p_big4["qual_results"],
            underwriting_data=p_big4["underwriting_data"],
            evaluation_year=2024,
            audit_trail_logs=spiked_rows,
        )
    )
    assert "Lưu ý Kiểm toán Big 4 (Chấp nhận toàn phần)" in pdf_big4
    assert "chất lượng dòng tiền" in pdf_big4
    assert "Vùng xám" in pdf_big4

    p_unau = build_step5_pdf_payload(
        bctc_override_data=spiked_rows,
        qual_score=70.0,
        c_breakdown={"C1": 85, "C2": 85, "C3": 50, "C4": 80, "C5": 80},
        grade="A",
        rec_ltv_pct=70.0,
        proposed_limit_bil=200.0,
        rev_plan_bil=4500.0,
        collateral_val_bil=300.0,
        qual_criteria_state=qual_unaudited,
    )
    pdf_unau = _extract_pdf_text(
        prg.generate_full_credit_appraisal_pdf_bytes(
            company_name="CTCP Chưa Kiểm Toán",
            ticker="UNAU",
            extracted_data=p_unau["extracted_data"],
            ews_results=p_unau["ews_results"],
            wc_results=p_unau["wc_results"],
            qual_results=p_unau["qual_results"],
            underwriting_data=p_unau["underwriting_data"],
            evaluation_year=2024,
            audit_trail_logs=spiked_rows,
        )
    )
    assert "Lưu ý Kiểm toán Big 4" not in pdf_unau
    assert "Nguy hiểm" in pdf_unau


# ---------------------------------------------------------------------------
# 3. KIỂM THỬ Ý KIẾN CHUYÊN GIA (XML CHARS, SQLITE, JSON EXPORT, PDF MỤC IX)
# ---------------------------------------------------------------------------
def test_expert_recommendations_with_xml_chars_saves_sqlite_json_and_renders_pdf(isolated_cloud_db):
    """
    Nhập khuyến cáo đa dòng có ký tự XML (&, <, >):
    - Lưu và tải lại chính xác từ SQLite.
    - Xuất và nhập lại qua JSON (underwriting_inputs được bảo toàn).
    - In vào Mục IX PDF không bị crash XML parser của ReportLab.
    """
    db_cloud, _ = isolated_cloud_db
    rows = _make_baseline_bctc_rows()
    company = {"name": "CTCP Thương mại & Đầu tư A <B>", "ticker": "XMLT", "industry": "Bán lẻ & Dịch vụ", "age": 11, "quant_score": 88.0}
    qual_state = {"c3_audit_firm": {"val": 100}, "c3_audit_opinion": {"val": 100}}
    rec_text = (
        "1. Yêu cầu duy trì DSCR >= 1.35x & tỷ lệ D/A < 50%.\n"
        "2. Chỉ giải ngân đối với hợp đồng > 10 tỷ VNĐ & hóa đơn VAT đối chiếu < 30 ngày.\n"
        "3. Lưu ý rủi ro tỷ giá <USD/VND> khi nhập khẩu thiết bị."
    )
    uw_inputs = {
        "rev_plan": 4500.0,
        "cost_plan": 3850.0,
        "wctr": 8.5,
        "proposed_limit": 250.0,
        "loan_term": "12 tháng",
        "collateral_val": 380.0,
        "expert_recommendations": rec_text,
    }

    ok, _ = db_cloud.save_company_profile(
        company=company,
        bctc_override_data=rows,
        qual_criteria=qual_state,
        quant_w_pct=60,
        underwriting_inputs=uw_inputs,
        operator="Chuyên gia Rủi ro & Tín dụng <HO>",
    )
    assert ok is True

    loaded = db_cloud.load_company_profile("XMLT")
    assert loaded is not None
    assert loaded["underwriting_inputs"]["expert_recommendations"] == rec_text

    json_str = db_cloud.export_profile_package_json(
        company=company,
        bctc_override_data=rows,
        qual_criteria=qual_state,
        quant_w_pct=60,
        operator="Chuyên gia Rủi ro & Tín dụng <HO>",
        underwriting_inputs=uw_inputs,
    )
    parsed = db_cloud.parse_profile_package_json(json_str.encode("utf-8"))
    assert parsed["schema_version"] == "fintrust_ews_v2.1"
    assert parsed["underwriting_inputs"]["expert_recommendations"] == rec_text

    payload = build_step5_pdf_payload(
        bctc_override_data=rows,
        qual_score=89.0,
        c_breakdown={"C1": 90, "C2": 88, "C3": 95, "C4": 85, "C5": 85},
        grade="AAA",
        rec_ltv_pct=80.0,
        proposed_limit_bil=250.0,
        rev_plan_bil=4500.0,
        collateral_val_bil=380.0,
        company=company,
        qual_criteria_state=qual_state,
        expert_recommendations=rec_text,
        operator_name="Chuyên gia Rủi ro & Tín dụng <HO>",
    )
    pdf_bytes = prg.generate_full_credit_appraisal_pdf_bytes(
        company_name=company["name"],
        ticker=company["ticker"],
        extracted_data=payload["extracted_data"],
        ews_results=payload["ews_results"],
        wc_results=payload["wc_results"],
        qual_results=payload["qual_results"],
        underwriting_data=payload["underwriting_data"],
        evaluation_year=2024,
        industry=company["industry"],
        audit_trail_logs=rows,
    )
    text = _extract_pdf_text(pdf_bytes)
    assert "Ý KIẾN BỔ SUNG / KHUYẾN CÁO CỦA CHUYÊN GIA THẨM ĐỊNH" in text
    assert "DSCR >= 1.35x & tỷ lệ D/A < 50%" in text
    assert "hợp đồng > 10 tỷ" in text
    assert "<USD/VND>" in text


def test_expert_recommendations_blank_renders_ruled_fallback_box():
    """Khi để trống expert_recommendations (hoặc chỉ có khoảng trắng), Mục IX in khung dòng kẻ ký duyệt sạch sẽ."""
    rows = _make_baseline_bctc_rows()
    for blank_val in ("", "   \n  "):
        payload = build_step5_pdf_payload(
            bctc_override_data=rows,
            qual_score=85.0,
            c_breakdown={"C1": 85, "C2": 85, "C3": 85, "C4": 85, "C5": 85},
            grade="AA",
            rec_ltv_pct=75.0,
            proposed_limit_bil=200.0,
            rev_plan_bil=4500.0,
            collateral_val_bil=320.0,
            expert_recommendations=blank_val,
        )
        pdf_bytes = prg.generate_full_credit_appraisal_pdf_bytes(
            company_name="CTCP Mẫu Trống",
            ticker="EMPTY",
            extracted_data=payload["extracted_data"],
            ews_results=payload["ews_results"],
            wc_results=payload["wc_results"],
            qual_results=payload["qual_results"],
            underwriting_data=payload["underwriting_data"],
            evaluation_year=2024,
            audit_trail_logs=rows,
        )
        text = _extract_pdf_text(pdf_bytes)
        assert "Ý KIẾN BỔ SUNG CỦA CHUYÊN GIA / NGƯỜI PHÊ DUYỆT" in text
        assert "Họ tên:" in text
        assert "KHUYẾN CÁO CỦA CHUYÊN GIA THẨM ĐỊNH" not in text


# ---------------------------------------------------------------------------
# 4. KIỂM THỬ STREAMLIT APPTEST (LAN TRUYỀN ĐỘNG BƯỚC 1 -> 2, 3, 4, 5)
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_ui_bctc_edits_propagate_across_steps_2_3_4_5(isolated_cloud_db):
    """Sửa BCTC (130 tăng, OCF âm) -> Bước 2, 3, 4, 5 hiển thị chỉ số mới và quant_score cập nhật động."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    # Nạp hồ sơ mẫu FPT
    load_btn = next((b for b in at.button if "Nạp hồ sơ mẫu" in b.label), None)
    assert load_btn is not None
    load_btn.click().run()
    assert not at.exception

    # Ghi nhận quant_score mặc định ở Bước 4
    at.segmented_control[0].set_value("4. Khảo Sát Định Tính 5Cs & Hybrid").run()
    assert not at.exception
    baseline_quant = at.session_state["active_company"]["quant_score"]
    assert baseline_quant == 89.2

    # Sửa BCTC trong session_state (mô phỏng hiệu chỉnh Bước 1: Phải thu tăng vọt, OCF âm)
    edited_rows = copy.deepcopy(at.session_state["bctc_override_data"])
    _set_bctc_val(edited_rows, "130", 48000.0)
    _set_bctc_val(edited_rows, "OCF", -5000.0)
    at.session_state["bctc_override_data"] = edited_rows

    expected_dyn = compute_dynamic_appraisal_metrics(
        edited_rows,
        at.session_state["active_company"],
        at.session_state["qual_criteria_state"],
    )

    # Bước 2: DSO & CCC mới phải hiển thị
    at.segmented_control[0].set_value("2. Rà Soát Tài Chính & CCC").run()
    assert not at.exception
    md_step2 = "\n".join(m.value for m in at.markdown)
    info_step2 = "\n".join(i.value for i in at.info)
    assert f"{expected_dyn['ccc']['dso']:.1f} ngày" in md_step2
    assert f"{expected_dyn['ccc']['ccc']:.1f} ngày" in info_step2

    # Bước 3: Altman Z', Beneish M, Dechow F mới phải hiển thị
    at.segmented_control[0].set_value("3. Ma Trận Cảnh Báo Sớm EWS").run()
    assert not at.exception
    md_step3 = "\n".join(m.value for m in at.markdown)
    assert f"{expected_dyn['ews']['Beneish_M_Score']['score']:.2f}" in md_step3
    assert f"{expected_dyn['ews']['Dechow_F_Score']['score']:.2f}" in md_step3

    # Bước 4: quant_score động phải giảm so với baseline 89.2
    at.segmented_control[0].set_value("4. Khảo Sát Định Tính 5Cs & Hybrid").run()
    assert not at.exception
    updated_quant = at.session_state["active_company"]["quant_score"]
    assert updated_quant == expected_dyn["quant_score"]
    assert updated_quant < baseline_quant

    # Bước 5: Tạo PDF không lỗi và phản ánh đúng quant_score mới
    at.segmented_control[0].set_value("5. Nhu Cầu Vay Vốn & Tờ Trình").run()
    assert not at.exception
    assert at.session_state["active_company"]["quant_score"] == expected_dyn["quant_score"]
    assert not [e.value for e in at.error if "Lỗi tạo tệp PDF" in e.value]


@pytest.mark.slow
def test_ui_step3_big4_governance_vs_unaudited(isolated_cloud_db):
    """
    Bước 3 Streamlit UI:
    - Big 4 Chấp nhận toàn phần -> hiện banner Big 4, tab 3.3 đổi thành 'Chất Lượng Dồn Tích',
      không gắn nhãn 'Bóc Tách Gian Lận' dù Beneish/Dechow cao.
    - Chưa kiểm toán (c3_audit_firm=20) -> mất banner Big 4, hiện 'Bóc Tách Gian Lận' và 'Cảnh báo dồn tích'.
    """
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()
    load_btn = next(b for b in at.button if "Nạp hồ sơ mẫu" in b.label)
    load_btn.click().run()

    edited_rows = copy.deepcopy(at.session_state["bctc_override_data"])
    _set_bctc_val(edited_rows, "130", 52000.0)
    _set_bctc_val(edited_rows, "60", 12000.0)
    _set_bctc_val(edited_rows, "OCF", -8000.0)
    at.session_state["bctc_override_data"] = edited_rows

    # Mặc định FPT có c3_audit_firm=100, c3_audit_opinion=100
    at.segmented_control[0].set_value("3. Ma Trận Cảnh Báo Sớm EWS").run()
    assert not at.exception
    assert any("Quy chuẩn Kiểm toán Big 4" in i.value for i in at.info)
    md_big4 = "\n".join(m.value for m in at.markdown)
    assert "Tham khảo chu kỳ thu tiền (Big4)" in md_big4

    # Chuyển sang chưa kiểm toán (c3_audit_firm=20)
    qual_unau = copy.deepcopy(at.session_state["qual_criteria_state"])
    qual_unau["c3_audit_firm"]["val"] = 20
    at.session_state["qual_criteria_state"] = qual_unau
    at.run()
    assert not at.exception
    assert not any("Quy chuẩn Kiểm toán Big 4" in i.value for i in at.info)
    md_unau = "\n".join(m.value for m in at.markdown)
    assert "Cảnh báo dồn tích doanh thu" in md_unau


@pytest.mark.slow
def test_ui_step5_expert_recommendations_persists_to_sqlite_and_pdf(isolated_cloud_db):
    """Nhập khuyến cáo chứa ký tự đặc biệt XML ở Bước 5 -> Lưu CSDL & tạo PDF thành công."""
    db_cloud, _ = isolated_cloud_db
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()
    load_btn = next(b for b in at.button if "Nạp hồ sơ mẫu" in b.label)
    load_btn.click().run()

    at.segmented_control[0].set_value("5. Nhu Cầu Vay Vốn & Tờ Trình").run()
    assert not at.exception

    rec_val = "Khuyến cáo: Tỷ lệ Nợ/TS < 50% & DSCR > 1.3x.\nKiểm soát hóa đơn < 30 ngày."
    rec_area = next(
        (ta for ta in at.text_area if ta.key == "step5_expert_recommendations_input"),
        None,
    )
    assert rec_area is not None, "Không tìm thấy text_area step5_expert_recommendations_input ở Bước 5"
    rec_area.set_value(rec_val).run()
    assert not at.exception
    assert at.session_state["underwriting_inputs"]["expert_recommendations"] == rec_val
    assert not [e.value for e in at.error if "Lỗi tạo tệp PDF" in e.value]

    save_btn = next((b for b in at.button if "Lưu Trữ Hồ Sơ" in b.label or "Lưu Hồ Sơ" in b.label), None)
    assert save_btn is not None
    save_btn.click().run()
    assert not at.exception

    loaded = db_cloud.load_company_profile("FPT")
    assert loaded is not None
    assert loaded["underwriting_inputs"]["expert_recommendations"] == rec_val


@pytest.mark.slow
def test_ui_switching_customer_resets_step5_expert_recommendations(isolated_cloud_db):
    """
    Kịch bản chuyển khách hàng (Customer Switch):
    Nhập khuyến cáo cho FPT ở Bước 5, sau đó đóng hồ sơ và nạp mẫu VNM ->
    khuyến cáo của FPT KHÔNG được rò rỉ sang hồ sơ mới VNM.
    """
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()

    # 1. Nạp FPT và nhập khuyến cáo ở Bước 5
    load_btn = next(b for b in at.button if "Nạp hồ sơ mẫu" in b.label)
    load_btn.click().run()
    at.segmented_control[0].set_value("5. Nhu Cầu Vay Vốn & Tờ Trình").run()

    rec_area = next(ta for ta in at.text_area if ta.key == "step5_expert_recommendations_input")
    rec_area.set_value("Khuyến cáo riêng cho FPT").run()
    assert at.session_state["underwriting_inputs"]["expert_recommendations"] == "Khuyến cáo riêng cho FPT"

    # 2. Đóng hồ sơ và nạp mẫu VNM
    close_btn = next(b for b in at.button if "Đóng hồ sơ" in b.label)
    close_btn.click().run()
    assert at.session_state["profile_loaded"] is False

    sample_sb = next(sb for sb in at.selectbox if "Chọn doanh nghiệp mẫu" in sb.label)
    sample_sb.set_value("VNM").run()
    load_vnm_btn = next(b for b in at.button if "Nạp hồ sơ mẫu" in b.label)
    load_vnm_btn.click().run()
    assert at.session_state["active_company"]["ticker"] == "VNM"

    # 3. Sang Bước 5 của VNM -> kiểm tra khuyến cáo không bị dính của FPT
    at.segmented_control[0].set_value("5. Nhu Cầu Vay Vốn & Tờ Trình").run()
    assert not at.exception
    assert at.session_state["underwriting_inputs"]["expert_recommendations"] == "", (
        "Rò rỉ trạng thái (stale state): Khuyến cáo của FPT bị giữ lại khi chuyển sang VNM!"
    )
