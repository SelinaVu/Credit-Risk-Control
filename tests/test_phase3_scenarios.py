# -*- coding: utf-8 -*-
"""
test_phase3_scenarios.py
------------------------
Kiểm thử QA độc lập & Kịch bản biên cho Giai đoạn 3 (Phase 3: Chu kỳ SXKD từng mặt hàng & Tự động đối chiếu Bộ chứng từ):
1. `analyze_product_cycles`:
   - Đa mặt hàng không đồng nhất (30 ngày quay vòng nhanh vs 150 ngày quay vòng chậm): kiểm tra min, max, spread, weighted_cycle_days, total_allocated_bil.
   - Lệch kế hoạch trả nợ (`repayment_plan_days`) vs lệch trần kỳ hạn KUNN (`kunn_tenor_months * 30`).
   - Dữ liệu rỗng / None / NaN / Inf / âm / boolean / thiếu khóa.
2. `reconcile_vouchers`:
   - Khớp chính xác, ngưỡng dung sai tuyệt đối <= 0.05 tỷ, lệch nhẹ 2%-5% (MINOR_DIFF), lệch trọng yếu > 5% (CRITICAL_MISMATCH).
   - Biên book_amount_bil = 0.0 với doc_amount_bil != 0.0 (không ZeroDivisionError).
   - Kiểm soát trần giải ngân `enforce_disbursement_cap=True` vs `False`.
   - Dữ liệu rỗng / None / NaN / âm / boolean.
3. `parse_uploaded_vouchers_bytes`:
   - JSON list phẳng, JSON lồng `{"voucher_checks": [...]}`, CSV chuẩn UTF-8-BOM (`utf-8-sig`).
   - JSON hỏng / non-UTF8 / phần mở rộng không hỗ trợ (.pdf, .xlsx) -> trả về `[]` an toàn.
4. Tích hợp `evaluate_disbursement_request` & `generate_disbursement_memo_pdf_bytes`:
   - Lệch trọng yếu chứng từ kích hoạt `REJECT`.
   - Chu kỳ mặt hàng > kỳ hạn KUNN + 15 ngày kích hoạt `CONDITIONAL` (và ranh giới == +15 ngày không cảnh báo).
   - PDF Mục II & III: cộng đủ 5 khâu bao gồm `days_selling`, xử lý ký tự đặc biệt XML (`&`, `<`, `>`).
5. Headless Streamlit `AppTest` E2E:
   - Luồng A Bước 2 (Tab 2.2): hiển thị bảng chu kỳ & chứng từ; sửa `voucher_checks` lệch > 5% hiện `st.error`;
     sửa `product_cycles` vượt hạn trả nợ hiện `st.warning`.
   - Luồng B B1 -> B2 -> B3: lệch chứng từ kích hoạt `REJECT` ở cả B2 và B3.
   - Luồng B nhảy thẳng B1 -> B3 (không mở B2): lệch chứng từ trong `voucher_checks` vẫn phải kích hoạt `REJECT` ở B3.
   - Lưu SQLite ở B3 bảo toàn `product_cycles` và `voucher_checks`.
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
)
from src.core.product_cycle_engine import (
    DEFAULT_PRODUCT_CYCLES,
    DEFAULT_VOUCHER_CHECKS,
    analyze_product_cycles,
    parse_uploaded_vouchers_bytes,
    reconcile_vouchers,
)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STREAMLIT_APP_PATH = os.path.join(ROOT_DIR, "streamlit_app.py")

MODE_LUONG_A = "Luồng A: Cấp Hạn Mức Mới (KH Mới)"
MODE_LUONG_B = "Luồng B: Giải Ngân Theo HĐTD (KH Hiện Hữu)"
STEP_A2 = "2. Rà Soát Tài Chính & CCC"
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


def _base_contract(**overrides):
    c = copy.deepcopy(DEFAULT_CREDIT_CONTRACT)
    c.update(overrides)
    return c


def _base_request(**overrides):
    r = copy.deepcopy(DEFAULT_DISBURSEMENT_REQUEST)
    r.update(overrides)
    return r


# ---------------------------------------------------------------------------
# 1. UNIT TESTS: analyze_product_cycles
# ---------------------------------------------------------------------------
def test_analyze_product_cycles_heterogeneous_items():
    """Hai mặt hàng 30 ngày và 150 ngày -> không bị trung bình cộng che lấp, tính đúng min/max/spread/weighted."""
    cycles = [
        {
            "product_name": "Hàng quay vòng nhanh",
            "supplier_name": "NCC A",
            "days_raw_material": 5,
            "days_wip": 5,
            "days_finished_goods": 5,
            "days_selling": 5,
            "days_collection": 10,
            "disbursement_allocated_bil": 20.0,
            "repayment_plan_days": 60,
        },
        {
            "product_name": "Hàng đơn hàng chậm",
            "supplier_name": "NCC B",
            "days_raw_material": 30,
            "days_wip": 40,
            "days_finished_goods": 20,
            "days_selling": 10,
            "days_collection": 50,
            "disbursement_allocated_bil": 60.0,
            "repayment_plan_days": 180,
        },
    ]
    res = analyze_product_cycles(cycles, kunn_tenor_months=6)  # kunn_days = 180
    assert res["min_cycle_days"] == 30.0
    assert res["max_cycle_days"] == 150.0
    assert res["cycle_spread_days"] == 120.0
    assert res["total_allocated_bil"] == 80.0
    # weighted = (30*20 + 150*60) / 80 = 9600 / 80 = 120.0
    assert res["weighted_cycle_days"] == 120.0
    assert res["all_repayment_aligned"] is True
    assert res["mismatched_products"] == []


def test_analyze_product_cycles_repayment_plan_vs_kunn_tenor_cap():
    """Phân biệt lệch kế hoạch trả nợ riêng của mặt hàng và lệch trần kỳ hạn KUNN."""
    # Trường hợp 1: Vượt repayment_plan_days (90) dù nằm trong kỳ hạn KUNN (6 tháng = 180 ngày)
    c1 = [
        {
            "product_name": "Sản phẩm X",
            "days_raw_material": 25,
            "days_wip": 30,
            "days_finished_goods": 15,
            "days_selling": 10,
            "days_collection": 30,  # tổng = 110 ngày
            "disbursement_allocated_bil": 50.0,
            "repayment_plan_days": 90,
        }
    ]
    res1 = analyze_product_cycles(c1, kunn_tenor_months=6)
    assert res1["all_repayment_aligned"] is False
    assert res1["items"][0]["total_cycle_days"] == 110.0
    assert res1["items"][0]["gap_days"] == 20.0
    assert "90 ngày" in res1["mismatched_products"][0]

    # Trường hợp 2: Nằm trong repayment_plan_days (180), nhưng vượt trần kỳ hạn KUNN (3 tháng = 90 ngày)
    c2 = [
        {
            "product_name": "Sản phẩm Y",
            "days_raw_material": 25,
            "days_wip": 30,
            "days_finished_goods": 15,
            "days_selling": 10,
            "days_collection": 30,  # tổng = 110 ngày
            "disbursement_allocated_bil": 50.0,
            "repayment_plan_days": 180,
        }
    ]
    res2 = analyze_product_cycles(c2, kunn_tenor_months=3)  # kunn_days = 90
    assert res2["all_repayment_aligned"] is False
    assert res2["items"][0]["gap_days"] == 20.0
    assert "90 ngày" in res2["mismatched_products"][0]


def test_analyze_product_cycles_empty_none_and_malformed_values():
    """Xử lý an toàn None, danh sách rỗng, NaN, Inf, số âm, boolean, chuỗi lỗi."""
    for empty_in in (None, []):
        res_empty = analyze_product_cycles(empty_in, kunn_tenor_months=6)
        assert res_empty["items"] == []
        assert res_empty["total_allocated_bil"] == 0.0
        assert res_empty["max_cycle_days"] == 0.0
        assert res_empty["min_cycle_days"] == 0.0
        assert res_empty["all_repayment_aligned"] is True

    malformed = [
        {
            "product_name": "",
            "days_raw_material": float("nan"),
            "days_wip": float("inf"),
            "days_finished_goods": -15.0,
            "days_selling": True,
            "days_collection": "not-a-num",
            "disbursement_allocated_bil": -20.0,
            "repayment_plan_days": None,
        }
    ]
    res_mal = analyze_product_cycles(malformed, kunn_tenor_months=True)  # type: ignore[arg-type]
    assert len(res_mal["items"]) == 1
    it = res_mal["items"][0]
    assert it["product_name"] == "Mặt hàng #1"
    assert it["total_cycle_days"] == 0.0
    assert it["disbursement_allocated_bil"] == 0.0
    assert it["repayment_plan_days"] == 90.0
    assert res_mal["all_repayment_aligned"] is True


# ---------------------------------------------------------------------------
# 2. UNIT TESTS: reconcile_vouchers
# ---------------------------------------------------------------------------
def test_reconcile_vouchers_thresholds_exact_tolerance_minor_critical():
    """Kiểm tra đủ 4 mức: khớp 100%, trong dung sai <= 0.05 tỷ, lệch nhẹ (3%), lệch trọng yếu (> 5%)."""
    rows = [
        {"stage": "1. Mua NVL", "doc_type": "HĐ", "doc_ref": "R1", "book_amount_bil": 45.0, "doc_amount_bil": 45.0},
        {"stage": "2. Sản xuất", "doc_type": "PNK", "doc_ref": "R2", "book_amount_bil": 1.00, "doc_amount_bil": 1.05},
        {"stage": "3. Tiêu thụ", "doc_type": "PXK", "doc_ref": "R3", "book_amount_bil": 100.0, "doc_amount_bil": 97.0},
        {"stage": "4. Thu tiền", "doc_type": "SK", "doc_ref": "R4", "book_amount_bil": 100.0, "doc_amount_bil": 90.0},
    ]
    res = reconcile_vouchers(rows)
    assert res["rows"][0]["status"] == "MATCHED"
    # Lệch 0.05 tỷ dù bằng 5.0% của 1.00 tỷ vẫn được coi là MATCHED theo ngưỡng tuyệt đối <= 0.05
    assert res["rows"][1]["status"] == "MATCHED"
    # Lệch 3.0 tỷ / 100 tỷ = 3.0% -> MINOR_DIFF
    assert res["rows"][2]["status"] == "MINOR_DIFF"
    assert res["rows"][2]["diff_pct"] == 3.0
    # Lệch 10.0 tỷ / 100 tỷ = 10.0% -> CRITICAL_MISMATCH
    assert res["rows"][3]["status"] == "CRITICAL_MISMATCH"
    assert res["rows"][3]["diff_pct"] == 10.0

    assert res["is_matched"] is False
    assert res["has_minor_warnings"] is True
    assert len(res["minor_warnings"]) == 1
    assert len(res["critical_mismatches"]) == 1
    assert res["total_book_bil"] == 246.0
    assert res["total_doc_bil"] == 233.05


def test_reconcile_vouchers_zero_book_with_nonzero_doc():
    """Khi book_amount_bil = 0: doc = 0.05 khớp dung sai; doc = 5.0 lệch trọng yếu và không ZeroDivisionError."""
    res_small = reconcile_vouchers(
        [{"stage": "1. Mua NVL", "book_amount_bil": 0.0, "doc_amount_bil": 0.05}]
    )
    assert res_small["rows"][0]["status"] == "MATCHED"
    assert res_small["is_matched"] is True

    res_large = reconcile_vouchers(
        [{"stage": "1. Mua NVL", "book_amount_bil": 0.0, "doc_amount_bil": 5.0}]
    )
    assert res_large["rows"][0]["status"] == "CRITICAL_MISMATCH"
    assert res_large["is_matched"] is False


def test_reconcile_vouchers_enforce_disbursement_cap_flag():
    """Kiểm tra cờ enforce_disbursement_cap=False vs True khi số tiền đề nghị giải ngân vượt chứng từ đầu vào."""
    vouchers = copy.deepcopy(DEFAULT_VOUCHER_CHECKS)  # Stage 1 doc_amount_bil = 45.0 tỷ

    res_no_cap = reconcile_vouchers(
        vouchers,
        requested_disbursement_bil=80.0,
        enforce_disbursement_cap=False,
    )
    assert res_no_cap["input_stage_doc_bil"] == 45.0
    assert res_no_cap["is_matched"] is True

    res_with_cap = reconcile_vouchers(
        vouchers,
        requested_disbursement_bil=80.0,  # > 45 * 1.05 + 0.05 = 47.3
        enforce_disbursement_cap=True,
    )
    assert res_with_cap["is_matched"] is False
    assert any("cao hơn giá trị bộ chứng từ mua hàng đầu vào" in m for m in res_with_cap["critical_mismatches"])


def test_reconcile_vouchers_empty_none_nan_negative_boolean():
    """An toàn với None, [], NaN, Inf, số âm, boolean."""
    assert reconcile_vouchers(None)["is_matched"] is True
    assert reconcile_vouchers([])["rows"] == []

    weird = [
        {
            "stage": None,
            "doc_type": None,
            "doc_ref": None,
            "book_amount_bil": float("nan"),
            "doc_amount_bil": False,
        },
        {
            "stage": "2. Sản xuất",
            "book_amount_bil": -10.0,
            "doc_amount_bil": float("inf"),
        },
    ]
    res = reconcile_vouchers(weird)
    assert len(res["rows"]) == 2
    assert res["rows"][0]["status"] == "MATCHED"
    assert res["rows"][1]["book_amount_bil"] == 0.0
    assert res["rows"][1]["doc_amount_bil"] == 0.0


# ---------------------------------------------------------------------------
# 3. UNIT TESTS: parse_uploaded_vouchers_bytes
# ---------------------------------------------------------------------------
def test_parse_uploaded_vouchers_json_list_and_nested():
    list_payload = [
        {
            "stage": "1. Mua NVL",
            "doc_type": "HĐ GTGT",
            "doc_ref": "HD-001",
            "book_amount_bil": 40.5,
            "doc_amount_bil": 40.5,
        }
    ]
    res_list = parse_uploaded_vouchers_bytes("vouchers.json", json.dumps(list_payload).encode("utf-8"))
    assert len(res_list) == 1
    assert res_list[0]["stage"] == "1. Mua NVL"
    assert res_list[0]["book_amount_bil"] == 40.5

    nested_payload = {
        "voucher_checks": [
            {
                "stage": "4. Thu tiền",
                "doc_type": "Sao kê",
                "doc_ref": "SK-999",
                "book_amount_bil": -5.0,
                "doc_amount_bil": 22.0,
            },
            "non_dict_should_be_ignored",
        ]
    }
    res_nested = parse_uploaded_vouchers_bytes("NESTED.JSON", json.dumps(nested_payload).encode("utf-8"))
    assert len(res_nested) == 1
    assert res_nested[0]["doc_ref"] == "SK-999"
    assert res_nested[0]["book_amount_bil"] == 0.0
    assert res_nested[0]["doc_amount_bil"] == 22.0


def test_parse_uploaded_vouchers_csv_utf8_bom():
    csv_text = (
        "stage,doc_type,doc_ref,book_amount_bil,doc_amount_bil\n"
        "1. Mua nguyên vật liệu,HĐ GTGT,HD-100,50.25,50.25\n"
        "3. Tiêu thụ & Giao hàng,PXK,PXK-200,70.0,62.0\n"
    )
    raw_bom = b"\xef\xbb\xbf" + csv_text.encode("utf-8")
    res = parse_uploaded_vouchers_bytes("bang_ke_chung_tu.CSV", raw_bom)
    assert len(res) == 2
    assert res[0]["stage"] == "1. Mua nguyên vật liệu"
    assert res[0]["book_amount_bil"] == 50.25
    assert res[1]["doc_amount_bil"] == 62.0


@pytest.mark.parametrize(
    "filename,raw_bytes",
    [
        ("corrupt.json", b"{bad json"),
        ("bad_utf8.json", b"\xff\xfe\xfd"),
        ("bad_utf8.csv", b"\xff\xfe\xfd\x00"),
        ("unsupported.pdf", b"%PDF-1.4 fake"),
        ("unsupported.xlsx", b"PK\x03\x04fake"),
        ("scalar.json", b"12345"),
    ],
)
def test_parse_uploaded_vouchers_invalid_or_unsupported_returns_empty(filename, raw_bytes):
    res = parse_uploaded_vouchers_bytes(filename, raw_bytes)
    assert res == []


# ---------------------------------------------------------------------------
# 4. INTEGRATION: evaluate_disbursement_request & generate_disbursement_memo_pdf_bytes
# ---------------------------------------------------------------------------
def test_evaluate_disbursement_voucher_critical_mismatch_triggers_reject():
    vouchers = copy.deepcopy(DEFAULT_VOUCHER_CHECKS)
    vouchers[0]["doc_amount_bil"] = 30.0  # book=45.0 -> lệch -33.33%
    v_sum = reconcile_vouchers(vouchers)
    assert v_sum["is_matched"] is False

    res = evaluate_disbursement_request(
        contract=_base_contract(),
        request=_base_request(),
        voucher_summary=v_sum,
    )
    assert res["decision"] == "REJECT"
    assert any("1. Mua nguyên vật liệu" in r for r in res["reasons_block"])


def test_evaluate_disbursement_long_cycle_triggers_conditional_and_boundary():
    # requested_kunn_months = 5 -> req_days = 150; ngưỡng cảnh báo > 165 ngày
    cycle_boundary = analyze_product_cycles(
        [
            {
                "product_name": "Biên 165 ngày",
                "days_raw_material": 30,
                "days_wip": 40,
                "days_finished_goods": 30,
                "days_selling": 15,
                "days_collection": 50,  # 165 ngày
                "disbursement_allocated_bil": 65.0,
                "repayment_plan_days": 180,
            }
        ],
        kunn_tenor_months=5,
    )
    res_boundary = evaluate_disbursement_request(
        contract=_base_contract(),
        request=_base_request(requested_kunn_months=5),
        cycle_summary=cycle_boundary,
    )
    assert res_boundary["decision"] == "APPROVE"

    cycle_long = analyze_product_cycles(
        [
            {
                "product_name": "Chu kỳ dài 170 ngày",
                "days_raw_material": 30,
                "days_wip": 45,
                "days_finished_goods": 30,
                "days_selling": 15,
                "days_collection": 50,  # 170 ngày > 150 + 15
                "disbursement_allocated_bil": 65.0,
                "repayment_plan_days": 180,
            }
        ],
        kunn_tenor_months=5,
    )
    res_long = evaluate_disbursement_request(
        contract=_base_contract(),
        request=_base_request(requested_kunn_months=5),
        cycle_summary=cycle_long,
    )
    assert res_long["decision"] == "CONDITIONAL"
    assert any("170 ngày" in r for r in res_long["reasons_warn"])


def test_disbursement_pdf_renders_5_stage_cycle_with_days_selling_and_xml_escape():
    """PDF Mục II phải cộng đủ 5 khâu (gồm `days_selling`) và escape an toàn ký tự XML trong tên hàng / chứng từ."""
    cycles = [
        {
            "product_name": "Thép & Nhôm <Xuất khẩu> > 10mm",
            "days_raw_material": 10,
            "days_wip": 20,
            "days_finished_goods": 15,
            "days_selling": 12,
            "days_collection": 33,  # tổng 5 khâu = 10 + 20 + 15 + 12 + 33 = 90 ngày
        }
    ]
    vouchers = [
        {
            "stage": "1. Mua NVL & Phụ gia <Giai đoạn 1>",
            "doc_ref": "HĐGTGT #99 & PO <EU> > 5 tỷ",
            "book_amount_bil": 45.0,
            "doc_amount_bil": 30.0,  # Lệch -> REJECT & hiển thị "Lệch" trong PDF
        }
    ]
    c_sum = analyze_product_cycles(cycles, kunn_tenor_months=5)
    v_sum = reconcile_vouchers(vouchers)
    eval_res = evaluate_disbursement_request(
        contract=_base_contract(),
        request=_base_request(),
        cycle_summary=c_sum,
        voucher_summary=v_sum,
    )
    assert eval_res["decision"] == "REJECT"

    pdf_bytes = prg.generate_disbursement_memo_pdf_bytes(
        company_name="CTCP Cơ Khí & Thương Mại <A>",
        ticker="CKT",
        industry="Cơ khí",
        contract=_base_contract(),
        request=_base_request(),
        eval_result=eval_res,
        operator_name="CBTD <QA>",
        product_cycles=cycles,
        voucher_checks=vouchers,
    )
    text = _extract_pdf_text(pdf_bytes)
    assert "Thép & Nhôm <Xuất khẩu> > 10mm" in text
    assert "90 ngày" in text  # Xác nhận đã cộng days_selling=12 vào tổng chu kỳ (78 + 12 = 90)
    assert "HĐGTGT #99 & PO <EU> > 5 tỷ" in text
    assert "Lệch" in text
    assert eval_res["decision_label"] in text


# ---------------------------------------------------------------------------
# 5. HEADLESS STREAMLIT APPTEST E2E SCENARIOS
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_ui_luong_a_step2_tab22_renders_and_reacts_to_voucher_and_cycle_edits(isolated_cloud_db):
    """
    Luồng A Bước 2 (Tab 2.2):
    - Hiển thị sạch sẽ bảng chu kỳ mặt hàng & đối chiếu chứng từ.
    - Sửa `voucher_checks` lệch > 5% -> hiển thị `st.error` màu đỏ tại Bước 2.
    - Sửa `product_cycles` vượt hạn trả nợ -> hiển thị `st.warning` cảnh báo lệch kế hoạch trả nợ.
    """
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    # Nạp hồ sơ mẫu FPT ở Bước 1
    load_btn = next(b for b in at.button if "Nạp hồ sơ mẫu" in b.label)
    load_btn.click().run()
    assert not at.exception

    # Chuyển sang Bước 2 (Tab 2.2 được render trong cùng lượt chạy tab)
    at.segmented_control(key="workflow_stepper_control").set_value(STEP_A2).run()
    assert not at.exception
    assert any("Đối chiếu minh bạch 100%" in s.value for s in at.success)

    # 1. Sửa voucher_checks để tạo sai lệch > 5%
    uw_vch = copy.deepcopy(at.session_state["underwriting_inputs"])
    uw_vch["voucher_checks"][0]["book_amount_bil"] = 45.0
    uw_vch["voucher_checks"][0]["doc_amount_bil"] = 30.0
    at.session_state["underwriting_inputs"] = uw_vch
    at.run()
    assert not at.exception
    assert any("Phát hiện sai lệch trọng yếu bộ chứng từ" in e.value for e in at.error)

    # 2. Sửa product_cycles để tổng chu kỳ vượt repayment_plan_days (và vượt 180 ngày)
    uw_cyc = copy.deepcopy(at.session_state["underwriting_inputs"])
    uw_cyc["product_cycles"][0]["days_collection"] = 140.0  # tổng = 15+25+15+5+140 = 200 > 120
    uw_cyc["product_cycles"][0]["repayment_plan_days"] = 120.0
    at.session_state["underwriting_inputs"] = uw_cyc
    at.run()
    assert not at.exception
    assert any("Cảnh báo lệch kế hoạch trả nợ theo mặt hàng" in w.value for w in at.warning)


@pytest.mark.slow
def test_ui_luong_b_b1_b2_b3_voucher_mismatch_triggers_reject_and_persists(isolated_cloud_db):
    """
    Luồng B B1 -> B2 -> B3:
    - Sửa `voucher_checks` lệch > 5% -> kích hoạt REJECT ở cả Bước B2 và Bước B3.
    - Lưu hồ sơ ở B3 ghi nhận `product_cycles` và `voucher_checks` xuống SQLite.
    """
    db_cloud, _ = isolated_cloud_db
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()

    at.sidebar.radio(key="appraisal_mode_radio").set_value(MODE_LUONG_B).run()
    at.button(key="btn_b1_load_sample").click().run()
    assert not at.exception

    # Gây lệch chứng từ trọng yếu (> 5%)
    uw = copy.deepcopy(at.session_state["underwriting_inputs"])
    uw["voucher_checks"][0]["book_amount_bil"] = 45.0
    uw["voucher_checks"][0]["doc_amount_bil"] = 28.0
    at.session_state["underwriting_inputs"] = uw

    # Vào B2 -> cả bảng chứng từ và quyết định giải ngân đều báo REJECT
    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B2).run()
    assert not at.exception
    assert any("Phát hiện sai lệch trọng yếu bộ chứng từ" in e.value for e in at.error)
    assert any("TỪ CHỐI / TẠM DỪNG GIẢI NGÂN" in e.value for e in at.error)

    # Sang B3 -> kết luận tự động phải là REJECT và lưu SQLite đầy đủ
    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B3).run()
    assert not at.exception
    md_b3 = "\n".join(m.value for m in at.markdown)
    assert "REJECT" in md_b3
    assert "TỪ CHỐI / TẠM DỪNG GIẢI NGÂN" in md_b3

    at.button(key="btn_b3_save_db").click().run()
    assert not at.exception
    saved = db_cloud.load_company_profile("FPT")
    assert saved is not None
    assert saved["underwriting_inputs"]["voucher_checks"][0]["doc_amount_bil"] == 28.0
    assert len(saved["underwriting_inputs"]["product_cycles"]) == len(DEFAULT_PRODUCT_CYCLES)


@pytest.mark.slow
def test_ui_luong_b_direct_jump_b1_to_b3_without_b2_computes_voucher_reject(isolated_cloud_db):
    """
    Kịch bản biên quan trọng: Người dùng ở B1 có `voucher_checks` lệch trọng yếu (chưa từng mở B2 nên
    chưa có cache `voucher_summary` / `cycle_summary` trong session_state) và nhảy thẳng sang B3.
    Hệ thống PHẢI tự tính lại `voucher_summary` & `cycle_summary` tại B3 để kết luận REJECT,
    tuyệt đối không để lọt APPROVE do thiếu ghé qua B2.
    """
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()

    at.sidebar.radio(key="appraisal_mode_radio").set_value(MODE_LUONG_B).run()
    at.button(key="btn_b1_load_sample").click().run()
    assert not at.exception

    # Thiết lập sai lệch chứng từ trọng yếu trực tiếp ở B1 (đảm bảo chưa có voucher_summary cache)
    uw = copy.deepcopy(at.session_state["underwriting_inputs"])
    uw.pop("voucher_summary", None)
    uw.pop("cycle_summary", None)
    uw["voucher_checks"][0]["book_amount_bil"] = 45.0
    uw["voucher_checks"][0]["doc_amount_bil"] = 25.0
    at.session_state["underwriting_inputs"] = uw

    # Nhảy thẳng từ B1 -> B3 (KHÔNG mở B2)
    at.segmented_control(key="workflow_stepper_luong_b").set_value(STEP_B3).run()
    assert not at.exception

    md_b3 = "\n".join(m.value for m in at.markdown)
    assert "REJECT" in md_b3, (
        "LỖI BẢO MẬT/NGHIỆP VỤ: Nhảy thẳng B1 -> B3 khi voucher_checks lệch > 5% "
        "nhưng B3 không tự tính voucher_summary dẫn đến lọt APPROVE!"
    )
    assert "TỪ CHỐI / TẠM DỪNG GIẢI NGÂN" in md_b3
