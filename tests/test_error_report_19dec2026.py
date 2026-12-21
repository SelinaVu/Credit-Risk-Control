# -*- coding: utf-8 -*-
"""
test_error_report_19dec2026.py
------------------------------
Bộ kiểm thử QA toàn diện cho toàn bộ 11 slides trong ErrorReporting_19Dec2026.pptx:
- Slide 1 & 2: Màn hình nền trắng chỉ hiển thị khung chọn Luồng A / Luồng B sau đăng nhập;
  sau khi chọn luồng mới mở giao diện chính kèm nút đổi phân luồng (2) và khung nạp hồ sơ (3).
- Slide 3: Các nút hành động chính mang nhãn trực tiếp "Khởi tạo kết quả...".
- Slide 4 & 8: Tab "6. Tổng Quan & Kết Luận" đưa ra cuối thanh quy trình, bỏ cột dư bên phải
  khung nhận xét và bổ sung 4 thẻ Hạn mức Khối Thẩm định / TSBĐ / 5Cs / EWS + Điểm cần chú ý + Kết luận thẩm định.
- Slide 5: Sửa số tại cột "Áp dụng" lập tức kích hoạt khung bắt buộc nhập Lý do điều chỉnh
  và chặn lưu lên CSDL/Cloud cho đến khi nhập đủ lý do.
- Slide 6: Bảng Bóc tách Chu kỳ Sản xuất – Kinh doanh có cột "🗑️ Xóa" và nút xóa dòng trực quan.
- Slide 7: Thẻ "22 Biến" đồng bộ 100% số đếm với bảng 3.2; bảng 3.2 tính động khác nhau theo từng công ty;
  cột đánh giá ở 3.1 và 3.3 đều có chấm tròn màu 🟢 / 🟡 / 🔴.
- Slide 9: Bước 1 hiển thị bộ chọn Năm tài chính (`bctc_year_selector`) để xem và chỉnh sửa số liệu từng năm.
- Slide 10 & 11: Trích xuất OCR đa năm chính xác 12/12 chỉ tiêu trên PDF scan thực tế của MCH (2024_MCH.pdf)
  và PAN (PAN_Baocaotaichinh_2022_Kiemtoan_Hopnhat.pdf), không mất chữ số đầu và REM khác biệt theo từng DN.
"""

from __future__ import annotations

import copy
import html
import os

import pytest
from streamlit.testing.v1 import AppTest

from src.core.bctc_extractor import extract_bctc_from_uploaded_files
from src.core.financial_analytics import compute_dynamic_appraisal_metrics
from src.core.sme_profiles import build_listed_sample_payload, build_sme_sample_payload

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STREAMLIT_APP_PATH = os.path.join(ROOT_DIR, "streamlit_app.py")
MCH_2024_PDF = os.path.join(ROOT_DIR, "data", "bctc_error_reports", "MCH", "2024_MCH.pdf")
PAN_2022_PDF = os.path.join(ROOT_DIR, "data", "bctc_mau", "PAN_Baocaotaichinh_2022_Kiemtoan_Hopnhat.pdf")


def test_slides_1_2_3_4_8_flow_gate_button_labels_and_overview_at_end(isolated_cloud_db):
    """Kiểm tra màn hình chọn Luồng A/B đầu tiên, nhãn 'Khởi tạo kết quả', và tab 6. Tổng Quan ở cuối."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception

    # 1. Mới vào (hoặc vừa đăng nhập): chỉ hiện màn hình chọn Luồng A / Luồng B, chưa hiện stepper
    assert at.session_state["flow_chosen"] is False
    assert len(at.segmented_control) == 0
    btn_a = at.button(key="quick_select_luong_a")
    btn_b = at.button(key="quick_select_luong_b")
    assert "Luồng A" in btn_a.label and "Luồng B" in btn_b.label

    # 2. Bấm chọn Luồng A -> mở khung (3) Bước 1 + nút đổi phân luồng (2)
    btn_a.click().run()
    assert not at.exception
    assert at.session_state["flow_chosen"] is True
    assert at.button(key="btn_reopen_flow_selector") is not None

    stepper = at.segmented_control(key="workflow_stepper_control")
    assert stepper.options[-1] == "6. Tổng Quan & Kết Luận"
    assert stepper.options[0] == "1. Nạp BCTC & Hồ Sơ"

    # 3. Các nút khởi tạo kết quả mang nhãn trực tiếp "Khởi tạo kết quả"
    init_labels = [b.label for b in at.button if "Khởi tạo kết quả" in (b.label or "")]
    assert len(init_labels) >= 2

    # 4. Nạp hồ sơ mẫu FPT và chuyển sang "6. Tổng Quan & Kết Luận"
    sample_btn = next(b for b in at.button if "Khởi tạo kết quả" in (b.label or "") and "FPT" in (b.label or ""))
    sample_btn.click().run()
    assert not at.exception
    assert at.session_state["profile_loaded"] is True

    at.segmented_control(key="workflow_stepper_control").set_value("6. Tổng Quan & Kết Luận").run()
    assert not at.exception
    ov_md = html.unescape("\n".join(m.value for m in at.markdown))
    for expected_txt in (
        "Hạn mức Khối Thẩm định",
        "Tài sản Bảo đảm",
        "Điểm Định tính 5Cs",
        "Cảnh báo sớm (EWS)",
        "ĐIỂM CẦN CHÚ Ý TRƯỚC KHI PHÊ DUYỆT",
        "KẾT LUẬN THẨM ĐỊNH",
    ):
        assert expected_txt in ov_md
    # Đã bỏ nút Xuất Nhanh Tờ Trình PDF dư thừa ở góc phải khung nhận xét
    assert not any("ov_quick_pdf_download" == getattr(d, "key", "") for d in at.download_button)


def test_slide_5_9_year_selector_and_mandatory_remark_blocks_save(isolated_cloud_db):
    """Kiểm tra bộ chọn năm BCTC (Slide 9) và chặn lưu khi đổi số Áp dụng mà chưa nhập Lý do (Slide 5)."""
    db_cloud, _ = isolated_cloud_db
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()

    at.selectbox(key="step1_sample_picker").set_value("VNM").run()
    sample_btn = next(b for b in at.button if "Khởi tạo kết quả" in (b.label or "") and "VNM" in (b.label or ""))
    sample_btn.click().run()
    assert not at.exception

    # 1. Bộ chọn năm hiển thị và nút Thêm năm hoạt động
    yr_sel = at.selectbox(key="bctc_year_selector")
    assert any("2024" in str(opt) for opt in yr_sel.options)
    at.selectbox(key="bctc_add_year_picker").set_value("2023").run()
    at.button(key="btn_add_bctc_year").click().run()
    assert not at.exception
    assert sorted(at.session_state["bctc_by_year"].keys()) == ["2023", "2024"]
    assert at.session_state["selected_bctc_year"] == "2023"

    # 2. Giả lập người dùng sửa cột "Áp dụng" của Mã 110 ở năm 2023 nhưng để trống Lý do
    rows_2023 = copy.deepcopy(at.session_state["bctc_by_year"]["2023"])
    rows_2023[0]["Số Áp Dụng (tỷ VNĐ)"] = rows_2023[0]["Số Gốc OCR (tỷ VNĐ)"] + 50.0
    rows_2023[0]["Lý Do Điều Chỉnh (Remark)"] = ""
    at.session_state["bctc_by_year"]["2023"] = rows_2023
    if "bctc_data_editor" in at.session_state:
        del at.session_state["bctc_data_editor"]
    at.run()
    assert not at.exception

    # Hiện ngay khung cảnh báo đỏ & ô nhập lý do bắt buộc
    assert any("Bắt buộc giải trình Lý do điều chỉnh" in e.value for e in at.error)
    rem_input = at.text_input(key="mandatory_rem_2023_110")
    assert rem_input is not None

    # Bấm Lưu vết khi chưa điền lý do -> BỊ CHẶN, không ghi vào CSDL
    save_btn = next(b for b in at.button if "Lưu Vết" in (b.label or ""))
    save_btn.click().run()
    assert not at.exception
    assert any("Không thể lưu hồ sơ khi chưa nhập Lý do điều chỉnh" in e.value for e in at.error)
    assert db_cloud.load_company_profile("VNM") is None

    # Điền lý do vào ô điều hướng bắt buộc rồi bấm Xác nhận -> Lưu thành công cả 2 năm 2023 & 2024
    at.text_input(key="mandatory_rem_2023_110").set_value("Đối chiếu lại thuyết minh tiền gửi có kỳ hạn năm 2023").run()
    at.button(key="btn_apply_mandatory_rem_2023").click().run()
    assert not at.exception

    save_btn = next(b for b in at.button if "Lưu Vết" in (b.label or ""))
    save_btn.click().run()
    assert not at.exception
    saved = db_cloud.load_company_profile("VNM")
    assert saved is not None
    assert sorted(saved["bctc_by_year"].keys()) == ["2023", "2024"]
    assert saved["bctc_by_year"]["2023"][0]["Lý Do Điều Chỉnh (Remark)"] == "Đối chiếu lại thuyết minh tiền gửi có kỳ hạn năm 2023"


def test_slide_6_product_cycle_delete_row_works_cleanly(isolated_cloud_db):
    """Bảng Chu kỳ mặt hàng có nút Thêm dòng và Xóa dòng hoạt động sạch sẽ."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()
    sample_btn = next(b for b in at.button if "Khởi tạo kết quả" in (b.label or "") and "FPT" in (b.label or ""))
    sample_btn.click().run()

    at.segmented_control(key="workflow_stepper_control").set_value("2. Rà Soát Tài Chính & CCC").run()
    assert not at.exception

    init_cnt = len(at.session_state["underwriting_inputs"]["product_cycles"])
    at.button(key="luong_a_btn_add_cycle_row").click().run()
    assert not at.exception
    assert len(at.session_state["underwriting_inputs"]["product_cycles"]) == init_cnt + 1

    at.button(key="luong_a_btn_del_cycle_row").click().run()
    assert not at.exception
    assert len(at.session_state["underwriting_inputs"]["product_cycles"]) == init_cnt


def test_slide_7_dynamic_22_controls_synced_counts_and_colored_dots(isolated_cloud_db):
    """Bảng 3.2 tính động khác biệt giữa các công ty, tổng đếm khớp 22 biến, và bảng 3.1/3.3 có chấm màu."""
    stub_5c = {f"c{g}_stub": {"group": f"C{g}", "val": 80} for g in range(1, 6)}
    stub_uw = {"rev_plan": 1000.0}
    vnm = build_listed_sample_payload("VNM", stub_5c, stub_uw)
    hpg = build_listed_sample_payload("HPG", stub_5c, stub_uw)
    wood = build_sme_sample_payload("SME_WOOD", stub_5c, stub_uw)

    dyn_vnm = compute_dynamic_appraisal_metrics(vnm["bctc_override_data"], vnm["company"], vnm["qual_criteria_state"])
    dyn_hpg = compute_dynamic_appraisal_metrics(hpg["bctc_override_data"], hpg["company"], hpg["qual_criteria_state"])
    dyn_wood = compute_dynamic_appraisal_metrics(wood["bctc_override_data"], wood["company"], wood["qual_criteria_state"])

    # 1. Tổng safe + warning + danger luôn == 22 và khớp chính xác từng dòng controls_22
    for dyn in (dyn_vnm, dyn_hpg, dyn_wood):
        cs = dyn["controls_summary"]
        rows = dyn["controls_22"]
        assert len(rows) == 22
        assert cs["safe"] + cs["warning"] + cs["danger"] == 22
        assert cs["safe"] == sum(1 for r in rows if r["level"] == 1)
        assert cs["warning"] == sum(1 for r in rows if r["level"] == 2)
        assert cs["danger"] == sum(1 for r in rows if r["level"] >= 3)

    # 2. Giá trị 22 biến kiểm soát khác nhau thực sự giữa VNM, HPG và SME_WOOD
    vals_vnm = [r["Giá Trị Doanh Nghiệp"] for r in dyn_vnm["controls_22"]]
    vals_hpg = [r["Giá Trị Doanh Nghiệp"] for r in dyn_hpg["controls_22"]]
    vals_wood = [r["Giá Trị Doanh Nghiệp"] for r in dyn_wood["controls_22"]]
    assert vals_vnm != vals_hpg and vals_vnm != vals_wood and vals_hpg != vals_wood

    # 3. Giao diện Bước 3: cột Đánh Giá Rủi Ro (3.1), Đánh Giá & Kết Luận (3.3) đều có chấm tròn màu
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    at.button(key="quick_select_luong_a").click().run()
    sample_btn = next(b for b in at.button if "Khởi tạo kết quả" in (b.label or "") and "FPT" in (b.label or ""))
    sample_btn.click().run()
    at.segmented_control(key="workflow_stepper_control").set_value("3. Ma Trận Cảnh Báo Sớm EWS").run()
    assert not at.exception

    dots = ("🟢", "🟡", "🔴")
    ews_df = next(df.value for df in at.dataframe if "Đánh Giá Rủi Ro" in df.value.columns)
    assert all(any(d in str(v) for d in dots) for v in ews_df["Đánh Giá Rủi Ro"])

    ben_df = next(df.value for df in at.dataframe if "Chỉ Số" in df.value.columns and "Đánh Giá" in df.value.columns)
    assert all(any(d in str(v) for d in dots) for v in ben_df["Đánh Giá"])

    rem_df = next(df.value for df in at.dataframe if "Biến Đo Lường" in df.value.columns and "Kết Luận" in df.value.columns)
    assert all(any(d in str(v) for d in dots) for v in rem_df["Kết Luận"])


@pytest.mark.slow
def test_slides_10_11_real_ocr_mch_2024_and_pan_2022_accuracy_and_distinct_rem():
    """Kiểm chứng OCR thực tế trên 2024_MCH.pdf và PAN_Baocaotaichinh_2022_Kiemtoan_Hopnhat.pdf."""
    if not (os.path.exists(MCH_2024_PDF) and os.path.exists(PAN_2022_PDF)):
        pytest.skip("Thiếu tệp PDF mẫu MCH hoặc PAN trong workspace")

    with open(MCH_2024_PDF, "rb") as f:
        mch_bytes = f.read()
    mch_rows, mch_info = extract_bctc_from_uploaded_files([("2024_MCH.pdf", mch_bytes)], seed_ticker="MCH")
    assert mch_info["mode"] == "parsed"
    assert mch_info["used_ocr"] is True
    assert "2023" in mch_info["bctc_by_year"] and "2024" in mch_info["bctc_by_year"]

    mch_map = {r["Mã Số"]: r["Số Áp Dụng (tỷ VNĐ)"] for r in mch_rows}
    assert mch_map["110"] == pytest.approx(5677.34, abs=1.0)
    assert mch_map["130"] == pytest.approx(1704.72, abs=1.0)
    assert mch_map["140"] == pytest.approx(2582.18, abs=1.0)
    assert mch_map["200"] == pytest.approx(27899.96, abs=1.0)
    assert mch_map["310"] == pytest.approx(14600.19, abs=1.0)
    assert mch_map["311"] == pytest.approx(9066.65, abs=1.0)
    assert mch_map["400"] == pytest.approx(11327.83, abs=1.0)
    assert mch_map["511"] == pytest.approx(30897.23, abs=1.0)
    assert mch_map["632"] == pytest.approx(16492.54, abs=1.0)
    assert mch_map["635"] == pytest.approx(327.53, abs=1.0)
    assert mch_map["60"] == pytest.approx(7920.54, abs=1.0)
    assert mch_map["OCF"] == pytest.approx(9227.28, abs=1.0)

    with open(PAN_2022_PDF, "rb") as f:
        pan_bytes = f.read()
    pan_rows, pan_info = extract_bctc_from_uploaded_files(
        [("PAN_Baocaotaichinh_2022_Kiemtoan_Hopnhat.pdf", pan_bytes)],
        seed_ticker="PAN",
    )
    assert pan_info["mode"] == "parsed"
    assert "2021" in pan_info["bctc_by_year"] and "2022" in pan_info["bctc_by_year"]
    pan_map = {r["Mã Số"]: r["Số Áp Dụng (tỷ VNĐ)"] for r in pan_rows}
    assert pan_map["200"] == pytest.approx(16081.60, abs=1.0)
    assert pan_map["511"] == pytest.approx(13655.10, abs=1.0)
    assert pan_map["OCF"] < 0  # Giữ đúng dòng tiền âm

    # Chỉ số REM (Ab_CFO, Ab_PROD, Ab_DISEXP) khác biệt hoàn toàn giữa MCH và PAN
    dyn_mch = compute_dynamic_appraisal_metrics(mch_rows, {"ticker": "MCH", "age": 24}, None, bctc_by_year=mch_info["bctc_by_year"])
    dyn_pan = compute_dynamic_appraisal_metrics(pan_rows, {"ticker": "PAN", "age": 20}, None, bctc_by_year=pan_info["bctc_by_year"])
    assert dyn_mch["rem_components"] != dyn_pan["rem_components"]
    assert dyn_mch["rem_components"]["Ab_CFO"] != -0.042
