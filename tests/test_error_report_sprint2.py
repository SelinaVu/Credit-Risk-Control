# -*- coding: utf-8 -*-
"""
test_error_report_sprint2.py
----------------------------
Bộ kiểm thử QA độc lập cho Đợt 2 (sửa lỗi Trang 2 & Trang 6 trong ErrorReporting_3Dec2026.pdf):

1. Màn hình mới khởi động:
   - Hiển thị nút popover "📖 Hướng dẫn sử dụng" kèm nội dung hướng dẫn Luồng A / Luồng B.
   - Hiển thị 2 thẻ chọn nhanh đối tượng khách hàng (`quick_select_luong_a`, `quick_select_luong_b`)
     khi chưa nạp hồ sơ ở Bước 1.
   - Bấm `quick_select_luong_b` chuyển sang Luồng B hoạt động không lỗi (`StreamlitAPIException` = 0).
   - Guardrail tại "0. Tổng Quan & Kết Luận" khi chưa nạp hồ sơ + nút `ov_back_to_step1`.
2. Nạp hồ sơ mẫu (`FPT`, `VNM`, `SME_WOOD`) & Kho chung:
   - Tự động chuyển sang bước `"0. Tổng Quan & Kết Luận"` (`_pending_stepper_nav`).
   - Hiển thị Kết luận sơ bộ đúng phân loại (`FPT`, `VNM` -> Đủ điều kiện xem xét; `SME_WOOD` -> Cảnh báo rủi ro cao).
   - Hiển thị đủ 4 thẻ KPI (`Xếp hạng Hybrid`, `Chu kỳ Tiền mặt (CCC)`, `Altman Z'-Score`, `Cảnh báo EWS`)
     với giá trị tính động khớp `compute_dynamic_appraisal_metrics`.
   - Nhận xét nhanh `overview_expert_rec_input` đồng bộ sang `underwriting_inputs["expert_recommendations"]`
     và sang Bước 5 (`step5_expert_recommendations_input`).
   - Nút `ov_quick_pdf_download` ("📥 Xuất Nhanh Tờ Trình PDF") hoạt động không lỗi và sinh PDF hợp lệ.
3. Các nút điều hướng nhanh (`ov_jump_1` .. `ov_jump_5`) chuyển đúng sang từng bước tương ứng không lỗi.
"""

from __future__ import annotations

import os
import pytest
from streamlit.testing.v1 import AppTest

import pdf_report_generator as prg
from src.core.financial_analytics import compute_dynamic_appraisal_metrics
from src.core.sme_profiles import build_listed_sample_payload

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STREAMLIT_APP_PATH = os.path.join(ROOT_DIR, "streamlit_app.py")

STEP_6 = "6. Tổng Quan & Kết Luận"
STEP_1 = "1. Nạp BCTC & Hồ Sơ"
STEP_2 = "2. Rà Soát Tài Chính & CCC"
STEP_3 = "3. Ma Trận Cảnh Báo Sớm EWS"
STEP_4 = "4. Khảo Sát Định Tính 5Cs & Hybrid"
STEP_5 = "5. Nhu Cầu Vay Vốn & Tờ Trình"

MODE_LUONG_A = "Luồng A: Cấp Hạn Mức Mới (KH Mới)"
MODE_LUONG_B = "Luồng B: Giải Ngân Theo HĐTD (KH Hiện Hữu)"


def _default_5c_stub() -> dict:
    return {
        "c1_mgmt_exp": {"group": "C1", "val": 100, "text": "Trên 10 năm (100đ)"},
        "c1_cic_history": {"group": "C1", "val": 100, "text": "Nhóm 1 (100đ)"},
        "c1_owner_commitment": {"group": "C1", "val": 80, "text": "25% - 50% (80đ)"},
        "c1_legal_compliance": {"group": "C1", "val": 100, "text": "Không tranh chấp (100đ)"},
        "c2_board_structure": {"group": "C2", "val": 75, "text": "Đầy đủ ban bệ (75đ)"},
        "c2_internal_control": {"group": "C2", "val": 75, "text": "Quy trình chuẩn (75đ)"},
        "c2_erp_tech": {"group": "C2", "val": 80, "text": "ERP đồng bộ (80đ)"},
        "c2_hr_stability": {"group": "C2", "val": 100, "text": "Ổn định > 3 năm (100đ)"},
        "c3_audit_firm": {"group": "C3", "val": 100, "text": "Big 4 (100đ)"},
        "c3_audit_opinion": {"group": "C3", "val": 100, "text": "Chấp nhận toàn phần (100đ)"},
        "c3_tax_consistency": {"group": "C3", "val": 100, "text": "Khớp 100% (100đ)"},
        "c3_disclosure_quality": {"group": "C3", "val": 80, "text": "Chuẩn TT200 (80đ)"},
        "c4_market_position": {"group": "C4", "val": 100, "text": "Top 3 đầu ngành (100đ)"},
        "c4_entry_barriers": {"group": "C4", "val": 75, "text": "Trung bình (75đ)"},
        "c4_cyclical_risk": {"group": "C4", "val": 75, "text": "Chu kỳ trung bình (75đ)"},
        "c5_customer_concentration": {"group": "C5", "val": 100, "text": "Đa dạng hóa tốt (100đ)"},
        "c5_supplier_concentration": {"group": "C5", "val": 75, "text": "2-3 đối tác (75đ)"},
        "c5_related_party_rpt": {"group": "C5", "val": 75, "text": "RPT < 15% (75đ)"},
        "c5_bargaining_power": {"group": "C5", "val": 75, "text": "Cân bằng (75đ)"},
    }


def _default_uw_stub() -> dict:
    return {
        "rev_plan": 4500.0,
        "cost_plan": 3850.0,
        "wctr": 8.5,
        "proposed_limit": 280.0,
        "loan_term": "12 tháng",
        "collateral_val": 390.0,
        "expert_recommendations": "",
    }


def _load_sample_from_step1(at: AppTest, ticker: str) -> None:
    """Chuyển về Bước 1 (nếu cần), chọn mã mẫu và bấm nút Nạp hồ sơ mẫu."""
    if at.session_state["workflow_stepper_control"] != STEP_1:
        at.segmented_control(key="workflow_stepper_control").set_value(STEP_1).run()
        assert not at.exception

    picker = at.selectbox(key="step1_sample_picker")
    picker.set_value(ticker).run()
    assert not at.exception

    load_btn = next((b for b in at.button if f"Nạp hồ sơ mẫu {ticker}" in (b.label or "")), None)
    assert load_btn is not None, f"Không tìm thấy nút nạp hồ sơ mẫu {ticker}"
    load_btn.click().run()
    assert not at.exception, f"Lỗi khi nạp hồ sơ mẫu {ticker}: {at.exception}"


@pytest.mark.slow
def test_fresh_boot_guide_popover_and_quick_select_luong_a_b(isolated_cloud_db):
    """
    Màn hình mới khởi động (theo cập nhật Slide 1 & 2 - ErrorReporting_19Dec2026):
    - Đầu tiên hiển thị màn hình chọn nhanh Luồng A / Luồng B (`quick_select_luong_a`, `quick_select_luong_b`) nền trắng.
    - Bấm `quick_select_luong_b` chuyển sang Luồng B hoạt động không lỗi.
    - Chuyển về Luồng A qua Sidebar hiển thị popover '📖 Hướng dẫn sử dụng' và Bước 1 (không lặp lại thẻ chọn luồng).
    """
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception, f"Lỗi khi khởi động ứng dụng: {at.exception}"
    assert at.session_state["profile_loaded"] is False
    assert at.session_state["flow_chosen"] is False

    # 1. Kiểm tra màn hình cổng chọn Luồng A / Luồng B
    btn_a = at.button(key="quick_select_luong_a")
    btn_b = at.button(key="quick_select_luong_b")
    assert "Luồng A" in btn_a.label
    assert "Luồng B" in btn_b.label

    # 2. Bấm quick_select_luong_b -> chuyển sang Luồng B không lỗi
    btn_b.click().run()
    assert not at.exception, f"Lỗi khi bấm quick_select_luong_b: {at.exception}"
    assert at.session_state["flow_chosen"] is True
    assert at.session_state["appraisal_mode_radio"] == MODE_LUONG_B
    stepper_b = at.segmented_control(key="workflow_stepper_luong_b")
    assert stepper_b is not None

    # 3. Chuyển lại Luồng A qua Sidebar -> có popover Hướng dẫn sử dụng và Bước 1 sạch sẽ
    at.sidebar.radio(key="appraisal_mode_radio").set_value(MODE_LUONG_A).run()
    assert not at.exception
    assert at.session_state["workflow_stepper_control"] == STEP_1

    popovers = at.get("popover")
    guide_popover = next(
        (p for p in popovers if getattr(p.proto.popover, "label", "") == "📖 Hướng dẫn sử dụng"),
        None,
    )
    assert guide_popover is not None, "Không tìm thấy st.popover('📖 Hướng dẫn sử dụng')"
    all_md = "\n".join(m.value for m in at.markdown)
    assert "Hướng dẫn nhanh FinTrust EWS" in all_md
    assert "Luồng A (Khách hàng mới)" in all_md
    assert "Luồng B (Khách hàng hiện hữu)" in all_md


@pytest.mark.slow
def test_step0_guardrail_before_loading_profile(isolated_cloud_db):
    """Mở '6. Tổng Quan & Kết Luận' khi chưa nạp hồ sơ -> cảnh báo sạch và nút quay lại Bước 1."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    at.segmented_control(key="workflow_stepper_control").set_value(STEP_6).run()
    assert not at.exception
    assert any("Chưa có hồ sơ doanh nghiệp" in w.value for w in at.warning)

    back_btn = at.button(key="ov_back_to_step1")
    back_btn.click().run()
    assert not at.exception
    assert at.session_state["workflow_stepper_control"] == STEP_1


@pytest.mark.slow
@pytest.mark.parametrize(
    "ticker,expected_conclusion_level,expected_conclusion_substr",
    [
        ("FPT", "success", "ĐỦ ĐIỀU KIỆN XEM XÉT CẤP HẠN MỨC"),
        ("VNM", "success", "ĐỦ ĐIỀU KIỆN XEM XÉT CẤP HẠN MỨC"),
        ("SME_WOOD", "error", "CẢNH BÁO RỦI RO CAO"),
    ],
)
def test_sample_load_auto_nav_step0_kpis_rec_sync_and_quick_pdf(
    isolated_cloud_db,
    monkeypatch,
    ticker,
    expected_conclusion_level,
    expected_conclusion_substr,
):
    """
    Khi nạp hồ sơ mẫu (FPT, VNM, SME_WOOD):
    - Tự động chuyển sang "0. Tổng Quan & Kết Luận".
    - Hiển thị Kết luận sơ bộ đúng ngưỡng rủi ro.
    - Hiển thị đủ 4 thẻ KPI với giá trị động khớp engine (kể cả Altman Z'-Score).
    - Nhận xét nhanh `overview_expert_rec_input` đồng bộ sang `underwriting_inputs["expert_recommendations"]`.
    - Nút `Xuất Nhanh Tờ Trình PDF` hoạt động không lỗi và sinh PDF hợp lệ.
    """
    captured_pdfs = []
    orig_gen_pdf = prg.generate_full_credit_appraisal_pdf_bytes

    def _spy_gen_pdf(*args, **kwargs):
        pdf_bytes = orig_gen_pdf(*args, **kwargs)
        captured_pdfs.append((kwargs.get("ticker"), pdf_bytes))
        return pdf_bytes

    monkeypatch.setattr(prg, "generate_full_credit_appraisal_pdf_bytes", _spy_gen_pdf)

    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    _load_sample_from_step1(at, ticker)

    # 1. Theo Slide 8 (19Dec2026): Sau khi nạp ở Bước 1, ở lại Bước 1 để rà soát và có nút chuyển sang 6. Tổng Quan & Kết Luận
    assert at.session_state["profile_loaded"] is True
    assert at.session_state["active_company"]["ticker"] == ticker
    assert at.session_state["workflow_stepper_control"] == STEP_1
    at.button(key="step1_go_overview").click().run()
    assert not at.exception
    assert at.session_state["workflow_stepper_control"] == STEP_6

    # 2. Kết luận sơ bộ
    if expected_conclusion_level == "success":
        assert any(expected_conclusion_substr in s.value for s in at.success), (
            f"{ticker}: Không thấy banner kết luận Đề xuất phê duyệt"
        )
    else:
        assert any(expected_conclusion_substr in e.value for e in at.error), (
            f"{ticker}: Không thấy banner kết luận Cảnh báo rủi ro cao"
        )

    # 3. Kiểm tra 4 thẻ KPI & 4 thẻ Tờ trình Thẩm định (Slide 4 - 19Dec2026) trên Tổng Quan
    import html as _html

    md_ov = _html.unescape("\n".join(m.value for m in at.markdown))
    for card_title in (
        "Xếp hạng Hybrid",
        "Chu kỳ Tiền mặt (CCC)",
        "Altman Z'-Score",
        "Cảnh báo EWS",
        "Hạn mức Khối Thẩm định",
        "Tài sản Bảo đảm",
        "Điểm Định tính 5Cs",
        "ĐIỂM CẦN CHÚ Ý TRƯỚC KHI PHÊ DUYỆT",
        "KẾT LUẬN THẨM ĐỊNH",
    ):
        assert card_title in md_ov, f"{ticker}: Thiếu nội dung '{card_title}' trên Tổng Quan"

    dyn = compute_dynamic_appraisal_metrics(
        at.session_state["bctc_override_data"],
        at.session_state["active_company"],
        at.session_state["qual_criteria_state"],
    )
    expected_z = dyn["ews"]["Altman_Z_Prime"]["score"]
    expected_ccc = dyn["ccc"]["ccc"]
    assert f"{expected_ccc:.1f}" in md_ov, f"{ticker}: CCC hiển thị không khớp {expected_ccc:.1f}"
    assert f"{expected_z:.2f}" in md_ov, (
        f"{ticker}: Altman Z'-Score trên Tổng Quan phải là {expected_z:.2f} "
        f"(kiểm tra khóa Altman_Z_Prime vs Altman_Z_Score)"
    )

    # 4. Nhận xét nhanh đồng bộ sang underwriting_inputs["expert_recommendations"] & Bước 5 (đã bỏ nút PDF dư thừa ở Tổng quan theo Slide 4)
    assert not any("ov_quick_pdf_download" == getattr(d, "key", "") for d in at.download_button)
    custom_rec = f"Khuyến cáo QA Đợt 2 cho {ticker}: Theo dõi dòng tiền & TSBĐ."
    ov_rec = at.text_area(key="overview_expert_rec_input")
    ov_rec.set_value(custom_rec).run()
    assert not at.exception
    assert at.session_state["underwriting_inputs"]["expert_recommendations"] == custom_rec

    # Kiểm tra nhận xét đồng bộ sang Bước 5 và xuất PDF chuẩn tại Bước 5
    at.button(key="ov_jump_5").click().run()
    assert not at.exception
    assert at.session_state["workflow_stepper_control"] == STEP_5
    step5_rec = at.text_area(key="step5_expert_recommendations_input")
    assert step5_rec.value == custom_rec
    assert len(captured_pdfs) >= 1
    assert captured_pdfs[-1][0] == ticker
    assert captured_pdfs[-1][1].startswith(b"%PDF")


@pytest.mark.slow
def test_overview_quick_jump_buttons_ov_jump_1_to_5(isolated_cloud_db):
    """Các nút chuyển nhanh `ov_jump_1` .. `ov_jump_5` chuyển đúng sang từng bước tương ứng không lỗi."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    _load_sample_from_step1(at, "FPT")
    at.button(key="step1_go_overview").click().run()
    assert at.session_state["workflow_stepper_control"] == STEP_6

    jump_targets = [
        ("ov_jump_1", STEP_1, "Tiếp Nhận BCTC"),
        ("ov_jump_2", STEP_2, "Chu Kỳ Tiền Mặt"),
        ("ov_jump_3", STEP_3, "Ma Trận Cảnh Báo Sớm"),
        ("ov_jump_4", STEP_4, "Định Tính 5Cs"),
        ("ov_jump_5", STEP_5, "Nhu Cầu Vốn"),
    ]
    for btn_key, expected_step, expected_header_substr in jump_targets:
        if at.session_state["workflow_stepper_control"] != STEP_6:
            at.segmented_control(key="workflow_stepper_control").set_value(STEP_6).run()
            assert not at.exception

        jump_btn = at.button(key=btn_key)
        jump_btn.click().run()
        assert not at.exception, f"Lỗi khi bấm nút {btn_key}: {at.exception}"
        assert at.session_state["workflow_stepper_control"] == expected_step, (
            f"Nút {btn_key} không chuyển sang '{expected_step}'"
        )
        all_md = "\n".join(m.value for m in at.markdown)
        assert expected_header_substr.lower() in all_md.lower(), (
            f"Trang '{expected_step}' thiếu tiêu đề chứa '{expected_header_substr}'"
        )


@pytest.mark.slow
def test_cloud_load_also_auto_navigates_to_step0(isolated_cloud_db):
    """Nạp hồ sơ từ Kho chung (SQLite/Cloud) ở Bước 1 cũng tự chuyển sang Bước 0 không lỗi."""
    db_cloud, _ = isolated_cloud_db
    vnm_payload = build_listed_sample_payload("VNM", _default_5c_stub(), _default_uw_stub())
    ok, _ = db_cloud.save_company_profile(
        company=vnm_payload["company"],
        bctc_override_data=vnm_payload["bctc_override_data"],
        qual_criteria=vnm_payload["qual_criteria_state"],
        quant_w_pct=60,
        underwriting_inputs=vnm_payload["underwriting_inputs"],
        operator="QA Sprint 2",
    )
    assert ok

    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    cloud_btn = next((b for b in at.button if "Tải Hồ Sơ VNM Từ Kho Chung" in (b.label or "")), None)
    assert cloud_btn is not None
    cloud_btn.click().run()
    assert not at.exception
    assert at.session_state["profile_loaded"] is True
    assert at.session_state["active_company"]["ticker"] == "VNM"
    assert at.session_state["workflow_stepper_control"] == STEP_1
    at.button(key="step1_go_overview").click().run()
    assert not at.exception
    assert at.session_state["workflow_stepper_control"] == STEP_6
