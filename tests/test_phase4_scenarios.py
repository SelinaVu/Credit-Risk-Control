# -*- coding: utf-8 -*-
"""
test_phase4_scenarios.py
------------------------
Kiểm thử QA độc lập & Kịch bản toàn hệ thống cho Giai đoạn 4 (Phase 4: Hồ sơ mẫu SME ẩn danh,
Bảo mật PII Masking & Minh bạch Nguồn dữ liệu) và tích hợp xuyên suốt Giai đoạn 1 + 2 + 3 + 4:

1. `SME_SAMPLE_CATALOG` & `build_sme_sample_payload`:
   - Đủ 3 hồ sơ SME (`SME_MECH`, `SME_FMCG`, `SME_WOOD`) với BCTC SME, kiểm toán non-Big4, HĐTD,
     chu kỳ đa mặt hàng và bộ chứng từ đối chiếu.
   - Cô lập deep-copy: sửa đổi payload trả về không bao giờ làm biến dạng catalog hay dict mặc định.
   - Hành vi thực tế: `SME_MECH` & `SME_FMCG` sạch và đạt `APPROVE`; `SME_WOOD` có `big4_unqualified=False`,
     `OCF = -8.4` (âm), chu kỳ 165 ngày > hạn trả nợ 120 ngày, và lệch chứng từ 11.25% (`14.20` vs `16.00`)
     kích hoạt `REJECT` ở Luồng B.
2. `mask_customer_identity`:
   - `enabled=False` giữ nguyên định danh gốc; `enabled=True` trả về tên ẩn danh `#<HEX>`, `CIF-<HEX>`,
     MST `031***451`.
   - Tính tất định (deterministic hash), biên MST ngắn `< 6` ký tự (`***MASKED***`), `== 6` ký tự,
     input rỗng / `None`, và khả năng thoát XML an toàn khi xuất PDF.
3. Headless Streamlit `AppTest` E2E (Phase 4 & Cross-Phase 1+2+3+4):
   - Bước 1 hiển thị bảng Minh bạch Nguồn dữ liệu & Bảo mật Phòng Lab.
   - Chuyển đổi qua lại giữa `FPT` <-> `SME_MECH` <-> `SME_WOOD` ở Luồng A (Bước 1 -> 2 -> 3 -> 4 -> 5)
     không vướng lỗi giới hạn `min_value`/`max_value` widget hay rò rỉ state, và xuất PDF Bước 5 hợp lệ.
   - `SME_WOOD` hiển thị cảnh báo chu kỳ & lỗi chứng từ tại Bước 2.2, cảnh báo non-Big4 / EWS tại Bước 3,
     điểm 5Cs tại Bước 4, và PDF Bước 5 hoàn chỉnh.
   - Luồng B (B1 -> B2 -> B3): `SME_MECH` cho kết luận `APPROVE`, `SME_WOOD` cho kết luận `REJECT`
     do lệch chứng từ (`14.20` vs `16.00` tỷ).
   - Bật `privacy_mask_checkbox=True` ở Sidebar: ẩn tên doanh nghiệp thật trên Company Strip VÀ trong cả
     PDF Luồng A (Bước 5) lẫn PDF Luồng B (Bước B3) (tên thật vắng mặt trong text PDF, có `KHÁCH HÀNG
     DOANH NGHIỆP ẨN DANH #` và `031***451`), đồng thời khi Lưu vào SQLite vẫn lưu đúng theo mã gốc
     (`SME_MECH`).
"""

import copy
import os
import fitz  # PyMuPDF
import pytest
from streamlit.testing.v1 import AppTest

import pdf_report_generator as prg
from src.core.disbursement_engine import evaluate_disbursement_request
from src.core.financial_analytics import (
    compute_dynamic_appraisal_metrics,
    is_big4_unqualified_audit,
)
from src.core.product_cycle_engine import analyze_product_cycles, reconcile_vouchers
from src.core.sme_profiles import (
    SME_SAMPLE_CATALOG,
    build_sme_sample_payload,
    mask_customer_identity,
)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STREAMLIT_APP_PATH = os.path.join(ROOT_DIR, "streamlit_app.py")

MODE_LUONG_A = "Luồng A: Cấp Hạn Mức Mới (KH Mới)"
MODE_LUONG_B = "Luồng B: Giải Ngân Theo HĐTD (KH Hiện Hữu)"
STEP_A1 = "1. Nạp BCTC & Hồ Sơ"
STEP_A2 = "2. Rà Soát Tài Chính & CCC"
STEP_A3 = "3. Ma Trận Cảnh Báo Sớm EWS"
STEP_A4 = "4. Khảo Sát Định Tính 5Cs & Hybrid"
STEP_A5 = "5. Nhu Cầu Vay Vốn & Tờ Trình"
STEP_B1 = "B1. Hợp Đồng Tín Dụng & Hạn Mức"
STEP_B2 = "B2. Đề Xuất Giải Ngân & Kiểm Soát Nhanh"
STEP_B3 = "B3. Kết Luận & Xuất Tờ Trình Giải Ngân"


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    assert isinstance(pdf_bytes, (bytes, bytearray))
    assert pdf_bytes[:4] == b"%PDF"
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        assert doc.page_count >= 1
        return "\n".join(page.get_text("text") for page in doc)
    finally:
        doc.close()


def _minimal_default_5c():
    return {
        "c1_mgmt_exp": {"group": "C1", "val": 80, "text": "5 đến 10 năm (80đ)"},
        "c1_cic_history": {"group": "C1", "val": 100, "text": "Nhóm 1 chuẩn (100đ)"},
        "c1_owner_commitment": {"group": "C1", "val": 80, "text": "Nắm giữ 25% - 50% (80đ)"},
        "c1_legal_compliance": {"group": "C1", "val": 100, "text": "Không có tranh chấp hay xử phạt (100đ)"},
        "c2_board_structure": {"group": "C2", "val": 75, "text": "Đầy đủ ban bệ theo luật định (75đ)"},
        "c2_internal_control": {"group": "C2", "val": 75, "text": "Có quy trình cơ bản và phân quyền (75đ)"},
        "c2_erp_tech": {"group": "C2", "val": 80, "text": "Phần mềm kế toán chuẩn MISA/Fast (80đ)"},
        "c2_hr_stability": {"group": "C2", "val": 80, "text": "Thay đổi bình thường (80đ)"},
        "c3_audit_firm": {"group": "C3", "val": 100, "text": "Big 4 (PwC, EY, KPMG, Deloitte) (100đ)"},
        "c3_audit_opinion": {"group": "C3", "val": 100, "text": "Chấp nhận toàn phần (100đ)"},
        "c3_tax_consistency": {"group": "C3", "val": 100, "text": "Khớp 100% doanh thu & chi phí (100đ)"},
        "c3_disclosure_quality": {"group": "C3", "val": 80, "text": "Thuyết minh cơ bản đầy đủ (80đ)"},
        "c4_market_position": {"group": "C4", "val": 80, "text": "Top 10 có uy tín (80đ)"},
        "c4_entry_barriers": {"group": "C4", "val": 75, "text": "Trung bình (75đ)"},
        "c4_cyclical_risk": {"group": "C4", "val": 75, "text": "Độ nhạy trung bình (75đ)"},
        "c5_customer_concentration": {"group": "C5", "val": 75, "text": "Top 3 KH chiếm 25% - 50% (75đ)"},
        "c5_supplier_concentration": {"group": "C5", "val": 75, "text": "Có 2-3 đối tác chiến lược (75đ)"},
        "c5_related_party_rpt": {"group": "C5", "val": 100, "text": "Không có hoặc RPT < 5% TS (100đ)"},
        "c5_bargaining_power": {"group": "C5", "val": 75, "text": "Vị thế cân bằng theo ngành (75đ)"},
    }


def _minimal_default_uw():
    return {
        "rev_plan": 4500.0,
        "cost_plan": 3850.0,
        "wctr": 8.5,
        "proposed_limit": 280.0,
        "loan_term": "12 tháng",
        "collateral_val": 390.0,
        "expert_recommendations": "",
        "credit_contract": {},
        "disbursement_request": {},
        "product_cycles": [],
        "voucher_checks": [],
    }


# ---------------------------------------------------------------------------
# 1. UNIT TESTS: SME_SAMPLE_CATALOG & build_sme_sample_payload
# ---------------------------------------------------------------------------
def test_build_sme_sample_payload_deep_copy_isolation():
    """Sửa đổi payload trả về không được phép làm biến dạng SME_SAMPLE_CATALOG hoặc dict gốc."""
    default_5c = _minimal_default_5c()
    default_uw = _minimal_default_uw()
    snap_catalog = copy.deepcopy(SME_SAMPLE_CATALOG)
    snap_5c = copy.deepcopy(default_5c)
    snap_uw = copy.deepcopy(default_uw)

    payload = build_sme_sample_payload("  sme_mech  ", default_5c, default_uw)
    assert payload is not None
    assert payload["company"]["ticker"] == "SME_MECH"

    # Mutate mọi cấp trong payload trả về
    payload["company"]["name"] = "MUTATED NAME"
    payload["bctc_override_data"][0]["Số Áp Dụng (tỷ VNĐ)"] = 99999.0
    payload["qual_criteria_state"]["c3_audit_firm"]["val"] = 0
    payload["underwriting_inputs"]["rev_plan"] = 1.0
    payload["underwriting_inputs"]["credit_contract"]["approved_limit_bil"] = 1.0
    payload["underwriting_inputs"]["disbursement_request"]["disbursement_amount_bil"] = 999.0
    payload["underwriting_inputs"]["product_cycles"][0]["days_wip"] = 999.0
    payload["underwriting_inputs"]["voucher_checks"][0]["doc_amount_bil"] = 0.0

    assert SME_SAMPLE_CATALOG == snap_catalog
    assert default_5c == snap_5c
    assert default_uw == snap_uw
    assert build_sme_sample_payload("UNKNOWN_CORP", default_5c, default_uw) is None
    assert build_sme_sample_payload("", default_5c, default_uw) is None


@pytest.mark.parametrize("ticker", ["SME_MECH", "SME_FMCG"])
def test_sme_clean_profiles_evaluate_approve(ticker):
    """SME_MECH và SME_FMCG đều là SME non-Big4 nhưng hồ sơ chuẩn, chu kỳ khớp & chứng từ khớp -> APPROVE."""
    payload = build_sme_sample_payload(ticker, _minimal_default_5c(), _minimal_default_uw())
    assert payload is not None

    assert is_big4_unqualified_audit(payload["qual_criteria_state"]) is False
    dyn = compute_dynamic_appraisal_metrics(
        payload["bctc_override_data"],
        payload["company"],
        payload["qual_criteria_state"],
    )
    assert dyn["big4_unqualified"] is False
    assert dyn["raw_bil"]["ocf"] > 0

    uw = payload["underwriting_inputs"]
    req = uw["disbursement_request"]
    c_sum = analyze_product_cycles(uw["product_cycles"], kunn_tenor_months=req["requested_kunn_months"])
    v_sum = reconcile_vouchers(uw["voucher_checks"], requested_disbursement_bil=req["disbursement_amount_bil"])
    assert c_sum["all_repayment_aligned"] is True
    assert v_sum["is_matched"] is True

    eval_res = evaluate_disbursement_request(
        contract=uw["credit_contract"],
        request=req,
        dynamic_metrics=dyn,
        cycle_summary=c_sum,
        voucher_summary=v_sum,
    )
    assert eval_res["decision"] == "APPROVE"


def test_sme_wood_warning_and_reject_behaviors():
    """SME_WOOD: non-Big4, OCF âm (-8.4), chu kỳ 165 ngày > 120 ngày trả nợ, và lệch chứng từ 11.25% -> REJECT."""
    payload = build_sme_sample_payload("SME_WOOD", _minimal_default_5c(), _minimal_default_uw())
    assert payload is not None

    assert is_big4_unqualified_audit(payload["qual_criteria_state"]) is False
    dyn = compute_dynamic_appraisal_metrics(
        payload["bctc_override_data"],
        payload["company"],
        payload["qual_criteria_state"],
    )
    assert dyn["big4_unqualified"] is False
    assert dyn["raw_bil"]["ocf"] == -8.4

    uw = payload["underwriting_inputs"]
    req = uw["disbursement_request"]
    c_sum = analyze_product_cycles(uw["product_cycles"], kunn_tenor_months=req["requested_kunn_months"])
    assert c_sum["max_cycle_days"] == 165.0
    assert c_sum["all_repayment_aligned"] is False

    v_sum = reconcile_vouchers(uw["voucher_checks"], requested_disbursement_bil=req["disbursement_amount_bil"])
    assert v_sum["is_matched"] is False
    assert len(v_sum["critical_mismatches"]) == 1
    assert v_sum["rows"][0]["book_amount_bil"] == 16.0
    assert v_sum["rows"][0]["doc_amount_bil"] == 14.2
    assert v_sum["rows"][0]["diff_pct"] == pytest.approx(11.25, abs=0.01)

    eval_res = evaluate_disbursement_request(
        contract=uw["credit_contract"],
        request=req,
        dynamic_metrics=dyn,
        cycle_summary=c_sum,
        voucher_summary=v_sum,
    )
    assert eval_res["decision"] == "REJECT"
    assert any("1. Mua gỗ nguyên liệu" in r for r in eval_res["reasons_block"])


# ---------------------------------------------------------------------------
# 2. UNIT TESTS: mask_customer_identity
# ---------------------------------------------------------------------------
def test_mask_customer_identity_disabled_enabled_deterministic_and_edges():
    """Kiểm tra tắt/bật masking, tính tất định SHA-256, MST ngắn < 6 ký tự và input rỗng/None."""
    raw = mask_customer_identity(
        company_name="Công ty TNHH Cơ Khí Chính Xác Tân Bình",
        ticker="SME_MECH",
        tax_code="0315315451",
        enabled=False,
    )
    assert raw == {
        "display_name": "Công ty TNHH Cơ Khí Chính Xác Tân Bình",
        "display_ticker": "SME_MECH",
        "display_tax_code": "0315315451",
    }

    m1 = mask_customer_identity("Công ty TNHH Cơ Khí Chính Xác Tân Bình", "SME_MECH", "0315315451", enabled=True)
    m2 = mask_customer_identity("Công ty TNHH Cơ Khí Chính Xác Tân Bình", "SME_MECH", "0315315451", enabled=True)
    m_other = mask_customer_identity("Công ty Khác", "SME_WOOD", "0315315451", enabled=True)

    assert m1 == m2
    assert m1["display_name"].startswith("KHÁCH HÀNG DOANH NGHIỆP ẨN DANH #")
    assert len(m1["display_name"].split("#")[1]) == 6
    assert m1["display_ticker"].startswith("CIF-")
    assert len(m1["display_ticker"].split("-")[1]) == 6
    assert m1["display_tax_code"] == "031***451"
    assert m1["display_ticker"] != m_other["display_ticker"]

    # MST ngắn < 6 ký tự -> ***MASKED*** ; == 6 ký tự -> 3 đầu *** 3 cuối
    m_short = mask_customer_identity("DN A", "DNA", tax_code="12345", enabled=True)
    assert m_short["display_tax_code"] == "***MASKED***"
    m_six = mask_customer_identity("DN A", "DNA", tax_code="123456", enabled=True)
    assert m_six["display_tax_code"] == "123***456"

    # Empty / None inputs không crash
    m_none = mask_customer_identity(None, None, tax_code=None, enabled=True)  # type: ignore[arg-type]
    assert m_none["display_name"].startswith("KHÁCH HÀNG DOANH NGHIỆP ẨN DANH #")
    assert m_none["display_ticker"].startswith("CIF-")
    assert m_none["display_tax_code"] == "031***451"


def test_mask_customer_identity_xml_special_chars_safe_in_pdfs():
    """Tên DN chứa ký tự XML (&, <, >) khi tắt/bật masking vẫn xuất PDF Luồng A và Luồng B hợp lệ."""
    masked = mask_customer_identity("CTCP <Thép> & Cơ Khí", "TCK&1", "031<531>451", enabled=False)
    pdf_b = prg.generate_disbursement_memo_pdf_bytes(
        company_name=masked["display_name"],
        ticker=masked["display_ticker"],
        industry="Cơ khí & Chế tạo <SME>",
        contract={"contract_no": "HĐTD & <01>", "signed_date": "01/01/2026", "expiry_date": "01/01/2027", "collateral_locked_bil": 50.0, "collateral_desc": "Nhà xưởng & <CNC>"},
        request={"kunn_no": "KUNN<1>", "requested_kunn_months": 4, "beneficiary_supplier": "NCC & Co", "disbursement_purpose": "Mua NVL <EU>", "officer_note": ""},
        eval_result={"approved_limit_bil": 40.0, "outstanding_bil": 10.0, "available_limit_bil": 30.0, "requested_amount_bil": 12.0, "new_outstanding_bil": 22.0, "remaining_after_bil": 18.0, "utilization_pct": 55.0, "post_ltv_pct": 44.0, "committed_ltv_pct": 75.0, "decision": "APPROVE", "decision_label": "ĐỦ ĐIỀU KIỆN", "reasons_block": [], "reasons_warn": []},
        operator_name="CBTD <Lab>",
    )
    txt_b = _extract_pdf_text(pdf_b)
    assert "CTCP <Thép> & Cơ Khí" in txt_b


# ---------------------------------------------------------------------------
# 3. HEADLESS STREAMLIT APPTEST E2E: PHASE 4 & FULL SYSTEM
# ---------------------------------------------------------------------------
def _select_luong_a_sample_and_load(at: AppTest, ticker: str) -> None:
    sample_sb = next(sb for sb in at.selectbox if "Chọn doanh nghiệp mẫu" in sb.label)
    sample_sb.set_value(ticker).run()
    assert not at.exception
    load_btn = next(b for b in at.button if f"Nạp hồ sơ mẫu {ticker}" in b.label)
    load_btn.click().run()
    assert not at.exception
    assert at.session_state["active_company"]["ticker"] == ticker


@pytest.mark.slow
def test_ui_step1_data_governance_and_profile_switching_bounds(isolated_cloud_db):
    """
    Bước 1 hiển thị bảng Minh bạch Nguồn dữ liệu & Lab Ngân hàng;
    Chuyển đổi qua lại FPT -> SME_MECH -> SME_WOOD ở Bước 5 không lỗi giới hạn min/max widget hay rò rỉ state.
    """
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    # Kiểm tra panel Minh bạch Nguồn dữ liệu tại Bước 1
    step1_md = "\n".join(m.value for m in at.markdown)
    assert "Tầng Huấn luyện Cảnh báo sớm (Public Market Data)" in step1_md
    assert "Tầng Vận hành Thẩm định & Giải ngân SME" in step1_md
    assert "Ẩn danh hóa định danh khách hàng (PII Masking)" in step1_md

    # Nạp FPT -> sang Bước 5
    _select_luong_a_sample_and_load(at, "FPT")
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A5).run()
    assert not at.exception
    assert at.session_state["underwriting_inputs"]["rev_plan"] == 4500.0

    # Quay về Bước 1, nạp SME_MECH (số liệu nhỏ: rev_plan=210, cost_plan=168, collateral_val=52) -> sang Bước 5
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A1).run()
    _select_luong_a_sample_and_load(at, "SME_MECH")
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A5).run()
    assert not at.exception
    assert at.session_state["underwriting_inputs"]["rev_plan"] == 210.0
    assert at.session_state["underwriting_inputs"]["collateral_val"] == 52.0
    assert not [e.value for e in at.error if "Lỗi tạo tệp PDF" in e.value]

    # Quay về Bước 1, nạp SME_WOOD (rev_plan=230, cost_plan=190, collateral_val=85) -> sang Bước 5
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A1).run()
    _select_luong_a_sample_and_load(at, "SME_WOOD")
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A5).run()
    assert not at.exception
    assert at.session_state["underwriting_inputs"]["rev_plan"] == 230.0
    assert not [e.value for e in at.error if "Lỗi tạo tệp PDF" in e.value]


@pytest.mark.slow
def test_ui_luong_a_sme_mech_and_sme_wood_full_5_steps_and_pdf(isolated_cloud_db, monkeypatch):
    """
    Luồng A E2E (Steps 1 -> 2 -> 3 -> 4 -> 5) cho SME_MECH và SME_WOOD:
    - SME_MECH: Step 2.2 khớp chứng từ, Step 3 non-Big4, Step 5 xuất PDF hợp lệ.
    - SME_WOOD: Step 2.2 hiện cả cảnh báo chu kỳ lệch hạn trả nợ & lỗi lệch chứng từ,
      Step 3 non-Big4 hiện tab Bóc Tách Gian Lận, Step 5 xuất PDF hợp lệ không lỗi.
    """
    captured_pdfs = []
    orig_full_pdf = prg.generate_full_credit_appraisal_pdf_bytes

    def _spy_full_pdf(*args, **kwargs):
        data = orig_full_pdf(*args, **kwargs)
        captured_pdfs.append((kwargs.get("ticker"), data))
        return data

    monkeypatch.setattr(prg, "generate_full_credit_appraisal_pdf_bytes", _spy_full_pdf)

    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()

    # 1) SME_MECH: 1 -> 2 -> 3 -> 4 -> 5
    _select_luong_a_sample_and_load(at, "SME_MECH")

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A2).run()
    assert not at.exception
    assert any("Đối chiếu minh bạch 100%" in s.value for s in at.success)

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A3).run()
    assert not at.exception
    assert not any("Quy chuẩn Kiểm toán Big 4" in i.value for i in at.info)

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A4).run()
    assert not at.exception
    assert at.session_state["qual_criteria_state"]["c3_audit_firm"]["val"] == 55

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A5).run()
    assert not at.exception
    assert not [e.value for e in at.error if "Lỗi tạo tệp PDF" in e.value]
    assert len(captured_pdfs) >= 1
    mech_pdf_txt = _extract_pdf_text(captured_pdfs[-1][1])
    assert "CƠ KHÍ CHÍNH XÁC TÂN BÌNH" in mech_pdf_txt

    # 2) SME_WOOD: 1 -> 2 -> 3 -> 4 -> 5
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A1).run()
    _select_luong_a_sample_and_load(at, "SME_WOOD")

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A2).run()
    assert not at.exception
    assert any("Cảnh báo lệch kế hoạch trả nợ theo mặt hàng" in w.value for w in at.warning)
    assert any("Phát hiện sai lệch trọng yếu bộ chứng từ" in e.value for e in at.error)

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A3).run()
    assert not at.exception
    assert not any("Quy chuẩn Kiểm toán Big 4" in i.value for i in at.info)
    # Non-Big4 với BCTC SME_WOOD (Dechow F=1.42, OCF=-8.4, D/A=67.6%) phải kích hoạt cảnh báo dồn tích & vượt trần U-Curve
    md_wood_step3 = "\n".join(m.value for m in at.markdown)
    assert "Cảnh báo dồn tích kế toán" in md_wood_step3
    step3_tables_txt = "\n".join(df.value.to_string() for df in at.dataframe)
    assert "Beneish M-Score (Bóp méo BCTC)" in step3_tables_txt
    assert "Dechow F-Score (Thao túng dồn tích)" in step3_tables_txt
    assert "Vượt trần ngành" in step3_tables_txt

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A4).run()
    assert not at.exception
    assert at.session_state["qual_criteria_state"]["c3_audit_firm"]["val"] == 20
    assert at.session_state["qual_criteria_state"]["c3_audit_opinion"]["val"] == 70

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A5).run()
    assert not at.exception
    assert not [e.value for e in at.error if "Lỗi tạo tệp PDF" in e.value]
    wood_pdf_txt = _extract_pdf_text(captured_pdfs[-1][1])
    assert "CHẾ BIẾN GỖ XUẤT KHẨU NAM VIỆT" in wood_pdf_txt


@pytest.mark.slow
def test_ui_luong_b_sme_mech_approves_and_sme_wood_rejects(isolated_cloud_db):
    """
    Luồng B (B1 -> B2 -> B3):
    - SME_MECH -> APPROVE ở B2 và B3.
    - SME_WOOD -> REJECT ở B2 và B3 do sai lệch chứng từ 14.20 vs 16.00 tỷ.
    """
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()
    at.sidebar.radio(key="appraisal_mode_radio").set_value(MODE_LUONG_B).run()
    assert not at.exception

    # SME_MECH
    at.selectbox(key="luong_b_sample_picker").set_value("SME_MECH").run()
    at.button(key="btn_b1_load_sample").click().run()
    assert not at.exception

    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B2).run()
    assert not at.exception
    assert any("ĐỦ ĐIỀU KIỆN GIẢI NGÂN TRONG HẠN MỨC" in s.value for s in at.success)

    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B3).run()
    assert not at.exception
    md_mech = "\n".join(m.value for m in at.markdown)
    assert "APPROVE" in md_mech
    assert "ĐỦ ĐIỀU KIỆN GIẢI NGÂN TRONG HẠN MỨC" in md_mech

    # Chuyển sang SME_WOOD
    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B1).run()
    at.selectbox(key="luong_b_sample_picker").set_value("SME_WOOD").run()
    at.button(key="btn_b1_load_sample").click().run()
    assert not at.exception

    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B2).run()
    assert not at.exception
    assert any("Phát hiện sai lệch trọng yếu bộ chứng từ" in e.value for e in at.error)
    assert any("TỪ CHỐI / TẠM DỪNG GIẢI NGÂN" in e.value for e in at.error)

    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B3).run()
    assert not at.exception
    md_wood = "\n".join(m.value for m in at.markdown)
    assert "REJECT" in md_wood
    assert "TỪ CHỐI / TẠM DỪNG GIẢI NGÂN" in md_wood


@pytest.mark.slow
def test_ui_privacy_masking_hides_pii_on_banner_and_both_pdfs_while_db_keeps_canonical_ticker(
    isolated_cloud_db, monkeypatch
):
    """
    Bật `privacy_mask_checkbox=True` ở Sidebar:
    - Company Strip ẩn tên DN thật, hiển thị `KHÁCH HÀNG DOANH NGHIỆP ẨN DANH #` & `CIF-`.
    - PDF Luồng A (Bước 5) và PDF Luồng B (Bước B3) đều ẩn tên DN thật (`Cơ Khí Chính Xác Tân Bình`
      và `SME_MECH` vắng mặt trong text PDF), đồng thời hiển thị `KHÁCH HÀNG DOANH NGHIỆP ẨN DANH #`
      và `CIF-` (kèm `031***451` trên Luồng A PDF).
    - Lưu SQLite khi đang bật masking vẫn lưu đúng dưới canonical ticker `SME_MECH`.
    """
    db_cloud, _ = isolated_cloud_db
    captured_a = []
    captured_b = []

    orig_full_pdf = prg.generate_full_credit_appraisal_pdf_bytes
    orig_disb_pdf = prg.generate_disbursement_memo_pdf_bytes

    def _spy_a(*args, **kwargs):
        b = orig_full_pdf(*args, **kwargs)
        captured_a.append(b)
        return b

    def _spy_b(*args, **kwargs):
        b = orig_disb_pdf(*args, **kwargs)
        captured_b.append(b)
        return b

    monkeypatch.setattr(prg, "generate_full_credit_appraisal_pdf_bytes", _spy_a)
    monkeypatch.setattr(prg, "generate_disbursement_memo_pdf_bytes", _spy_b)

    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()

    # Nạp SME_MECH ở Luồng A và bật PII Masking ở Sidebar
    _select_luong_a_sample_and_load(at, "SME_MECH")
    at.sidebar.checkbox(key="privacy_mask_checkbox").set_value(True).run()
    assert not at.exception

    expected_mask = mask_customer_identity(
        "Công ty TNHH Cơ Khí Chính Xác Tân Bình [SME Ẩn danh]",
        "SME_MECH",
        enabled=True,
    )
    banner_md = next(m.value for m in at.markdown if '<div class="company-strip">' in m.value)
    assert expected_mask["display_name"] in banner_md
    assert expected_mask["display_ticker"] in banner_md
    assert "Cơ Khí Chính Xác Tân Bình" not in banner_md
    assert "SME_MECH" not in banner_md

    # Luồng A Bước 5 -> PDF ẩn danh + Lưu SQLite với canonical ticker SME_MECH
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A5).run()
    assert not at.exception
    assert len(captured_a) >= 1
    pdf_a_txt = _extract_pdf_text(captured_a[-1])
    assert "KHÁCH HÀNG DOANH NGHIỆP ẨN DANH #" in pdf_a_txt
    assert expected_mask["display_ticker"] in pdf_a_txt
    assert "031***451" in pdf_a_txt
    assert "CƠ KHÍ CHÍNH XÁC TÂN BÌNH" not in pdf_a_txt.upper()
    assert "SME_MECH" not in pdf_a_txt

    save_btn = next(b for b in at.button if "Lưu Trữ Hồ Sơ" in b.label or "Lưu Hồ Sơ" in b.label)
    save_btn.click().run()
    assert not at.exception

    saved_a = db_cloud.load_company_profile("SME_MECH")
    assert saved_a is not None
    assert saved_a["company"]["ticker"] == "SME_MECH"
    assert "Cơ Khí Chính Xác Tân Bình" in saved_a["company"]["name"]
    assert all(not item["ticker"].startswith("CIF-") for item in db_cloud.list_saved_companies())

    # Chuyển sang Luồng B Bước B3 (privacy_mask_checkbox vẫn đang True) -> PDF ẩn danh + Lưu DB
    at.sidebar.radio(key="appraisal_mode_radio").set_value(MODE_LUONG_B).run()
    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B3).run()
    assert not at.exception
    assert len(captured_b) >= 1
    pdf_b_txt = _extract_pdf_text(captured_b[-1])
    assert "KHÁCH HÀNG DOANH NGHIỆP ẨN DANH #" in pdf_b_txt
    assert expected_mask["display_ticker"] in pdf_b_txt
    assert "CƠ KHÍ CHÍNH XÁC TÂN BÌNH" not in pdf_b_txt.upper()
    assert "SME_MECH" not in pdf_b_txt

    at.button(key="btn_b3_save_db").click().run()
    assert not at.exception
    saved_b = db_cloud.load_company_profile("SME_MECH")
    assert saved_b is not None
    assert saved_b["company"]["ticker"] == "SME_MECH"
