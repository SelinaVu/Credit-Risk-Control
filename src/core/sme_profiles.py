# -*- coding: utf-8 -*-
"""
sme_profiles.py
---------------
Kho Hồ sơ Mẫu SME Thực tế (Ẩn danh hóa) & Công cụ Bảo mật Định danh Khách hàng (PII Masking)
phục vụ Giai đoạn 4 (Góp ý Cô Thy & Thầy Khoa về đối tượng SME, nguồn dữ liệu và Phòng Lab Ngân hàng).
"""

from __future__ import annotations

import copy
import hashlib
from typing import Any, Dict, List


SME_SAMPLE_CATALOG: Dict[str, Dict[str, Any]] = {
    "SME_MECH": {
        "company": {
            "name": "Công ty TNHH Cơ Khí Chính Xác Tân Bình [SME Ẩn danh]",
            "ticker": "SME_MECH",
            "industry": "Sản xuất Linh kiện Cơ khí & Khuôn mẫu",
            "age": 9,
            "quant_score": 81.5,
            "segment": "SME Sản xuất (DT 100 – 300 tỷ)",
            "data_origin": "Hồ sơ thực hành Lab Ngân hàng (Đã ẩn danh)",
        },
        "bctc_override_data": [
            {"Mã Số": "110", "Khoản Mục Kế Toán": "Tiền và tương đương tiền", "Số Gốc OCR (tỷ VNĐ)": 14.5, "Số Áp Dụng (tỷ VNĐ)": 14.5, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "130", "Khoản Mục Kế Toán": "Các khoản phải thu ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 42.0, "Số Áp Dụng (tỷ VNĐ)": 42.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "140", "Khoản Mục Kế Toán": "Hàng tồn kho ròng", "Số Gốc OCR (tỷ VNĐ)": 36.5, "Số Áp Dụng (tỷ VNĐ)": 36.5, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "200", "Khoản Mục Kế Toán": "Tổng Tài sản", "Số Gốc OCR (tỷ VNĐ)": 142.0, "Số Áp Dụng (tỷ VNĐ)": 142.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "310", "Khoản Mục Kế Toán": "Nợ ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 64.0, "Số Áp Dụng (tỷ VNĐ)": 64.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "311", "Khoản Mục Kế Toán": "Vay và nợ thuê tài chính ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 38.0, "Số Áp Dụng (tỷ VNĐ)": 38.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "400", "Khoản Mục Kế Toán": "Vốn chủ sở hữu", "Số Gốc OCR (tỷ VNĐ)": 66.0, "Số Áp Dụng (tỷ VNĐ)": 66.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "511", "Khoản Mục Kế Toán": "Doanh thu thuần bán hàng & CCDV", "Số Gốc OCR (tỷ VNĐ)": 185.0, "Số Áp Dụng (tỷ VNĐ)": 185.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "632", "Khoản Mục Kế Toán": "Giá vốn hàng bán", "Số Gốc OCR (tỷ VNĐ)": 146.0, "Số Áp Dụng (tỷ VNĐ)": 146.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "635", "Khoản Mục Kế Toán": "Chi phí tài chính (Lãi vay)", "Số Gốc OCR (tỷ VNĐ)": 3.4, "Số Áp Dụng (tỷ VNĐ)": 3.4, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "60", "Khoản Mục Kế Toán": "Lợi nhuận sau thuế TNDN", "Số Gốc OCR (tỷ VNĐ)": 12.8, "Số Áp Dụng (tỷ VNĐ)": 12.8, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "OCF", "Khoản Mục Kế Toán": "Lưu chuyển tiền thuần từ HĐKD", "Số Gốc OCR (tỷ VNĐ)": 16.2, "Số Áp Dụng (tỷ VNĐ)": 16.2, "Lý Do Điều Chỉnh (Remark)": ""},
        ],
        "qual_overrides": {
            "c3_audit_firm": {"val": 55, "text": "Kiểm toán nhỏ địa phương (55đ)"},
            "c3_audit_opinion": {"val": 100, "text": "Chấp nhận toàn phần (100đ)"},
            "c4_market_position": {"val": 60, "text": "Quy mô trung bình (60đ)"},
        },
        "underwriting_inputs": {
            "rev_plan": 210.0,
            "cost_plan": 168.0,
            "wctr": 3.6,
            "proposed_limit": 35.0,
            "loan_term": "12 tháng",
            "collateral_val": 52.0,
            "expert_recommendations": "Khách hàng SME gia công cơ khí cho FDI; yêu cầu giải ngân trực tiếp cho nhà cung cấp thép theo từng đơn hàng PO.",
            "credit_contract": {
                "contract_no": "HĐTD-SME-2026/0412-MECH",
                "signed_date": "12/02/2026",
                "expiry_date": "12/02/2027",
                "approved_limit_bil": 40.0,
                "outstanding_bil": 18.0,
                "collateral_locked_bil": 55.0,
                "collateral_desc": "Nhà xưởng KCN Vĩnh Lộc & 04 máy phay CNC Mazak",
                "committed_ltv_pct": 75.0,
                "max_kunn_months": 5,
            },
            "disbursement_request": {
                "kunn_no": "KUNN-MECH-2026-04",
                "disbursement_amount_bil": 12.0,
                "requested_kunn_months": 4,
                "beneficiary_supplier": "Công ty TNHH Thép Đặc Biệt Posco VN",
                "disbursement_purpose": "Thanh toán lô thép hợp kim phục vụ đơn hàng khuôn mẫu Q4",
                "chk_cic_clean": True,
                "chk_tax_clean": True,
                "chk_collateral_valid": True,
                "chk_cashflow_routed": True,
                "officer_note": "",
            },
            "product_cycles": [
                {
                    "product_name": "Khuôn dập chi tiết ô tô (Chu kỳ dài)",
                    "supplier_name": "Thép Đặc Biệt Posco VN",
                    "days_raw_material": 15.0,
                    "days_wip": 35.0,
                    "days_finished_goods": 10.0,
                    "days_selling": 5.0,
                    "days_collection": 45.0,
                    "disbursement_allocated_bil": 8.5,
                    "repayment_plan_days": 120.0,
                },
                {
                    "product_name": "Chốt trục & Bulong chuẩn (Quay vòng nhanh)",
                    "supplier_name": "Kim Khí Tân Tạo",
                    "days_raw_material": 4.0,
                    "days_wip": 5.0,
                    "days_finished_goods": 3.0,
                    "days_selling": 2.0,
                    "days_collection": 10.0,
                    "disbursement_allocated_bil": 3.5,
                    "repayment_plan_days": 45.0,
                },
            ],
            "voucher_checks": [
                {"stage": "1. Mua nguyên vật liệu", "doc_type": "HĐ mua thép + Hóa đơn GTGT + PNK", "doc_ref": "HĐ-POSCO-22 / VAT #09124", "book_amount_bil": 12.00, "doc_amount_bil": 12.00},
                {"stage": "2. Sản xuất & Bán thành phẩm", "doc_type": "Lệnh SX + Định mức phôi thép", "doc_ref": "LSX-CNC-088", "book_amount_bil": 14.20, "doc_amount_bil": 14.20},
                {"stage": "3. Xuất kho & Nghiệm thu", "doc_type": "PO FDI + PXK + Biên bản nghiệm thu", "doc_ref": "PO-DENSO-441", "book_amount_bil": 17.50, "doc_amount_bil": 17.50},
            ],
        },
    },
    "SME_FMCG": {
        "company": {
            "name": "CTCP Phân Phối Thực Phẩm Miền Nam [SME Ẩn danh]",
            "ticker": "SME_FMCG",
            "industry": "Thương mại Phân phối Hàng tiêu dùng nhanh",
            "age": 7,
            "quant_score": 83.0,
            "segment": "SME Thương mại (DT 200 – 500 tỷ)",
            "data_origin": "Hồ sơ thực hành Lab Ngân hàng (Đã ẩn danh)",
        },
        "bctc_override_data": [
            {"Mã Số": "110", "Khoản Mục Kế Toán": "Tiền và tương đương tiền", "Số Gốc OCR (tỷ VNĐ)": 18.0, "Số Áp Dụng (tỷ VNĐ)": 18.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "130", "Khoản Mục Kế Toán": "Các khoản phải thu ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 46.0, "Số Áp Dụng (tỷ VNĐ)": 46.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "140", "Khoản Mục Kế Toán": "Hàng tồn kho ròng", "Số Gốc OCR (tỷ VNĐ)": 38.0, "Số Áp Dụng (tỷ VNĐ)": 38.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "200", "Khoản Mục Kế Toán": "Tổng Tài sản", "Số Gốc OCR (tỷ VNĐ)": 165.0, "Số Áp Dụng (tỷ VNĐ)": 165.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "310", "Khoản Mục Kế Toán": "Nợ ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 82.0, "Số Áp Dụng (tỷ VNĐ)": 82.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "311", "Khoản Mục Kế Toán": "Vay và nợ thuê tài chính ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 44.0, "Số Áp Dụng (tỷ VNĐ)": 44.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "400", "Khoản Mục Kế Toán": "Vốn chủ sở hữu", "Số Gốc OCR (tỷ VNĐ)": 73.0, "Số Áp Dụng (tỷ VNĐ)": 73.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "511", "Khoản Mục Kế Toán": "Doanh thu thuần bán hàng & CCDV", "Số Gốc OCR (tỷ VNĐ)": 320.0, "Số Áp Dụng (tỷ VNĐ)": 320.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "632", "Khoản Mục Kế Toán": "Giá vốn hàng bán", "Số Gốc OCR (tỷ VNĐ)": 278.0, "Số Áp Dụng (tỷ VNĐ)": 278.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "635", "Khoản Mục Kế Toán": "Chi phí tài chính (Lãi vay)", "Số Gốc OCR (tỷ VNĐ)": 3.8, "Số Áp Dụng (tỷ VNĐ)": 3.8, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "60", "Khoản Mục Kế Toán": "Lợi nhuận sau thuế TNDN", "Số Gốc OCR (tỷ VNĐ)": 11.5, "Số Áp Dụng (tỷ VNĐ)": 11.5, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "OCF", "Khoản Mục Kế Toán": "Lưu chuyển tiền thuần từ HĐKD", "Số Gốc OCR (tỷ VNĐ)": 15.4, "Số Áp Dụng (tỷ VNĐ)": 15.4, "Lý Do Điều Chỉnh (Remark)": ""},
        ],
        "qual_overrides": {
            "c3_audit_firm": {"val": 85, "text": "Top 10 uy tín trong nước (85đ)"},
            "c3_audit_opinion": {"val": 100, "text": "Chấp nhận toàn phần (100đ)"},
            "c4_market_position": {"val": 60, "text": "Quy mô trung bình (60đ)"},
        },
        "underwriting_inputs": {
            "rev_plan": 360.0,
            "cost_plan": 312.0,
            "wctr": 6.5,
            "proposed_limit": 45.0,
            "loan_term": "12 tháng",
            "collateral_val": 65.0,
            "expert_recommendations": "Nhà phân phối cấp 1 khu vực Đông Nam Bộ; dòng tiền qua POS/chuyển khoản minh bạch.",
            "credit_contract": {
                "contract_no": "HĐTD-SME-2026/0518-FMCG",
                "signed_date": "01/03/2026",
                "expiry_date": "01/03/2027",
                "approved_limit_bil": 50.0,
                "outstanding_bil": 22.0,
                "collateral_locked_bil": 68.0,
                "collateral_desc": "Bất động sản kho bãi Bình Dương & Bảo lãnh thanh toán hãng",
                "committed_ltv_pct": 75.0,
                "max_kunn_months": 3,
            },
            "disbursement_request": {
                "kunn_no": "KUNN-FMCG-2026-09",
                "disbursement_amount_bil": 15.0,
                "requested_kunn_months": 3,
                "beneficiary_supplier": "Công ty TNHH Quốc Tế Hàng Tiêu Dùng Việt",
                "disbursement_purpose": "Nhập lô hàng dự trữ cao điểm cuối năm cho chuỗi siêu thị",
                "chk_cic_clean": True,
                "chk_tax_clean": True,
                "chk_collateral_valid": True,
                "chk_cashflow_routed": True,
                "officer_note": "",
            },
            "product_cycles": [
                {
                    "product_name": "Nhóm Sữa & Đồ uống đóng hộp (Kênh GT)",
                    "supplier_name": "Hàng Tiêu Dùng Việt",
                    "days_raw_material": 0.0,
                    "days_wip": 0.0,
                    "days_finished_goods": 12.0,
                    "days_selling": 3.0,
                    "days_collection": 15.0,
                    "disbursement_allocated_bil": 9.0,
                    "repayment_plan_days": 45.0,
                },
                {
                    "product_name": "Nhóm Thực phẩm khô cung ứng Siêu thị (Kênh MT)",
                    "supplier_name": "Thực Phẩm Á Châu",
                    "days_raw_material": 0.0,
                    "days_wip": 0.0,
                    "days_finished_goods": 18.0,
                    "days_selling": 4.0,
                    "days_collection": 45.0,
                    "disbursement_allocated_bil": 6.0,
                    "repayment_plan_days": 90.0,
                },
            ],
            "voucher_checks": [
                {"stage": "1. Mua hàng hóa đầu vào", "doc_type": "Đơn đặt hàng đại lý + Hóa đơn GTGT", "doc_ref": "PO-DIST-901 / VAT #77210", "book_amount_bil": 15.00, "doc_amount_bil": 15.00},
                {"stage": "2. Nhập kho phân phối", "doc_type": "Phiếu nhập kho WMS", "doc_ref": "PNK-BD-3302", "book_amount_bil": 15.00, "doc_amount_bil": 15.00},
                {"stage": "3. Giao hàng chuỗi siêu thị", "doc_type": "Phiếu xuất kho + Biên bản giao nhận", "doc_ref": "PXK-MT-4410", "book_amount_bil": 17.25, "doc_amount_bil": 17.25},
            ],
        },
    },
    "SME_WOOD": {
        "company": {
            "name": "Công ty TNHH Chế Biến Gỗ Xuất Khẩu Nam Việt [SME Ẩn danh]",
            "ticker": "SME_WOOD",
            "industry": "Chế biến Gỗ & Nội thất Xuất khẩu",
            "age": 6,
            "quant_score": 68.5,
            "segment": "SME Xuất khẩu (DT 150 – 300 tỷ)",
            "data_origin": "Hồ sơ thực hành Lab Ngân hàng (Đã ẩn danh - Kịch bản Cảnh báo)",
        },
        "bctc_override_data": [
            {"Mã Số": "110", "Khoản Mục Kế Toán": "Tiền và tương đương tiền", "Số Gốc OCR (tỷ VNĐ)": 6.2, "Số Áp Dụng (tỷ VNĐ)": 6.2, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "130", "Khoản Mục Kế Toán": "Các khoản phải thu ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 98.0, "Số Áp Dụng (tỷ VNĐ)": 98.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "140", "Khoản Mục Kế Toán": "Hàng tồn kho ròng", "Số Gốc OCR (tỷ VNĐ)": 62.0, "Số Áp Dụng (tỷ VNĐ)": 62.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "200", "Khoản Mục Kế Toán": "Tổng Tài sản", "Số Gốc OCR (tỷ VNĐ)": 210.0, "Số Áp Dụng (tỷ VNĐ)": 210.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "310", "Khoản Mục Kế Toán": "Nợ ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 128.0, "Số Áp Dụng (tỷ VNĐ)": 128.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "311", "Khoản Mục Kế Toán": "Vay và nợ thuê tài chính ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 86.0, "Số Áp Dụng (tỷ VNĐ)": 86.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "400", "Khoản Mục Kế Toán": "Vốn chủ sở hữu", "Số Gốc OCR (tỷ VNĐ)": 68.0, "Số Áp Dụng (tỷ VNĐ)": 68.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "511", "Khoản Mục Kế Toán": "Doanh thu thuần bán hàng & CCDV", "Số Gốc OCR (tỷ VNĐ)": 215.0, "Số Áp Dụng (tỷ VNĐ)": 215.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "632", "Khoản Mục Kế Toán": "Giá vốn hàng bán", "Số Gốc OCR (tỷ VNĐ)": 178.0, "Số Áp Dụng (tỷ VNĐ)": 178.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "635", "Khoản Mục Kế Toán": "Chi phí tài chính (Lãi vay)", "Số Gốc OCR (tỷ VNĐ)": 7.8, "Số Áp Dụng (tỷ VNĐ)": 7.8, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "60", "Khoản Mục Kế Toán": "Lợi nhuận sau thuế TNDN", "Số Gốc OCR (tỷ VNĐ)": 9.5, "Số Áp Dụng (tỷ VNĐ)": 9.5, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "OCF", "Khoản Mục Kế Toán": "Lưu chuyển tiền thuần từ HĐKD", "Số Gốc OCR (tỷ VNĐ)": -8.4, "Số Áp Dụng (tỷ VNĐ)": -8.4, "Lý Do Điều Chỉnh (Remark)": ""},
        ],
        "qual_overrides": {
            "c3_audit_firm": {"val": 20, "text": "Chưa được kiểm toán (20đ)"},
            "c3_audit_opinion": {"val": 70, "text": "Chấp nhận toàn phần có nhấn mạnh (70đ)"},
            "c5_customer_concentration": {"val": 45, "text": "Top 3 KH chiếm 50% - 75% (45đ)"},
        },
        "underwriting_inputs": {
            "rev_plan": 230.0,
            "cost_plan": 190.0,
            "wctr": 2.2,
            "proposed_limit": 60.0,
            "loan_term": "12 tháng",
            "collateral_val": 85.0,
            "expert_recommendations": "Cảnh báo OCF âm và phải thu kéo dài; chỉ giải ngân khi có L/C không hủy ngang và kiểm tra tờ khai hải quan gốc.",
            "credit_contract": {
                "contract_no": "HĐTD-SME-2026/0699-WOOD",
                "signed_date": "15/03/2026",
                "expiry_date": "15/03/2027",
                "approved_limit_bil": 70.0,
                "outstanding_bil": 52.0,
                "collateral_locked_bil": 90.0,
                "collateral_desc": "Nhà máy chế biến gỗ Tân Uyên & Quyền đòi nợ L/C xuất khẩu",
                "committed_ltv_pct": 70.0,
                "max_kunn_months": 5,
            },
            "disbursement_request": {
                "kunn_no": "KUNN-WOOD-2026-07",
                "disbursement_amount_bil": 16.0,
                "requested_kunn_months": 4,
                "beneficiary_supplier": "Công ty TNHH Gỗ Nguyên Liệu FSC Đồng Nai",
                "disbursement_purpose": "Mua gỗ sồi sấy nguyên liệu cho đơn hàng nội thất EU",
                "chk_cic_clean": True,
                "chk_tax_clean": True,
                "chk_collateral_valid": True,
                "chk_cashflow_routed": False,
                "officer_note": "",
            },
            "product_cycles": [
                {
                    "product_name": "Bộ bàn ghế gỗ sồi xuất khẩu EU (Sấy & Gia công dài)",
                    "supplier_name": "Gỗ Nguyên Liệu FSC Đồng Nai",
                    "days_raw_material": 30.0,
                    "days_wip": 45.0,
                    "days_finished_goods": 20.0,
                    "days_selling": 10.0,
                    "days_collection": 60.0,
                    "disbursement_allocated_bil": 16.0,
                    "repayment_plan_days": 120.0,
                }
            ],
            "voucher_checks": [
                {"stage": "1. Mua gỗ nguyên liệu", "doc_type": "HĐ mua gỗ FSC + Hóa đơn GTGT", "doc_ref": "HĐ-FSC-77 / VAT #11092", "book_amount_bil": 16.00, "doc_amount_bil": 14.20},
                {"stage": "2. Xưởng sấy & Gia công", "doc_type": "Phiếu xuất sấy + Lệnh SX", "doc_ref": "LSX-WOOD-39", "book_amount_bil": 18.50, "doc_amount_bil": 18.50},
            ],
        },
    },
}


def build_sme_sample_payload(
    ticker: str,
    default_5c_data: Dict[str, Any],
    default_uw_inputs: Dict[str, Any],
) -> Dict[str, Any] | None:
    """Xây dựng payload hồ sơ SME hoàn chỉnh (BCTC, 5Cs, HĐTD, Chu kỳ mặt hàng & Chứng từ)."""
    tk = str(ticker or "").strip().upper()
    spec = SME_SAMPLE_CATALOG.get(tk)
    if not spec:
        return None

    qual_state = copy.deepcopy(default_5c_data)
    for k, patch in spec.get("qual_overrides", {}).items():
        if k in qual_state and isinstance(patch, dict):
            qual_state[k].update(patch)

    uw_state = copy.deepcopy(default_uw_inputs)
    uw_state.update(copy.deepcopy(spec.get("underwriting_inputs", {})))

    return {
        "company": copy.deepcopy(spec["company"]),
        "bctc_override_data": copy.deepcopy(spec["bctc_override_data"]),
        "qual_criteria_state": qual_state,
        "quant_w_pct": 60,
        "underwriting_inputs": uw_state,
        "source": "Kho Hồ sơ Thực hành SME (Ẩn danh)",
        "updated_by": "Hội đồng Chuyên môn Lab Ngân hàng",
    }


LISTED_SAMPLE_CATALOG: Dict[str, Dict[str, Any]] = {
    "VNM": {
        "company": {
            "name": "CTCP Sữa Việt Nam (Vinamilk)",
            "ticker": "VNM",
            "industry": "Thực phẩm & Tiêu dùng",
            "age": 22,
            "quant_score": 86.8,
            "segment": "DN Niêm yết (HOSE)",
            "data_origin": "BCTC Kiểm toán Công khai (HOSE)",
        },
        "bctc_override_data": [
            {"Mã Số": "110", "Khoản Mục Kế Toán": "Tiền và tương đương tiền", "Số Gốc OCR (tỷ VNĐ)": 25400.0, "Số Áp Dụng (tỷ VNĐ)": 25400.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "130", "Khoản Mục Kế Toán": "Các khoản phải thu ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 6250.0, "Số Áp Dụng (tỷ VNĐ)": 6250.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "140", "Khoản Mục Kế Toán": "Hàng tồn kho ròng", "Số Gốc OCR (tỷ VNĐ)": 6120.0, "Số Áp Dụng (tỷ VNĐ)": 6120.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "200", "Khoản Mục Kế Toán": "Tổng Tài sản", "Số Gốc OCR (tỷ VNĐ)": 55050.0, "Số Áp Dụng (tỷ VNĐ)": 55050.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "310", "Khoản Mục Kế Toán": "Nợ ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 18600.0, "Số Áp Dụng (tỷ VNĐ)": 18600.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "311", "Khoản Mục Kế Toán": "Vay và nợ thuê tài chính ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 8150.0, "Số Áp Dụng (tỷ VNĐ)": 8150.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "400", "Khoản Mục Kế Toán": "Vốn chủ sở hữu", "Số Gốc OCR (tỷ VNĐ)": 35800.0, "Số Áp Dụng (tỷ VNĐ)": 35800.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "511", "Khoản Mục Kế Toán": "Doanh thu thuần bán hàng & CCDV", "Số Gốc OCR (tỷ VNĐ)": 61780.0, "Số Áp Dụng (tỷ VNĐ)": 61780.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "632", "Khoản Mục Kế Toán": "Giá vốn hàng bán", "Số Gốc OCR (tỷ VNĐ)": 36190.0, "Số Áp Dụng (tỷ VNĐ)": 36190.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "635", "Khoản Mục Kế Toán": "Chi phí tài chính (Lãi vay)", "Số Gốc OCR (tỷ VNĐ)": 420.0, "Số Áp Dụng (tỷ VNĐ)": 420.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "60", "Khoản Mục Kế Toán": "Lợi nhuận sau thuế TNDN", "Số Gốc OCR (tỷ VNĐ)": 9450.0, "Số Áp Dụng (tỷ VNĐ)": 9450.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "OCF", "Khoản Mục Kế Toán": "Lưu chuyển tiền thuần từ HĐKD", "Số Gốc OCR (tỷ VNĐ)": 9820.0, "Số Áp Dụng (tỷ VNĐ)": 9820.0, "Lý Do Điều Chỉnh (Remark)": ""},
        ],
        "qual_overrides": {
            "c1_owner_commitment": {"val": 100, "text": "Nắm giữ chi phối > 51% (100đ)"},
            "c4_cyclical_risk": {"val": 95, "text": "Kháng chu kỳ / Thiết yếu (95đ)"},
            "c5_bargaining_power": {"val": 100, "text": "Vị thế áp đảo (thu tiền ngay, nợ NCC dài) (100đ)"},
        },
        "underwriting_inputs": {
            "rev_plan": 6800.0,
            "cost_plan": 4100.0,
            "wctr": 9.8,
            "proposed_limit": 350.0,
            "loan_term": "12 tháng",
            "collateral_val": 500.0,
            "expert_recommendations": "",
            "credit_contract": {
                "contract_no": "HĐTD-2026/0205-VNM",
                "signed_date": "10/01/2026",
                "expiry_date": "10/01/2027",
                "approved_limit_bil": 1200.0,
                "outstanding_bil": 450.0,
                "collateral_locked_bil": 1600.0,
                "collateral_desc": "Dây chuyền chế biến & Hàng tồn kho luân chuyển",
                "committed_ltv_pct": 80.0,
                "max_kunn_months": 5,
            },
            "disbursement_request": {
                "kunn_no": "KUNN-VNM-2026-Q4",
                "disbursement_amount_bil": 180.0,
                "requested_kunn_months": 3,
                "beneficiary_supplier": "Fonterra Ingredients (New Zealand)",
                "disbursement_purpose": "Nhập khẩu nguyên liệu bột sữa phục vụ sản xuất Quý 4",
                "chk_cic_clean": True,
                "chk_tax_clean": True,
                "chk_collateral_valid": True,
                "chk_cashflow_routed": True,
                "officer_note": "",
            },
            "product_cycles": [
                {
                    "product_name": "Sữa nước tiệt trùng UHT (Tiêu thụ siêu thị & GT)",
                    "supplier_name": "Trang trại Bò sữa Chuẩn GlobalG.A.P",
                    "days_raw_material": 5.0,
                    "days_wip": 3.0,
                    "days_finished_goods": 14.0,
                    "days_selling": 4.0,
                    "days_collection": 18.0,
                    "disbursement_allocated_bil": 110.0,
                    "repayment_plan_days": 60.0,
                },
                {
                    "product_name": "Sữa bột công thức & Dinh dưỡng xuất khẩu",
                    "supplier_name": "Fonterra Ingredients",
                    "days_raw_material": 22.0,
                    "days_wip": 8.0,
                    "days_finished_goods": 20.0,
                    "days_selling": 7.0,
                    "days_collection": 30.0,
                    "disbursement_allocated_bil": 70.0,
                    "repayment_plan_days": 90.0,
                },
            ],
            "voucher_checks": [
                {"stage": "1. Nhập nguyên liệu sữa", "doc_type": "Tờ khai Hải quan + Invoice + L/C", "doc_ref": "TK-HQ-VNM-882", "book_amount_bil": 180.0, "doc_amount_bil": 180.0},
                {"stage": "2. Chế biến & Đóng gói", "doc_type": "Lệnh SX nhà máy Bình Dương", "doc_ref": "LSX-MEGA-2026", "book_amount_bil": 195.0, "doc_amount_bil": 195.0},
                {"stage": "3. Phân phối kênh NPP", "doc_type": "Hóa đơn GTGT + Bảng kê thu tiền", "doc_ref": "VAT-VNM-Q4", "book_amount_bil": 240.0, "doc_amount_bil": 240.0},
            ],
        },
    },
    "HPG": {
        "company": {
            "name": "CTCP Tập đoàn Hòa Phát",
            "ticker": "HPG",
            "industry": "Sản xuất Thép & Kim loại",
            "age": 18,
            "quant_score": 79.5,
            "segment": "DN Niêm yết (HOSE)",
            "data_origin": "BCTC Kiểm toán Công khai (HOSE)",
        },
        "bctc_override_data": [
            {"Mã Số": "110", "Khoản Mục Kế Toán": "Tiền và tương đương tiền", "Số Gốc OCR (tỷ VNĐ)": 34600.0, "Số Áp Dụng (tỷ VNĐ)": 34600.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "130", "Khoản Mục Kế Toán": "Các khoản phải thu ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 11800.0, "Số Áp Dụng (tỷ VNĐ)": 11800.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "140", "Khoản Mục Kế Toán": "Hàng tồn kho ròng", "Số Gốc OCR (tỷ VNĐ)": 44200.0, "Số Áp Dụng (tỷ VNĐ)": 44200.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "200", "Khoản Mục Kế Toán": "Tổng Tài sản", "Số Gốc OCR (tỷ VNĐ)": 212500.0, "Số Áp Dụng (tỷ VNĐ)": 212500.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "310", "Khoản Mục Kế Toán": "Nợ ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 76400.0, "Số Áp Dụng (tỷ VNĐ)": 76400.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "311", "Khoản Mục Kế Toán": "Vay và nợ thuê tài chính ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 55800.0, "Số Áp Dụng (tỷ VNĐ)": 55800.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "400", "Khoản Mục Kế Toán": "Vốn chủ sở hữu", "Số Gốc OCR (tỷ VNĐ)": 112600.0, "Số Áp Dụng (tỷ VNĐ)": 112600.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "511", "Khoản Mục Kế Toán": "Doanh thu thuần bán hàng & CCDV", "Số Gốc OCR (tỷ VNĐ)": 138850.0, "Số Áp Dụng (tỷ VNĐ)": 138850.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "632", "Khoản Mục Kế Toán": "Giá vốn hàng bán", "Số Gốc OCR (tỷ VNĐ)": 120400.0, "Số Áp Dụng (tỷ VNĐ)": 120400.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "635", "Khoản Mục Kế Toán": "Chi phí tài chính (Lãi vay)", "Số Gốc OCR (tỷ VNĐ)": 3950.0, "Số Áp Dụng (tỷ VNĐ)": 3950.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "60", "Khoản Mục Kế Toán": "Lợi nhuận sau thuế TNDN", "Số Gốc OCR (tỷ VNĐ)": 12020.0, "Số Áp Dụng (tỷ VNĐ)": 12020.0, "Lý Do Điều Chỉnh (Remark)": ""},
            {"Mã Số": "OCF", "Khoản Mục Kế Toán": "Lưu chuyển tiền thuần từ HĐKD", "Số Gốc OCR (tỷ VNĐ)": 14600.0, "Số Áp Dụng (tỷ VNĐ)": 14600.0, "Lý Do Điều Chỉnh (Remark)": ""},
        ],
        "qual_overrides": {
            "c4_entry_barriers": {"val": 100, "text": "Rất cao (đòi hỏi vốn/công nghệ) (100đ)"},
            "c4_cyclical_risk": {"val": 45, "text": "Rất nhạy cảm với Lãi suất/BĐS (45đ)"},
        },
        "underwriting_inputs": {
            "rev_plan": 15000.0,
            "cost_plan": 12800.0,
            "wctr": 4.2,
            "proposed_limit": 800.0,
            "loan_term": "12 tháng",
            "collateral_val": 1150.0,
            "expert_recommendations": "",
            "credit_contract": {
                "contract_no": "HĐTD-2026/0319-HPG",
                "signed_date": "20/01/2026",
                "expiry_date": "20/01/2027",
                "approved_limit_bil": 2500.0,
                "outstanding_bil": 1850.0,
                "collateral_locked_bil": 3400.0,
                "collateral_desc": "Tổ hợp nhà máy thép & Lô nguyên liệu quặng sắt nhập khẩu",
                "committed_ltv_pct": 75.0,
                "max_kunn_months": 6,
            },
            "disbursement_request": {
                "kunn_no": "KUNN-HPG-2026-11",
                "disbursement_amount_bil": 420.0,
                "requested_kunn_months": 5,
                "beneficiary_supplier": "BHP Iron Ore Pty Ltd (Australia)",
                "disbursement_purpose": "Thanh toán L/C nhập khẩu quặng sắt & than mỡ luyện cốc Dung Quất",
                "chk_cic_clean": True,
                "chk_tax_clean": True,
                "chk_collateral_valid": True,
                "chk_cashflow_routed": True,
                "officer_note": "",
            },
            "product_cycles": [
                {
                    "product_name": "Thép cuộn cán nóng HRC (Lò cao Dung Quất)",
                    "supplier_name": "BHP Iron Ore & Than mỡ Úc",
                    "days_raw_material": 42.0,
                    "days_wip": 18.0,
                    "days_finished_goods": 25.0,
                    "days_selling": 8.0,
                    "days_collection": 32.0,
                    "disbursement_allocated_bil": 280.0,
                    "repayment_plan_days": 150.0,
                },
                {
                    "product_name": "Thép xây dựng & Ống thép dân dụng",
                    "supplier_name": "Phôi thép nội bộ Hòa Phát",
                    "days_raw_material": 20.0,
                    "days_wip": 10.0,
                    "days_finished_goods": 22.0,
                    "days_selling": 6.0,
                    "days_collection": 25.0,
                    "disbursement_allocated_bil": 140.0,
                    "repayment_plan_days": 120.0,
                },
            ],
            "voucher_checks": [
                {"stage": "1. Nhập quặng sắt & than cốc", "doc_type": "Vận đơn B/L + Tờ khai HQ + L/C", "doc_ref": "LC-BHP-2026-19", "book_amount_bil": 420.0, "doc_amount_bil": 420.0},
                {"stage": "2. Luyện gang & Cán nóng HRC", "doc_type": "Báo cáo mẻ luyện lò cao số 3", "doc_ref": "SX-DQ-HRC-11", "book_amount_bil": 465.0, "doc_amount_bil": 465.0},
                {"stage": "3. Giao hàng đại lý cấp 1", "doc_type": "Hợp đồng đại lý + Hóa đơn VAT", "doc_ref": "HD-HPG-DL01", "book_amount_bil": 510.0, "doc_amount_bil": 510.0},
            ],
        },
    },
}


def build_listed_sample_payload(
    ticker: str,
    default_5c_data: Dict[str, Any],
    default_uw_inputs: Dict[str, Any],
) -> Dict[str, Any] | None:
    """Xây dựng payload hồ sơ mẫu riêng biệt cho doanh nghiệp niêm yết (VNM, HPG)."""
    tk = str(ticker or "").strip().upper()
    spec = LISTED_SAMPLE_CATALOG.get(tk)
    if not spec:
        return None

    qual_state = copy.deepcopy(default_5c_data)
    for k, patch in spec.get("qual_overrides", {}).items():
        if k in qual_state and isinstance(patch, dict):
            qual_state[k].update(patch)

    uw_state = copy.deepcopy(default_uw_inputs)
    uw_state.update(copy.deepcopy(spec.get("underwriting_inputs", {})))

    return {
        "company": copy.deepcopy(spec["company"]),
        "bctc_override_data": copy.deepcopy(spec["bctc_override_data"]),
        "qual_criteria_state": qual_state,
        "quant_w_pct": 60,
        "underwriting_inputs": uw_state,
        "source": "Hồ sơ Mẫu BCTC Kiểm toán (HOSE)",
        "updated_by": "Hệ thống Dữ liệu Mẫu Ngành",
    }


def mask_customer_identity(
    company_name: str,
    ticker: str,
    tax_code: str = "0315315451",
    enabled: bool = False,
) -> Dict[str, str]:
    """
    Ẩn danh hóa định danh khách hàng (Tên DN, Mã khách hàng, MST/CIF) khi trình chiếu
    hoặc chia sẻ dữ liệu tại Phòng Lab Ngân hàng – Đại học (Góp ý Cô Thy & Thầy Khoa).
    """
    clean_name = str(company_name or "DOANH NGHIỆP")
    clean_ticker = str(ticker or "DN")
    clean_tax = str(tax_code or "0315315451")

    if not enabled:
        return {
            "display_name": clean_name,
            "display_ticker": clean_ticker,
            "display_tax_code": clean_tax,
        }

    digest = hashlib.sha256(f"{clean_ticker}:{clean_name}".encode("utf-8")).hexdigest()[:6].upper()
    masked_tax = (
        f"{clean_tax[:3]}***{clean_tax[-3:]}"
        if len(clean_tax) >= 6
        else "***MASKED***"
    )
    return {
        "display_name": f"KHÁCH HÀNG DOANH NGHIỆP ẨN DANH #{digest}",
        "display_ticker": f"CIF-{digest}",
        "display_tax_code": masked_tax,
    }
