# -*- coding: utf-8 -*-
"""
test_error_report_sprint1.py
----------------------------
Bộ kiểm thử QA độc lập cho Đợt 1 (sửa lỗi Trang 3, Trang 4, Trang 5 ý 2 trong ErrorReporting_3Dec2026.pdf):

1. Khởi động sạch Bước 1: 3 ô thông tin DN (upload_ticker_input, upload_company_name_input,
   upload_industry_input) để trống kèm placeholder, không dính cứng "ANPHAT_CORP".
2. bctc_extractor:
   - Đọc file thật Fintech_EWS_GroundTruth_Template.xlsx (nhận diện AAA, Công ty Cổ phần An Bình,
     Bán lẻ, năm 2023 và bóc tách chính xác 11/12 chỉ tiêu quy đổi từ VNĐ sang tỷ VNĐ, gồm OCF [20 LCTT]).
   - Đọc file Excel dọc chuẩn TT200 (có dòng tiêu đề/ngày tháng phía trên header và đơn vị Triệu VNĐ / VNĐ):
     không ghép dính hàng số liệu vào Tên DN và bóc tách đủ 12 khoản mục.
   - Đọc PDF tên FCS_Baocaotaichinh_2024_Kiemtoan.pdf & AGX_Baocaotaichinh_2024_Kiemtoan_Hopnhat.pdf:
     nhận diện đúng Mã DN, Tên DN đầy đủ (không cắt cụt "CÔNG TY CỔ"), Ngành nghề và quy đổi đơn vị.
   - Kiểm tra quy đổi đơn vị đồng / triệu đồng / tỷ đồng sang tỷ VNĐ.
3. LISTED_SAMPLE_CATALOG & build_listed_sample_payload:
   - FPT giữ nguyên baseline (quant_score == 89.2, rev_plan == 4500.0).
   - VNM và HPG có BCTC 12 khoản mục, CCC, EWS và hạn mức Bước 5 khác biệt thực sự.
4. Streamlit AppTest (với isolated_cloud_db):
   - Nạp hồ sơ mẫu FPT / VNM / HPG ở Khung Đỏ không gây StreamlitAPIException khi đồng bộ 3 ô Khung Xanh lá,
     số liệu Bước 2 (CCC), Bước 3 (EWS), Bước 5 (Hạn mức) khác biệt theo từng mã.
   - Nạp từ Kho chung (Khung Hồng) tự đồng bộ 3 ô Khung Xanh lá không lỗi StreamlitAPIException.
   - Nút "🔄 Đóng hồ sơ / Nạp hồ sơ khác" xóa sạch 3 ô Khung Xanh lá về rỗng.
   - Luồng B (disbursement_flow.py) nạp VNM / HPG / SME_MECH hoạt động trơn tru đến B3 xuất PDF.
"""

from __future__ import annotations

import copy
import io
import os
import fitz
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.core.bctc_extractor import (
    _normalize_to_billions,
    extract_bctc_from_uploaded_files,
    extract_bctc_metadata,
)
from src.core.financial_analytics import compute_dynamic_appraisal_metrics
from src.core.sme_profiles import (
    LISTED_SAMPLE_CATALOG,
    build_listed_sample_payload,
)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STREAMLIT_APP_PATH = os.path.join(ROOT_DIR, "streamlit_app.py")
GROUNDTRUTH_XLSX_PATH = os.path.join(ROOT_DIR, "Fintech_EWS_GroundTruth_Template.xlsx")
AGX_2024_PDF_PATH = os.path.join(
    ROOT_DIR, "data", "bctc_mau", "AGX_Baocaotaichinh_2024_Kiemtoan_Hopnhat.pdf"
)

MODE_LUONG_B = "Luồng B: Giải Ngân Theo HĐTD (KH Hiện Hữu)"
STEP_A1 = "1. Nạp BCTC & Hồ Sơ"
STEP_A2 = "2. Rà Soát Tài Chính & CCC"
STEP_A3 = "3. Ma Trận Cảnh Báo Sớm EWS"
STEP_A5 = "5. Nhu Cầu Vay Vốn & Tờ Trình"
STEP_B2 = "B2. Đề Xuất Giải Ngân & Kiểm Soát Nhanh"
STEP_B3 = "B3. Kết Luận & Xuất Tờ Trình Giải Ngân"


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


def _build_pdf_bytes_from_pages(pages_text: list[str]) -> bytes:
    """Tạo tệp PDF có lớp văn bản thật bằng PyMuPDF phục vụ test bóc tách BCTC."""
    doc = fitz.open()
    unicode_font = next(
        (
            p
            for p in (
                "/System/Library/Fonts/Supplemental/Arial.ttf",
                "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            )
            if os.path.exists(p)
        ),
        None,
    )
    for page_txt in pages_text:
        page = doc.new_page(width=595, height=842)
        y = 50
        for line in page_txt.splitlines():
            if unicode_font:
                page.insert_text((40, y), line, fontname="vnfont", fontfile=unicode_font, fontsize=10)
            else:
                page.insert_text((40, y), line, fontsize=10)
            y += 14
    buf = doc.tobytes()
    doc.close()
    return buf


def _rows_to_map(rows: list[dict]) -> dict[str, float]:
    return {r["Mã Số"]: r["Số Áp Dụng (tỷ VNĐ)"] for r in rows}


def _get_text_input_by_key_or_label(at: AppTest, label_substr: str):
    return next((w for w in at.text_input if label_substr in (w.label or "")), None)


# =========================================================================
# 1. UNIT TESTS: bctc_extractor (Excel ngang, Excel dọc TT200, PDF, Đơn vị)
# =========================================================================


def test_groundtruth_template_xlsx_metadata_and_12_items():
    """Đọc tệp thật Fintech_EWS_GroundTruth_Template.xlsx -> nhận diện AAA, An Bình, Bán lẻ & đủ 12 chỉ tiêu."""
    if not os.path.exists(GROUNDTRUTH_XLSX_PATH):
        pytest.skip("Thiếu tệp Fintech_EWS_GroundTruth_Template.xlsx trong workspace")

    with open(GROUNDTRUTH_XLSX_PATH, "rb") as f:
        raw = f.read()

    meta = extract_bctc_metadata([("Fintech_EWS_GroundTruth_Template.xlsx", raw)])
    assert meta["ticker"] == "AAA"
    assert meta["name"] == "Công ty Cổ phần An Bình"
    assert meta["industry"] == "Bán lẻ"
    assert 2023 in meta["detected_years"]

    rows, info = extract_bctc_from_uploaded_files(
        [("Fintech_EWS_GroundTruth_Template.xlsx", raw)],
        seed_ticker=meta["ticker"],
    )
    assert info["mode"] == "parsed"
    assert len(rows) == 12
    rmap = _rows_to_map(rows)
    assert rmap["110"] == pytest.approx(3.0, abs=0.01)
    assert rmap["130"] == pytest.approx(5.0, abs=0.01)
    assert rmap["140"] == pytest.approx(6.0, abs=0.01)
    assert rmap["270"] == pytest.approx(25.0, abs=0.01)
    assert rmap["310"] == pytest.approx(8.0, abs=0.01)
    assert rmap["400"] == pytest.approx(13.0, abs=0.01)
    assert rmap["10"] == pytest.approx(45.0, abs=0.01)
    assert rmap["11"] == pytest.approx(35.0, abs=0.01)
    assert rmap["22"] == pytest.approx(0.8, abs=0.01)
    assert rmap["60"] == pytest.approx(2.9, abs=0.01)
    # Cột AG1 là OCF [20 LCTT] = 4.2 tỷ, KHÔNG được nhầm sang cột AA1 Gross_Profit [20] = 10.0 tỷ
    assert rmap["OCF"] == pytest.approx(4.2, abs=0.01)


def test_vertical_tt200_excel_with_header_and_subtitle_rows():
    """
    Excel dọc chuẩn TT200 có dòng tên công ty + dòng ngày tháng ('Tại ngày 31/12/2024') phía trên header
    và số liệu bằng Triệu VNĐ: không ghép dính số liệu vào Tên DN và bóc tách chuẩn 12 khoản mục.
    """
    cdkt_rows = [
        ["CÔNG TY CỔ PHẦN CƠ KHÍ MINH QUANG", None, None, "123.456.789", None],
        ["BẢNG CÂN ĐỐI KẾ TOÁN", None, None, None, None],
        ["Tại ngày 31/12/2024 (Đơn vị tính: Triệu VNĐ)", None, None, None, None],
        ["Chỉ tiêu", "Mã số", "Thuyết minh", "Số cuối năm", "Số đầu năm"],
        ["Tiền và các khoản tương đương tiền", "110", "V.01", 45_000, 38_000],
        ["Các khoản phải thu ngắn hạn", "130", "V.03", 112_000, 95_000],
        ["Hàng tồn kho", "140", "V.04", 98_000, 84_000],
        ["Tài sản dài hạn", "200", "V.06", 145_000, 130_000],
        ["TỔNG CỘNG TÀI SẢN", "270", "", 400_000, 347_000],
        ["Nợ ngắn hạn", "310", "V.10", 165_000, 140_000],
        ["Vay và nợ thuê tài chính ngắn hạn", "320", "V.11", 92_000, 78_000],
        ["Vốn chủ sở hữu", "400", "V.18", 210_000, 185_000],
    ]
    kqkd_rows = [
        ["Chỉ tiêu", "Mã số", "Thuyết minh", "Năm 2024", "Năm 2023"],
        ["Doanh thu thuần về bán hàng và cung cấp dịch vụ", "10", "VI.01", 520_000, 460_000],
        ["Giá vốn hàng bán", "11", "VI.02", 405_000, 360_000],
        ["Lợi nhuận gộp về bán hàng và cung cấp dịch vụ", "20", "", 115_000, 100_000],
        ["Chi phí tài chính", "22", "VI.05", 11_500, 9_800],
        ["- Trong đó: Chi phí lãi vay", "23", "VI.05", 8_400, 7_600],
        ["Lợi nhuận sau thuế thu nhập doanh nghiệp", "60", "", 34_500, 28_000],
    ]
    lctt_rows = [
        ["Chỉ tiêu", "Mã số", "Thuyết minh", "Năm 2024", "Năm 2023"],
        ["Lưu chuyển tiền thuần từ hoạt động kinh doanh", "20", "", 41_200, 33_000],
    ]

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame(cdkt_rows).to_excel(writer, sheet_name="CDKT", index=False, header=False)
        pd.DataFrame(kqkd_rows).to_excel(writer, sheet_name="KQKD", index=False)
        pd.DataFrame(lctt_rows).to_excel(writer, sheet_name="LCTT", index=False)
    raw = buf.getvalue()

    meta = extract_bctc_metadata([("BCTC_2024.xlsx", raw)])
    assert "CÔNG TY CỔ PHẦN CƠ KHÍ MINH QUANG" in meta["name"]
    assert "123.456.789" not in meta["name"]
    assert "Cơ khí" in meta["industry"]

    rows, info = extract_bctc_from_uploaded_files([("BCTC_2024.xlsx", raw)], seed_ticker="MQC")
    assert info["mode"] == "parsed"
    assert info["matched_count"] == 12
    rmap = _rows_to_map(rows)
    assert rmap["110"] == pytest.approx(45.0, abs=0.01)
    assert rmap["130"] == pytest.approx(112.0, abs=0.01)
    assert rmap["140"] == pytest.approx(98.0, abs=0.01)
    # 270 Tổng cộng tài sản = 400 tỷ, không nhầm sang 200 Tài sản dài hạn = 145 tỷ
    assert rmap["270"] == pytest.approx(400.0, abs=0.01)
    assert rmap["310"] == pytest.approx(165.0, abs=0.01)
    assert rmap["320"] == pytest.approx(92.0, abs=0.01)
    assert rmap["400"] == pytest.approx(210.0, abs=0.01)
    assert rmap["10"] == pytest.approx(520.0, abs=0.01)
    assert rmap["11"] == pytest.approx(405.0, abs=0.01)
    # Ưu tiên mã 23 (Chi phí lãi vay = 8.4) đưa vào chỉ tiêu mã 22 thay vì tổng CP tài chính = 11.5
    assert rmap["22"] == pytest.approx(8.4, abs=0.01)
    assert rmap["60"] == pytest.approx(34.5, abs=0.01)
    assert rmap["OCF"] == pytest.approx(41.2, abs=0.01)


def test_pdf_fcs_metadata_no_truncation_and_12_items_vnd_scale():
    """
    PDF tên FCS_Baocaotaichinh_2024_Kiemtoan.pdf có mảnh OCR cắt cụt 'CÔNG TY CỔ' trên trang đầu
    và bảng TT200 bằng VNĐ: nhận diện chuẩn Mã FCS, Tên đầy đủ (không bị 'CÔNG TY CỔ'), Ngành và 12 khoản mục.
    """
    page_cover = (
        "CÔNG TY CỔ\n"
        "PHẦN LƯƠNG THỰC THÀNH PHỐ HỒ CHÍ MINH\n"
        "BÁO CÁO TÀI CHÍNH ĐÃ ĐƯỢC KIỂM TOÁN\n"
        "Cho năm tài chính kết thúc ngày 31/12/2024\n"
    )
    page_cdkt = (
        "BẢNG CÂN ĐỐI KẾ TOÁN\n"
        "Tại ngày 31/12/2024 (Đơn vị tính: VND)\n"
        "Tiền và các khoản tương đương tiền 110 V.01 85.400.000.000 72.100.000.000\n"
        "Các khoản phải thu ngắn hạn 130 V.03 210.500.000.000 198.000.000.000\n"
        "Hàng tồn kho 140 V.04 345.000.000.000 310.000.000.000\n"
        "Tài sản dài hạn 200 V.06 180.000.000.000 175.000.000.000\n"
        "TỔNG CỘNG TÀI SẢN 270 820.900.000.000 755.100.000.000\n"
        "Nợ ngắn hạn 310 V.10 490.000.000.000 450.000.000.000\n"
        "Vay và nợ thuê tài chính ngắn hạn 320 V.11 315.000.000.000 280.000.000.000\n"
        "Vốn chủ sở hữu 400 V.18 295.000.000.000 270.000.000.000\n"
    )
    page_kqkd_lctt = (
        "BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH\n"
        "Doanh thu thuần về bán hàng và CCDV 10 VI.01 1.450.000.000.000 1.320.000.000.000\n"
        "Giá vốn hàng bán 11 VI.02 (1.290.000.000.000) (1.180.000.000.000)\n"
        "Chi phí tài chính 22 VI.05 (24.000.000.000) (21.000.000.000)\n"
        "Trong đó: Chi phí lãi vay 23 VI.05 (19.500.000.000) (17.200.000.000)\n"
        "Lợi nhuận sau thuế thu nhập doanh nghiệp 60 42.300.000.000 35.400.000.000\n"
        "BÁO CÁO LƯU CHUYỂN TIỀN TỆ\n"
        "Lưu chuyển tiền thuần từ hoạt động kinh doanh 20 58.600.000.000 44.100.000.000\n"
    )
    pdf_bytes = _build_pdf_bytes_from_pages([page_cover, page_cdkt, page_kqkd_lctt])
    fname = "FCS_Baocaotaichinh_2024_Kiemtoan.pdf"

    meta = extract_bctc_metadata([(fname, pdf_bytes)])
    assert meta["ticker"] == "FCS"
    assert meta["name"] != "CÔNG TY CỔ"
    assert len(meta["name"]) >= 16
    assert "Foodcosa" in meta["name"] or "Lương thực" in meta["name"]
    assert "Thực phẩm" in meta["industry"]
    assert 2024 in meta["detected_years"]

    rows, info = extract_bctc_from_uploaded_files([(fname, pdf_bytes)], seed_ticker="FCS")
    assert info["mode"] == "parsed"
    assert info["matched_count"] == 12
    assert "VNĐ" in info["unit_note"]
    rmap = _rows_to_map(rows)
    assert rmap["110"] == pytest.approx(85.4, abs=0.05)
    assert rmap["130"] == pytest.approx(210.5, abs=0.05)
    assert rmap["140"] == pytest.approx(345.0, abs=0.05)
    assert rmap["270"] == pytest.approx(820.9, abs=0.05)
    assert rmap["310"] == pytest.approx(490.0, abs=0.05)
    assert rmap["320"] == pytest.approx(315.0, abs=0.05)
    assert rmap["400"] == pytest.approx(295.0, abs=0.05)
    assert rmap["10"] == pytest.approx(1450.0, abs=0.05)
    assert rmap["11"] == pytest.approx(1290.0, abs=0.05)
    assert rmap["22"] == pytest.approx(19.5, abs=0.05)
    assert rmap["60"] == pytest.approx(42.3, abs=0.05)
    assert rmap["OCF"] == pytest.approx(58.6, abs=0.05)


def test_real_agx_2024_pdf_metadata_and_extraction():
    """Kiểm tra file PDF thật AGX_Baocaotaichinh_2024_Kiemtoan_Hopnhat.pdf trong data/bctc_mau."""
    if not os.path.exists(AGX_2024_PDF_PATH):
        pytest.skip("Thiếu file AGX_Baocaotaichinh_2024_Kiemtoan_Hopnhat.pdf")

    with open(AGX_2024_PDF_PATH, "rb") as f:
        raw = f.read()

    fname = os.path.basename(AGX_2024_PDF_PATH)
    meta = extract_bctc_metadata([(fname, raw)])
    assert meta["ticker"] == "AGX"
    assert len(meta["name"]) >= 16
    assert meta["name"] != "CÔNG TY CỔ"
    assert "Thực phẩm" in meta["industry"]
    assert 2024 in meta["detected_years"]

    rows, info = extract_bctc_from_uploaded_files([(fname, raw)], seed_ticker="AGX")
    assert len(rows) == 12
    assert info["mode"] in ("parsed", "ocr_fallback")
    assert all("Số Áp Dụng (tỷ VNĐ)" in r for r in rows)


def test_unit_normalization_vnd_million_billion():
    """Kiểm tra quy đổi đơn vị đồng / triệu đồng / tỷ đồng sang tỷ VNĐ."""
    raw_vnd = {"200": 72_000_000_000_000.0, "511": 62_800_000_000_000.0, "632": -38_900_000_000_000.0, "OCF": -500_000_000_000.0}
    scaled_vnd, note_vnd = _normalize_to_billions(raw_vnd)
    assert "VNĐ" in note_vnd
    assert scaled_vnd["200"] == pytest.approx(72000.0)
    assert scaled_vnd["632"] == pytest.approx(38900.0)  # Trị tuyệt đối cho 632
    assert scaled_vnd["OCF"] == pytest.approx(-500.0)  # Giữ dấu âm cho OCF

    raw_mil = {"200": 450_000.0, "511": 620_000.0, "635": -4_500.0}
    scaled_mil, note_mil = _normalize_to_billions(raw_mil)
    assert "Triệu VNĐ" in note_mil
    assert scaled_mil["200"] == pytest.approx(450.0)
    assert scaled_mil["511"] == pytest.approx(620.0)
    assert scaled_mil["635"] == pytest.approx(4.5)

    raw_bil = {"200": 142.0, "511": 185.0, "60": 12.8}
    scaled_bil, note_bil = _normalize_to_billions(raw_bil)
    assert note_bil == "tỷ VNĐ"
    assert scaled_bil["200"] == pytest.approx(142.0)


# =========================================================================
# 2. UNIT TESTS: LISTED_SAMPLE_CATALOG & Tách biệt FPT / VNM / HPG
# =========================================================================


def test_listed_samples_vnm_hpg_distinct_and_fpt_baseline_preserved():
    """FPT giữ nguyên baseline (89.2 / 4500.0); VNM và HPG có BCTC, CCC, EWS và hạn mức Bước 5 khác biệt."""
    default_5c = _default_5c_stub()
    default_uw = _default_uw_stub()

    assert build_listed_sample_payload("FPT", default_5c, default_uw) is None
    assert "VNM" in LISTED_SAMPLE_CATALOG and "HPG" in LISTED_SAMPLE_CATALOG

    vnm_payload = build_listed_sample_payload("VNM", default_5c, default_uw)
    hpg_payload = build_listed_sample_payload("HPG", default_5c, default_uw)
    assert vnm_payload is not None and hpg_payload is not None

    # Cô lập deep-copy
    vnm_payload["bctc_override_data"][0]["Số Áp Dụng (tỷ VNĐ)"] = 99999.0
    assert LISTED_SAMPLE_CATALOG["VNM"]["bctc_override_data"][0]["Số Áp Dụng (tỷ VNĐ)"] == 25400.0
    vnm_payload = build_listed_sample_payload("VNM", default_5c, default_uw)

    # BCTC 12 khoản mục khác biệt rõ ràng giữa VNM và HPG
    vnm_map = _rows_to_map(vnm_payload["bctc_override_data"])
    hpg_map = _rows_to_map(hpg_payload["bctc_override_data"])
    assert vnm_map["270"] == pytest.approx(55050.0)
    assert hpg_map["270"] == pytest.approx(212500.0)
    assert vnm_map != hpg_map

    # CCC, EWS, quant_score và hạn mức Bước 5 khác biệt thực sự
    dyn_vnm = compute_dynamic_appraisal_metrics(
        vnm_payload["bctc_override_data"], vnm_payload["company"], vnm_payload["qual_criteria_state"]
    )
    dyn_hpg = compute_dynamic_appraisal_metrics(
        hpg_payload["bctc_override_data"], hpg_payload["company"], hpg_payload["qual_criteria_state"]
    )
    assert dyn_vnm["ccc"]["ccc"] != dyn_hpg["ccc"]["ccc"]
    assert dyn_vnm["ews"]["Altman_Z_Prime"]["score"] != dyn_hpg["ews"]["Altman_Z_Prime"]["score"]
    assert dyn_vnm["quant_score"] != dyn_hpg["quant_score"]
    assert vnm_payload["underwriting_inputs"]["rev_plan"] == pytest.approx(6800.0)
    assert hpg_payload["underwriting_inputs"]["rev_plan"] == pytest.approx(15000.0)
    assert vnm_payload["underwriting_inputs"]["proposed_limit"] == pytest.approx(350.0)
    assert hpg_payload["underwriting_inputs"]["proposed_limit"] == pytest.approx(800.0)


# =========================================================================
# 3. STREAMLIT APPTEST: Khởi động sạch, Đồng bộ Khung Xanh lá, Mẫu & Kho chung
# =========================================================================


@pytest.mark.slow
def test_apptest_fresh_boot_upload_fields_empty_with_placeholders(isolated_cloud_db):
    """Màn hình mới khởi động: 3 ô thông tin DN ở Khung Xanh lá phải trống (không còn ANPHAT_CORP) kèm placeholder."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception
    assert at.session_state["profile_loaded"] is False

    assert at.session_state["upload_ticker_input"] == ""
    assert at.session_state["upload_company_name_input"] == ""
    assert at.session_state["upload_industry_input"] == ""

    tk_w = _get_text_input_by_key_or_label(at, "Mã DN / Ticker")
    nm_w = _get_text_input_by_key_or_label(at, "Tên Doanh nghiệp")
    ind_w = _get_text_input_by_key_or_label(at, "Ngành nghề kinh doanh")
    assert tk_w is not None and nm_w is not None and ind_w is not None
    assert tk_w.value == "" and nm_w.value == "" and ind_w.value == ""
    assert "ANPHAT" not in tk_w.value.upper()
    assert bool(getattr(tk_w.proto, "placeholder", ""))
    assert bool(getattr(nm_w.proto, "placeholder", ""))
    assert bool(getattr(ind_w.proto, "placeholder", ""))


@pytest.mark.slow
def test_apptest_red_box_samples_fpt_vnm_hpg_sync_green_box_and_differ(isolated_cloud_db):
    """
    Nạp lần lượt FPT, VNM, HPG ở Khung Đỏ (step1_sample_picker):
    - Không bị StreamlitAPIException khi đồng bộ 3 ô Khung Xanh lá.
    - 3 ô Khung Xanh lá tự cập nhật đúng theo từng mã.
    - FPT giữ baseline (quant_score == 89.2, rev_plan == 4500.0).
    - VNM và HPG có CCC (Bước 2), EWS (Bước 3) và Hạn mức (Bước 5) khác biệt thực sự với FPT và với nhau.
    """
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    snapshots = {}
    for tk in ("FPT", "VNM", "HPG"):
        at.segmented_control[0].set_value(STEP_A1).run()
        assert not at.exception

        picker = next((s for s in at.selectbox if "Chọn doanh nghiệp mẫu" in (s.label or "")), None)
        assert picker is not None
        picker.set_value(tk).run()
        assert not at.exception

        btn = next((b for b in at.button if f"Nạp hồ sơ mẫu {tk}" in (b.label or "")), None)
        assert btn is not None, f"Không thấy nút nạp mẫu {tk}"
        btn.click().run()
        assert not at.exception, f"Lỗi Streamlit khi nạp mẫu {tk}: {at.exception}"

        # Kiểm tra Khung Xanh lá tự đồng bộ
        assert at.session_state["profile_loaded"] is True
        assert at.session_state["active_company"]["ticker"] == tk
        assert at.session_state["upload_ticker_input"] == tk
        assert at.session_state["upload_company_name_input"] == at.session_state["active_company"]["name"]
        assert at.session_state["upload_industry_input"] == at.session_state["active_company"]["industry"]

        # Kiểm tra Bước 2 (CCC), Bước 3 (EWS), Bước 5 (Hạn mức & PDF)
        at.segmented_control[0].set_value(STEP_A2).run()
        assert not at.exception
        at.segmented_control[0].set_value(STEP_A3).run()
        assert not at.exception
        at.segmented_control[0].set_value(STEP_A5).run()
        assert not at.exception
        assert not [e.value for e in at.error if "Lỗi tạo tệp PDF" in e.value]

        rev_input = next((n for n in at.number_input if "Doanh thu kế hoạch" in (n.label or "")), None)
        prop_input = next((n for n in at.number_input if "Hạn mức tín dụng đề xuất" in (n.label or "")), None)
        assert rev_input is not None and prop_input is not None

        dyn = compute_dynamic_appraisal_metrics(
            at.session_state["bctc_override_data"],
            at.session_state["active_company"],
            at.session_state["qual_criteria_state"],
        )
        snapshots[tk] = {
            "quant_score": dyn["quant_score"],
            "ccc": dyn["ccc"]["ccc"],
            "altman_z": dyn["ews"]["Altman_Z_Prime"]["score"],
            "rev_plan": float(rev_input.value),
            "proposed_limit": float(prop_input.value),
        }

    # Baseline FPT giữ nguyên
    assert snapshots["FPT"]["quant_score"] == pytest.approx(89.2, abs=0.05)
    assert snapshots["FPT"]["rev_plan"] == pytest.approx(4500.0, abs=0.1)

    # Khác biệt thực sự giữa 3 mã
    assert len({snapshots[k]["ccc"] for k in ("FPT", "VNM", "HPG")}) == 3
    assert len({snapshots[k]["altman_z"] for k in ("FPT", "VNM", "HPG")}) == 3
    assert len({snapshots[k]["rev_plan"] for k in ("FPT", "VNM", "HPG")}) == 3
    assert len({snapshots[k]["proposed_limit"] for k in ("FPT", "VNM", "HPG")}) == 3


@pytest.mark.slow
def test_apptest_pink_box_cloud_load_syncs_green_box_and_close_clears_all(isolated_cloud_db):
    """
    Lưu hồ sơ vào Kho chung (isolated_cloud_db), đóng hồ sơ -> 3 ô Khung Xanh lá bị xóa sạch;
    nạp lại từ Kho chung (Khung Hồng) -> tự đồng bộ 3 ô Khung Xanh lá không lỗi StreamlitAPIException.
    """
    db_cloud, _ = isolated_cloud_db
    vnm_payload = build_listed_sample_payload("VNM", _default_5c_stub(), _default_uw_stub())
    ok, _ = db_cloud.save_company_profile(
        company=vnm_payload["company"],
        bctc_override_data=vnm_payload["bctc_override_data"],
        qual_criteria=vnm_payload["qual_criteria_state"],
        quant_w_pct=60,
        underwriting_inputs=vnm_payload["underwriting_inputs"],
        operator="QA Engineer",
    )
    assert ok

    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    # Nạp từ Khung Hồng (Kho chung)
    load_cloud_btn = next((b for b in at.button if "Tải Hồ Sơ VNM Từ Kho Chung" in (b.label or "")), None)
    assert load_cloud_btn is not None
    load_cloud_btn.click().run()
    assert not at.exception, f"Lỗi khi tải hồ sơ từ Kho chung: {at.exception}"

    assert at.session_state["profile_loaded"] is True
    assert at.session_state["upload_ticker_input"] == "VNM"
    assert at.session_state["upload_company_name_input"] == "CTCP Sữa Việt Nam (Vinamilk)"
    assert at.session_state["upload_industry_input"] == "Thực phẩm & Tiêu dùng"

    # Chuyển sang Bước 2 rồi bấm "Đóng hồ sơ / Nạp hồ sơ khác"
    at.segmented_control[0].set_value(STEP_A2).run()
    assert not at.exception

    close_btn = next((b for b in at.button if "Đóng hồ sơ" in (b.label or "")), None)
    assert close_btn is not None
    close_btn.click().run()
    assert not at.exception

    assert at.session_state["profile_loaded"] is False
    assert at.session_state["active_company"] is None
    assert at.session_state["upload_ticker_input"] == ""
    assert at.session_state["upload_company_name_input"] == ""
    assert at.session_state["upload_industry_input"] == ""


@pytest.mark.slow
def test_apptest_luong_b_vnm_hpg_disbursement_flow(isolated_cloud_db):
    """Luồng B (disbursement_flow.py): nạp nhanh VNM và HPG, đi hết B1 -> B2 -> B3 không lỗi."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    mode_radio = next((r for r in at.radio if "Mục đích sử dụng" in (r.label or "")), None)
    assert mode_radio is not None
    mode_radio.set_value(MODE_LUONG_B).run()
    assert not at.exception

    for tk, expected_contract in (("VNM", "HĐTD-2026/0205-VNM"), ("HPG", "HĐTD-2026/0319-HPG")):
        at.segmented_control[0].set_value("B1. Hợp Đồng Tín Dụng & Hạn Mức").run()
        picker = next((s for s in at.selectbox if "Khách hàng hiện hữu mẫu" in (s.label or "")), None)
        assert picker is not None
        picker.set_value(tk).run()

        btn = next((b for b in at.button if f"Nạp nhanh KH & HĐTD mẫu {tk}" in (b.label or "")), None)
        assert btn is not None
        btn.click().run()
        assert not at.exception
        assert at.session_state["underwriting_inputs"]["credit_contract"]["contract_no"] == expected_contract

        at.segmented_control[0].set_value(STEP_B2).run()
        assert not at.exception
        at.segmented_control[0].set_value(STEP_B3).run()
        assert not at.exception
        assert not [e.value for e in at.error if "Lỗi tạo tệp PDF" in e.value]


@pytest.mark.slow
def test_apptest_close_profile_from_step1_clears_green_box(isolated_cloud_db):
    """Đóng hồ sơ ngay tại Bước 1 vẫn xóa sạch 3 ô Khung Xanh lá về rỗng không lỗi."""
    at = AppTest.from_file(STREAMLIT_APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="quick_select_luong_a").click().run()
    assert not at.exception

    # Giả lập trạng thái đang mở hồ sơ có dữ liệu ở 3 ô Khung Xanh lá
    at.session_state["profile_loaded"] = True
    at.session_state["active_company"] = {
        "name": "CTCP FPT",
        "ticker": "FPT",
        "industry": "Công nghệ thông tin & Viễn thông",
        "age": 15,
        "quant_score": 89.2,
    }
    at.session_state["upload_ticker_input"] = "FPT"
    at.session_state["upload_company_name_input"] = "CTCP FPT"
    at.session_state["upload_industry_input"] = "Công nghệ thông tin & Viễn thông"
    at.run()
    assert not at.exception

    close_btn = next((b for b in at.button if "Đóng hồ sơ" in (b.label or "")), None)
    assert close_btn is not None
    close_btn.click().run()
    assert not at.exception
    assert at.session_state["profile_loaded"] is False
    assert at.session_state["upload_ticker_input"] == ""
    assert at.session_state["upload_company_name_input"] == ""
    assert at.session_state["upload_industry_input"] == ""


def test_panel_excel_gross_profit_does_not_shadow_ocf():
    """Bảng ngang có cột Gross_Profit [20] đứng trước OCF [20 LCTT]: phải lấy đúng cột OCF [20 LCTT]."""
    df_panel = pd.DataFrame(
        [
            {
                "Mã chứng khoán": "TEST",
                "Tên doanh nghiệp": "CTCP Kiểm Thử Bảng Ngang",
                "Ngành": "Thương mại",
                "Năm tài chính": 2024,
                "Cash_Equivalents\n[110]": 3_000_000_000,
                "Current_Receivables\n[130]": 5_000_000_000,
                "Inventories\n[140]": 6_000_000_000,
                "Total_Assets\n[270]": 25_000_000_000,
                "Current_Liabilities\n[310]": 8_000_000_000,
                "Equity\n[400]": 13_000_000_000,
                "Net_Sales\n[10]": 45_000_000_000,
                "COGS\n[11]": 35_000_000_000,
                "Gross_Profit\n[20]": 10_000_000_000,
                "Interest_Expense\n[23]": 800_000_000,
                "Net_Income\n[60]": 2_900_000_000,
                "OCF\n[20 LCTT]": 4_200_000_000,
            }
        ]
    )
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df_panel.to_excel(writer, sheet_name="GroundTruth", index=False)

    rows, info = extract_bctc_from_uploaded_files([("panel.xlsx", buf.getvalue())], seed_ticker="TEST")
    assert info["mode"] == "parsed"
    rmap = _rows_to_map(rows)
    assert rmap["OCF"] == pytest.approx(4.2, abs=0.01)

