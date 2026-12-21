# -*- coding: utf-8 -*-
"""
test_phase2_scenarios.py
------------------------
Kiểm thử QA độc lập & Kịch bản biên cho Giai đoạn 2 (Phase 2: Phân luồng KH Mới vs KH Hiện Hữu đã có HĐTD):
1. `extract_contract_from_uploaded_bytes`: JSON hợp lệ (phẳng & lồng), JSON lỗi/sai cấu trúc, fallback PDF, số âm/cực đoan.
2. `evaluate_disbursement_request`: APPROVE, REJECT (vượt hạn mức, vượt trần kỳ hạn KUNN, CIC xấu, TSBĐ không hợp lệ, <= 0),
   CONDITIONAL (LTV > cam kết, nợ thuế, dòng tiền chưa về, Altman Z' < 1.10), và độ ưu tiên REJECT > CONDITIONAL.
3. `generate_disbursement_memo_pdf_bytes`: ký tự đặc biệt XML (&, <, >) ở tên DN, nhà cung cấp, mục đích, ghi chú cán bộ,
   và qua cả 3 trạng thái APPROVE / CONDITIONAL / REJECT + chu kỳ mặt hàng & chứng từ.
4. Headless Streamlit `AppTest` E2E cho Luồng B:
   - Guardrail chặn B2 & B3 khi chưa nạp khách hàng, trong khi B1 cho phép nạp KH mẫu (FPT / HPG).
   - Toàn trình B1 -> B2 -> B3: sửa hạn mức/dư nợ ở B1 cập nhật hạn mức khả dụng ở B2; bỏ tích CIC hoặc vượt hạn mức ở B2
     kích hoạt REJECT; lưu ở B3 ghi nhận `credit_contract` và `disbursement_request` vào SQLite;
     chuyển đổi qua lại Luồng A <-> Luồng B giữ nguyên trạng thái không gây ValueError widget;
     đổi khách hàng ở B1 xóa sạch state widget cũ.
   - Kịch bản biên: `outstanding > approved_limit` và giá trị biên từ `extract_contract_from_uploaded_bytes`.
"""

import copy
import json
import os
import fitz  # PyMuPDF
import pytest
from streamlit.testing.v1 import AppTest

import pdf_report_generator as prg
from src.core.disbursement_engine import (
    DEFAULT_CREDIT_CONTRACT,
    DEFAULT_DISBURSEMENT_REQUEST,
    evaluate_disbursement_request,
    extract_contract_from_uploaded_bytes,
    get_default_contract_for_ticker,
)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STREAMLIT_APP_PATH = os.path.join(ROOT_DIR, "streamlit_app.py")

MODE_LUONG_A = "Luồng A: Cấp Hạn Mức Mới (KH Mới)"
MODE_LUONG_B = "Luồng B: Giải Ngân Theo HĐTD (KH Hiện Hữu)"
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


# ---------------------------------------------------------------------------
# 1. UNIT TESTS: extract_contract_from_uploaded_bytes & get_default_contract
# ---------------------------------------------------------------------------
def test_get_default_contract_for_ticker_known_and_unknown():
    fpt = get_default_contract_for_ticker("fpt")
    assert fpt["contract_no"] == "HĐTD-2026/0101-FPT"
    assert fpt["approved_limit_bil"] == 1500.0

    custom = get_default_contract_for_ticker("abc")
    assert custom["contract_no"] == "HĐTD-2026/0892-ABC"
    assert custom["approved_limit_bil"] == DEFAULT_CREDIT_CONTRACT["approved_limit_bil"]


def test_extract_contract_valid_json_flat_and_nested():
    flat_payload = {
        "contract_no": "HĐTD-2026/999-VNM",
        "approved_limit_bil": 800.0,
        "outstanding_bil": 250.0,
        "collateral_locked_bil": 1100.0,
        "committed_ltv_pct": 75.0,
        "max_kunn_months": 9,
        "collateral_desc": "Kho lạnh & Dây chuyền đóng gói",
    }
    res_flat = extract_contract_from_uploaded_bytes(
        "hdtd_vnm.json", json.dumps(flat_payload).encode("utf-8"), ticker="VNM"
    )
    assert res_flat["contract_no"] == "HĐTD-2026/999-VNM"
    assert res_flat["approved_limit_bil"] == 800.0
    assert res_flat["outstanding_bil"] == 250.0
    assert res_flat["collateral_locked_bil"] == 1100.0
    assert res_flat["committed_ltv_pct"] == 75.0
    assert res_flat["max_kunn_months"] == 9
    assert res_flat["collateral_desc"] == "Kho lạnh & Dây chuyền đóng gói"

    nested_payload = {"credit_contract": {"contract_no": "HĐTD-NESTED-01", "approved_limit_bil": 450.5}}
    res_nested = extract_contract_from_uploaded_bytes(
        "nested.JSON", json.dumps(nested_payload).encode("utf-8"), ticker="FPT"
    )
    assert res_nested["contract_no"] == "HĐTD-NESTED-01"
    assert res_nested["approved_limit_bil"] == 450.5
    # Các trường không có trong JSON giữ nguyên mặc định của FPT
    assert res_nested["outstanding_bil"] == 620.0


@pytest.mark.parametrize(
    "filename,raw_bytes",
    [
        ("corrupt.json", b"{not valid json!!!"),
        ("bad_utf8.json", b"\xff\xfe\xfd"),
        ("list.json", b"[1, 2, 3]"),
        ("null_wrapper.json", b'{"credit_contract": null}'),
        ("bad_types.json", b'{"approved_limit_bil": "not_a_number"}'),
    ],
)
def test_extract_contract_malformed_json_never_crashes(filename, raw_bytes):
    res = extract_contract_from_uploaded_bytes(filename, raw_bytes, ticker="HPG")
    assert isinstance(res, dict)
    assert res["contract_no"] == "HĐTD-2026/0319-HPG"
    assert res["approved_limit_bil"] == 2500.0
    assert filename in res["collateral_desc"]


def test_extract_contract_pdf_fallback():
    res = extract_contract_from_uploaded_bytes("HDTD_Scan_2026.pdf", b"%PDF-1.4 fake bytes", ticker="FPT")
    assert res["contract_no"] == "HĐTD-2026/0101-FPT"
    assert "(Trích xuất từ HDTD_Scan_2026.pdf)" in res["collateral_desc"]


def test_extract_contract_negative_and_extreme_numbers_clamped():
    extreme_payload = {
        "approved_limit_bil": -500.0,
        "outstanding_bil": -120.0,
        "collateral_locked_bil": -50.0,
        "committed_ltv_pct": 150.0,
        "max_kunn_months": 99,
    }
    res = extract_contract_from_uploaded_bytes(
        "extreme.json", json.dumps(extreme_payload).encode("utf-8"), ticker="DN"
    )
    assert res["approved_limit_bil"] == 0.0
    assert res["outstanding_bil"] == 0.0
    assert res["collateral_locked_bil"] == 0.0
    assert res["committed_ltv_pct"] == 100.0
    assert res["max_kunn_months"] == 36

    low_payload = {"committed_ltv_pct": -10.0, "max_kunn_months": 0}
    res_low = extract_contract_from_uploaded_bytes(
        "low.json", json.dumps(low_payload).encode("utf-8"), ticker="DN"
    )
    assert res_low["committed_ltv_pct"] == 10.0
    assert res_low["max_kunn_months"] == 1


# ---------------------------------------------------------------------------
# 2. UNIT TESTS: evaluate_disbursement_request
# ---------------------------------------------------------------------------
def _base_contract(**overrides):
    c = copy.deepcopy(DEFAULT_CREDIT_CONTRACT)
    c.update(overrides)
    return c


def _base_request(**overrides):
    r = copy.deepcopy(DEFAULT_DISBURSEMENT_REQUEST)
    r.update(overrides)
    return r


def test_evaluate_disbursement_approve_within_limit():
    # approved=300, outstanding=120 => available=180; req=65, months=5 <= 6; collat=400 => post_ltv=185/400=46.25% <= 80%
    res = evaluate_disbursement_request(
        contract=_base_contract(),
        request=_base_request(),
        dynamic_metrics={"ews": {"Altman_Z_Prime": {"score": 3.5}}},
    )
    assert res["decision"] == "APPROVE"
    assert res["available_limit_bil"] == 180.0
    assert res["new_outstanding_bil"] == 185.0
    assert res["remaining_after_bil"] == 115.0
    assert res["post_ltv_pct"] == 46.2  # round(185/400*100, 1) -> 46.2
    assert res["reasons_block"] == []
    assert res["reasons_warn"] == []


def test_evaluate_disbursement_reject_exceeds_available_limit():
    res = evaluate_disbursement_request(
        contract=_base_contract(approved_limit_bil=300.0, outstanding_bil=250.0),
        request=_base_request(disbursement_amount_bil=65.0),
    )
    assert res["decision"] == "REJECT"
    assert res["available_limit_bil"] == 50.0
    assert any("VƯỢT hạn mức còn khả dụng" in r for r in res["reasons_block"])


def test_evaluate_disbursement_reject_zero_or_outstanding_above_limit():
    res_zero = evaluate_disbursement_request(
        contract=_base_contract(),
        request=_base_request(disbursement_amount_bil=0.0),
    )
    assert res_zero["decision"] == "REJECT"
    assert any("lớn hơn 0" in r for r in res_zero["reasons_block"])

    # Dư nợ hiện tại > hạn mức được duyệt & TSBĐ = 0 không gây ZeroDivisionError
    res_over = evaluate_disbursement_request(
        contract=_base_contract(approved_limit_bil=0.0, outstanding_bil=100.0, collateral_locked_bil=0.0),
        request=_base_request(disbursement_amount_bil=10.0),
    )
    assert res_over["decision"] == "REJECT"
    assert res_over["utilization_pct"] == 999.9
    assert res_over["post_ltv_pct"] == 999.9


def test_evaluate_disbursement_reject_exceeds_kunn_tenor_cap():
    res = evaluate_disbursement_request(
        contract=_base_contract(max_kunn_months=6),
        request=_base_request(requested_kunn_months=7),
    )
    assert res["decision"] == "REJECT"
    assert any("vượt trần tối đa" in r for r in res["reasons_block"])


@pytest.mark.parametrize(
    "flag_name,expected_substr",
    [
        ("chk_cic_clean", "CIC"),
        ("chk_collateral_valid", "Tài sản bảo đảm"),
    ],
)
def test_evaluate_disbursement_reject_hard_compliance_flags(flag_name, expected_substr):
    res = evaluate_disbursement_request(
        contract=_base_contract(),
        request=_base_request(**{flag_name: False}),
    )
    assert res["decision"] == "REJECT"
    assert any(expected_substr in r for r in res["reasons_block"])


def test_evaluate_disbursement_conditional_triggers():
    # 1. post_ltv > committed_ltv (120 + 65 = 185 / 200 = 92.5% > 80%)
    res_ltv = evaluate_disbursement_request(
        contract=_base_contract(collateral_locked_bil=200.0, committed_ltv_pct=80.0),
        request=_base_request(),
    )
    assert res_ltv["decision"] == "CONDITIONAL"
    assert any("LTV" in r for r in res_ltv["reasons_warn"])

    # 2. chk_tax_clean=False
    res_tax = evaluate_disbursement_request(
        contract=_base_contract(),
        request=_base_request(chk_tax_clean=False),
    )
    assert res_tax["decision"] == "CONDITIONAL"
    assert any("nợ thuế" in r for r in res_tax["reasons_warn"])

    # 3. chk_cashflow_routed=False
    res_cf = evaluate_disbursement_request(
        contract=_base_contract(),
        request=_base_request(chk_cashflow_routed=False),
    )
    assert res_cf["decision"] == "CONDITIONAL"
    assert any("dòng tiền" in r for r in res_cf["reasons_warn"])

    # 4. Altman Z' < 1.10
    res_ews = evaluate_disbursement_request(
        contract=_base_contract(),
        request=_base_request(),
        dynamic_metrics={"ews": {"Altman_Z_Prime": {"score": 0.95}}},
    )
    assert res_ews["decision"] == "CONDITIONAL"
    assert any("Altman Z'-Score" in r for r in res_ews["reasons_warn"])


def test_evaluate_disbursement_reject_overrides_conditional():
    res = evaluate_disbursement_request(
        contract=_base_contract(collateral_locked_bil=150.0, committed_ltv_pct=70.0),
        request=_base_request(chk_cic_clean=False, chk_tax_clean=False),
        dynamic_metrics={"ews": {"Altman_Z_Prime": {"score": 0.8}}},
    )
    assert res["decision"] == "REJECT"
    assert len(res["reasons_block"]) >= 1
    assert len(res["reasons_warn"]) >= 2


# ---------------------------------------------------------------------------
# 3. UNIT TESTS: generate_disbursement_memo_pdf_bytes (XML ESCAPE & 3 STATES)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("scenario", ["APPROVE", "CONDITIONAL", "REJECT"])
def test_generate_disbursement_memo_pdf_xml_chars_and_all_decisions(scenario):
    contract = _base_contract(
        contract_no="HĐTD-2026/<01>&A",
        collateral_desc="Kho & Nhà xưởng <KCN> > 5000m2",
    )
    request = _base_request(
        kunn_no="KUNN-<2026>&01",
        beneficiary_supplier="Công ty A & B <Holdings> > Global",
        disbursement_purpose="Mua NVL thép < 10mm & phụ gia > chuẩn EU",
        officer_note="Kiểm soát chặt tỷ lệ LTV < 75% & DSCR > 1.25x trước giải ngân.",
    )
    if scenario == "CONDITIONAL":
        request["chk_tax_clean"] = False
        contract["collateral_locked_bil"] = 200.0
    elif scenario == "REJECT":
        request["chk_cic_clean"] = False
        request["disbursement_amount_bil"] = 500.0

    eval_res = evaluate_disbursement_request(contract=contract, request=request)
    assert eval_res["decision"] == scenario

    pdf_bytes = prg.generate_disbursement_memo_pdf_bytes(
        company_name="CTCP Thương Mại A & B <VN>",
        ticker="A&B<1>",
        industry="Sản xuất & Xuất khẩu > Thép",
        contract=contract,
        request=request,
        eval_result=eval_res,
        operator_name="Nguyễn Văn A <CBTD & KS>",
        product_cycles=[
            {
                "product_name": "Thép cuộn <A> & Hợp kim > 2mm",
                "days_raw_material": 20,
                "days_wip": 15,
                "days_finished_goods": 10,
                "days_collection": 45,
            }
        ],
        voucher_checks=[
            {
                "stage": "Đầu vào NVL <1>",
                "doc_ref": "HĐGTGT #01 & PO > 10 tỷ",
                "book_amount_bil": 65.0,
                "doc_amount_bil": 65.0,
            }
        ],
    )
    text = _extract_pdf_text(pdf_bytes)
    assert "CTCP Thương Mại A & B <VN>" in text
    assert "Công ty A & B <Holdings> > Global" in text
    assert "Mua NVL thép < 10mm & phụ gia > chuẩn EU" in text
    assert "Kiểm soát chặt tỷ lệ LTV < 75% & DSCR > 1.25x" in text
    assert eval_res["decision_label"] in text


# ---------------------------------------------------------------------------
# 4. HEADLESS STREAMLIT APPTEST E2E FOR LUỒNG B & MODE SWITCHING
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_ui_luong_b_guardrail_and_sample_load(isolated_cloud_db):
    """Chuyển sang Luồng B trước khi nạp KH: B2 & B3 bị chặn sạch sẽ; B1 cho phép nạp FPT."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    # Chuyển sidebar sang Luồng B
    at.sidebar.radio(key="appraisal_mode_radio").set_value(MODE_LUONG_B).run()
    assert not at.exception
    assert at.session_state["profile_loaded"] is False

    # Chuyển sang B2 khi chưa có KH -> hiện guardrail warning, không crash
    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B2).run()
    assert not at.exception
    assert any("chưa chọn Khách hàng hiện hữu" in w.value for w in at.warning)

    # Chuyển sang B3 khi chưa có KH -> hiện guardrail warning, không crash
    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B3).run()
    assert not at.exception
    assert any("chưa chọn Khách hàng hiện hữu" in w.value for w in at.warning)

    # Quay lại B1 và nạp nhanh khách hàng mẫu FPT
    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B1).run()
    assert not at.exception
    at.button(key="btn_b1_load_sample").click().run()
    assert not at.exception
    assert at.session_state["profile_loaded"] is True
    assert at.session_state["active_company"]["ticker"] == "FPT"
    assert at.session_state["underwriting_inputs"]["credit_contract"]["contract_no"] == "HĐTD-2026/0101-FPT"


@pytest.mark.slow
def test_ui_luong_b_full_flow_b1_b2_b3_sqlite_and_mode_switch(isolated_cloud_db):
    """
    Toàn trình B1 -> B2 -> B3 + Lưu SQLite + Chuyển Luồng A <-> Luồng B + Đổi khách hàng ở B1:
    1. Nạp FPT ở B1, chỉnh hạn mức=1000, dư nợ=700 (khả dụng=300).
    2. Sang B2: kiểm tra giải ngân 200 -> APPROVE; vượt 350 -> REJECT; hạ lại 200 & bỏ tích CIC -> REJECT;
       tích lại CIC -> APPROVE.
    3. Sang B3: nhập officer_note, tạo PDF không lỗi, bấm Lưu vào CSDL -> kiểm tra SQLite lưu đúng
       credit_contract & disbursement_request.
    4. Chuyển Luồng B -> Luồng A (qua Bước 5) -> Luồng B: dữ liệu HĐTD & giải ngân giữ nguyên không ValueError.
    5. Đổi sang khách hàng HPG ở B1: widget & state cũ của FPT không rò rỉ sang HPG.
    """
    db_cloud, _ = isolated_cloud_db
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()

    # 1. Vào Luồng B, nạp FPT
    at.sidebar.radio(key="appraisal_mode_radio").set_value(MODE_LUONG_B).run()
    at.button(key="btn_b1_load_sample").click().run()
    assert not at.exception

    # Sửa hạn mức & dư nợ tại B1
    at.number_input(key="luong_b_c_app").set_value(1000.0).run()
    at.number_input(key="luong_b_c_out").set_value(700.0).run()
    assert not at.exception
    assert at.session_state["underwriting_inputs"]["credit_contract"]["approved_limit_bil"] == 1000.0
    assert at.session_state["underwriting_inputs"]["credit_contract"]["outstanding_bil"] == 700.0

    # 2. Chuyển sang B2: kiểm tra phản ánh hạn mức khả dụng (300 tỷ)
    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B2).run()
    assert not at.exception

    # Đề xuất 200 <= 300 => APPROVE
    at.text_input(key="luong_b_kunn_no").set_value("KUNN-FPT-QA-01").run()
    at.number_input(key="luong_b_req_amt").set_value(200.0).run()
    assert not at.exception
    assert any("ĐỦ ĐIỀU KIỆN GIẢI NGÂN" in s.value for s in at.success)

    # Vượt hạn mức 350 > 300 => REJECT
    at.number_input(key="luong_b_req_amt").set_value(350.0).run()
    assert not at.exception
    assert any("TỪ CHỐI / TẠM DỪNG GIẢI NGÂN" in e.value for e in at.error)

    # Hạ lại 200 nhưng bỏ tích CIC => REJECT
    at.number_input(key="luong_b_req_amt").set_value(200.0).run()
    at.checkbox(key="luong_b_chk_cic").set_value(False).run()
    assert not at.exception
    assert any("phát sinh cảnh báo CIC mới" in e.value for e in at.error)

    # Tích lại CIC => APPROVE
    at.checkbox(key="luong_b_chk_cic").set_value(True).run()
    assert not at.exception
    assert any("ĐỦ ĐIỀU KIỆN GIẢI NGÂN" in s.value for s in at.success)

    # 3. Chuyển sang B3: nhập ghi chú & Lưu CSDL SQLite
    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B3).run()
    assert not at.exception
    note_text = "Kiểm soát hóa đơn đầu vào < 50 tỷ & đối chiếu sao kê."
    at.text_area(key="luong_b_officer_note").set_value(note_text).run()
    assert not at.exception
    assert not [e.value for e in at.error if "Lỗi tạo tệp PDF" in e.value]

    at.button(key="btn_b3_save_db").click().run()
    assert not at.exception

    saved_fpt = db_cloud.load_company_profile("FPT")
    assert saved_fpt is not None
    assert saved_fpt["underwriting_inputs"]["credit_contract"]["approved_limit_bil"] == 1000.0
    assert saved_fpt["underwriting_inputs"]["credit_contract"]["outstanding_bil"] == 700.0
    assert saved_fpt["underwriting_inputs"]["disbursement_request"]["kunn_no"] == "KUNN-FPT-QA-01"
    assert saved_fpt["underwriting_inputs"]["disbursement_request"]["disbursement_amount_bil"] == 200.0
    assert saved_fpt["underwriting_inputs"]["disbursement_request"]["officer_note"] == note_text

    # 4. Chuyển Luồng B -> Luồng A (qua Bước 5) -> quay lại Luồng B
    at.sidebar.radio(key="appraisal_mode_radio").set_value(MODE_LUONG_A).run()
    assert not at.exception
    assert at.session_state["active_company"]["ticker"] == "FPT"

    at.segmented_control(key="workflow_stepper_control").set_value("5. Nhu Cầu Vay Vốn & Tờ Trình").run()
    assert not at.exception

    at.sidebar.radio(key="appraisal_mode_radio").set_value(MODE_LUONG_B).run()
    assert not at.exception
    assert at.session_state["underwriting_inputs"]["credit_contract"]["approved_limit_bil"] == 1000.0
    assert at.session_state["underwriting_inputs"]["credit_contract"]["outstanding_bil"] == 700.0
    assert at.session_state["underwriting_inputs"]["disbursement_request"]["kunn_no"] == "KUNN-FPT-QA-01"
    assert at.number_input(key="luong_b_c_app").value == 1000.0

    # 5. Đổi sang khách hàng mẫu HPG ở B1 -> không rò rỉ state của FPT
    at.selectbox(key="luong_b_sample_picker").set_value("HPG").run()
    at.button(key="btn_b1_load_sample").click().run()
    assert not at.exception
    assert at.session_state["active_company"]["ticker"] == "HPG"
    assert at.session_state["underwriting_inputs"]["credit_contract"]["contract_no"] == "HĐTD-2026/0319-HPG"
    assert at.number_input(key="luong_b_c_app").value == 2500.0
    assert at.session_state["underwriting_inputs"]["disbursement_request"]["kunn_no"] == "KUNN-HPG-2026-11"
    assert at.session_state["underwriting_inputs"]["disbursement_request"]["officer_note"] == ""


@pytest.mark.slow
def test_ui_luong_b_outstanding_exceeds_approved_limit_no_crash(isolated_cloud_db):
    """Trong B1 cho phép dư nợ > hạn mức đã duyệt mà không crash widget; B2 kết luận REJECT."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()
    at.sidebar.radio(key="appraisal_mode_radio").set_value(MODE_LUONG_B).run()
    at.button(key="btn_b1_load_sample").click().run()

    at.number_input(key="luong_b_c_app").set_value(200.0).run()
    at.number_input(key="luong_b_c_out").set_value(350.0).run()
    assert not at.exception

    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B2).run()
    assert not at.exception
    assert any("TỪ CHỐI / TẠM DỪNG GIẢI NGÂN" in e.value for e in at.error)


@pytest.mark.slow
def test_ui_luong_b_extracted_zero_limit_widget_bounds(isolated_cloud_db):
    """
    Kịch bản biên: `extract_contract_from_uploaded_bytes` chuẩn hóa approved_limit_bil âm về 0.0,
    trong khi widget `luong_b_c_app` có min_value=1.0 -> kiểm tra không bị crash ValueError.
    """
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()

    extracted = extract_contract_from_uploaded_bytes(
        "zero_limit.json", b'{"approved_limit_bil": -50.0}', ticker="FPT"
    )
    assert extracted["approved_limit_bil"] == 0.0

    # Thiết lập hồ sơ có approved_limit_bil = 0.0 trước khi mở Luồng B để kiểm tra khởi tạo min_value/value của widget B1
    at.session_state["profile_loaded"] = True
    at.session_state["active_company"] = {"name": "CTCP FPT", "ticker": "FPT", "industry": "CNTT", "age": 15, "quant_score": 89.2}
    uw_copy = copy.deepcopy(at.session_state["underwriting_inputs"])
    uw_copy["credit_contract"] = extracted
    at.session_state["underwriting_inputs"] = uw_copy

    at.sidebar.radio(key="appraisal_mode_radio").set_value(MODE_LUONG_B).run()
    assert not at.exception
    assert at.number_input(key="luong_b_c_app").value == 0.0
