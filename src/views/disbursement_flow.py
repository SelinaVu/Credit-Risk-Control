# -*- coding: utf-8 -*-
"""
disbursement_flow.py
--------------------
Giao diện rút gọn 3 bước "Click-to-do" cho Khách hàng Hiện hữu đã có Hợp đồng Tín dụng (Luồng B).
Thực hiện theo góp ý của Thầy Tùng & Thầy Hưng:
- Bước B1: Chọn KH / Trích xuất tự động hoặc nhập tay Hợp đồng tín dụng hạn mức (HĐTD) & TSBĐ.
- Bước B2: Đề xuất giải ngân từng kỳ (KUNN) + Checklist kiểm soát nhanh + Đối chiếu hạn mức khả dụng.
- Bước B3: Kết luận tự động, Khuyến cáo chuyên gia & Xuất Tờ trình Giải ngân PDF 1 chạm.
"""

from __future__ import annotations

import copy
import math
from typing import Any, Callable, Dict


def _clamp_f(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        f = float(val)
        if not math.isfinite(f):
            return default
        return max(lo, min(hi, f))
    except (TypeError, ValueError):
        return default


def _clamp_i(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        i = int(float(val))
        return max(lo, min(hi, i))
    except (TypeError, ValueError, OverflowError):
        return default

import streamlit as st

from src.components import render_flat_stat_grid, render_page_header
from src.core.database_cloud import (
    list_saved_companies,
    load_company_profile,
    save_company_profile,
)
from src.core.disbursement_engine import (
    DEFAULT_CREDIT_CONTRACT,
    DEFAULT_DISBURSEMENT_REQUEST,
    evaluate_disbursement_request,
    extract_contract_from_uploaded_bytes,
    get_default_contract_for_ticker,
)
from src.core.financial_analytics import compute_dynamic_appraisal_metrics
from src.core.product_cycle_engine import analyze_product_cycles, reconcile_vouchers
from src.core.sme_profiles import build_listed_sample_payload, build_sme_sample_payload, mask_customer_identity


STEP_LABELS_LUONG_B = [
    "B1. Hợp Đồng Tín Dụng & Hạn Mức",
    "B2. Đề Xuất Giải Ngân & Kiểm Soát Nhanh",
    "B3. Kết Luận & Xuất Tờ Trình Giải Ngân",
]


def render_existing_contract_disbursement_flow(
    storage_status: Dict[str, Any],
    sample_options: Dict[str, Dict[str, Any]],
    default_bctc_data: list,
    default_5c_data: dict,
    default_uw_inputs: dict,
    apply_loaded_profile_fn: Callable[[dict], None],
    reset_widget_keys_fn: Callable[[], None],
    push_flash_fn: Callable[[str, str], None],
    cycle_ui_renderer: Callable[[], Dict[str, Any]] | None = None,
) -> None:
    """Render trọn vẹn Luồng B (3 bước rút gọn) cho Khách hàng đã có Hợp đồng tín dụng."""
    current_b_step = st.segmented_control(
        "Quy trình giải ngân theo HĐTD:",
        options=STEP_LABELS_LUONG_B,
        default=STEP_LABELS_LUONG_B[0],
        label_visibility="collapsed",
        width="stretch",
        key="workflow_stepper_luong_b",
    )
    b_idx = STEP_LABELS_LUONG_B.index(current_b_step) if current_b_step in STEP_LABELS_LUONG_B else 0
    st.markdown("<br>", unsafe_allow_html=True)

    # Đảm bảo cấu trúc credit_contract & disbursement_request luôn tồn tại trong underwriting_inputs
    uw = st.session_state.underwriting_inputs
    active_comp = st.session_state.active_company or {}
    curr_ticker = active_comp.get("ticker", "")
    masked_curr = mask_customer_identity(
        company_name=active_comp.get("name", "DOANH NGHIỆP"),
        ticker=curr_ticker or "DN",
        enabled=bool(st.session_state.get("privacy_mask_checkbox", False)),
    )
    disp_ticker = masked_curr["display_ticker"]

    if not isinstance(uw.get("credit_contract"), dict) or not uw.get("credit_contract"):
        uw["credit_contract"] = get_default_contract_for_ticker(curr_ticker)
    if not isinstance(uw.get("disbursement_request"), dict) or not uw.get("disbursement_request"):
        uw["disbursement_request"] = copy.deepcopy(DEFAULT_DISBURSEMENT_REQUEST)

    contract = uw["credit_contract"]
    req = uw["disbursement_request"]

    # =========================================================================
    # BƯỚC B1: CHỌN KHÁCH HÀNG HIỆN HỮU & TRÍCH XUẤT HỢP ĐỒNG TÍN DỤNG
    # =========================================================================
    if b_idx == 0:
        render_page_header(
            "Quản Lý Hợp Đồng Tín Dụng Hạn Mức & Tài Sản Bảo Đảm",
            "FinTrust EWS / Luồng B (KH Hiện hữu) / B1: Hợp đồng tín dụng",
        )
        st.caption(
            "Dành cho khách hàng đã ký Hợp đồng tín dụng hạn mức trong năm tài chính: chọn nhanh khách hàng, tự động trích xuất hoặc cập nhật hạn mức & TSBĐ."
        )

        col_cust, col_extract = st.columns([1.25, 1.35])
        with col_cust:
            with st.container(border=True):
                st.markdown("#### 1. Chọn Khách Hàng Đã Có Hợp Đồng Tín Dụng")
                saved_list = list_saved_companies()
                if saved_list:
                    saved_map = {it["ticker"]: it for it in saved_list}
                    picked_tk = st.selectbox(
                        "Khách hàng trong CSDL:",
                        options=list(saved_map.keys()),
                        format_func=lambda k: f"{saved_map[k]['name']} ({k})",
                        key="luong_b_saved_picker",
                    )
                    if st.button(f"Nạp HĐTD đã lưu của {picked_tk}", type="primary", width="stretch", key="btn_b1_load_saved"):
                        loaded = load_company_profile(picked_tk)
                        if loaded:
                            apply_loaded_profile_fn(loaded)
                            if not st.session_state.underwriting_inputs.get("credit_contract"):
                                st.session_state.underwriting_inputs["credit_contract"] = get_default_contract_for_ticker(picked_tk)
                            push_flash_fn("success", f"✅ Đã nạp hồ sơ & HĐTD của **{loaded['company']['name']}**!")
                            st.rerun()

                sample_tk = st.selectbox(
                    "Hoặc chọn nhanh Khách hàng hiện hữu mẫu:",
                    options=list(sample_options.keys()),
                    format_func=lambda k: f"{sample_options[k]['name']} ({k})",
                    key="luong_b_sample_picker",
                )
                if st.button(f"⚡ Nạp nhanh KH & HĐTD mẫu {sample_tk}", width="stretch", key="btn_b1_load_sample"):
                    existing = load_company_profile(sample_tk)
                    if existing:
                        apply_loaded_profile_fn(existing)
                        if not st.session_state.underwriting_inputs.get("credit_contract"):
                            st.session_state.underwriting_inputs["credit_contract"] = get_default_contract_for_ticker(sample_tk)
                    else:
                        sme_payload = build_sme_sample_payload(sample_tk, default_5c_data, default_uw_inputs) or build_listed_sample_payload(sample_tk, default_5c_data, default_uw_inputs)
                        if sme_payload is not None:
                            apply_loaded_profile_fn(sme_payload)
                        else:
                            reset_widget_keys_fn()
                            st.session_state.profile_loaded = True
                            st.session_state.active_company = copy.deepcopy(sample_options[sample_tk])
                            st.session_state.bctc_override_data = copy.deepcopy(default_bctc_data)
                            st.session_state.qual_criteria_state = copy.deepcopy(default_5c_data)
                            fresh_uw = copy.deepcopy(default_uw_inputs)
                            fresh_uw["credit_contract"] = get_default_contract_for_ticker(sample_tk)
                            fresh_uw["disbursement_request"] = copy.deepcopy(DEFAULT_DISBURSEMENT_REQUEST)
                            st.session_state.underwriting_inputs = fresh_uw
                    push_flash_fn("success", f"✅ Đã kích hoạt Hợp đồng tín dụng của **{sample_options[sample_tk]['name']}**!")
                    st.rerun()

        with col_extract:
            with st.container(border=True):
                st.markdown("#### 2. Tự Động Trích Xuất Dữ Liệu Hợp Đồng Tín Dụng")
                st.caption("Tải lên tệp Hợp đồng tín dụng (.json chuẩn Core Banking hoặc bản scan .pdf) để điền tự động hạn mức & TSBĐ:")
                up_contract = st.file_uploader(
                    "Tệp Hợp đồng tín dụng (PDF / JSON):",
                    type=["json", "pdf"],
                    key="luong_b_contract_uploader",
                )
                if up_contract is not None:
                    if st.button("Trích xuất tự động thông tin HĐTD", type="primary", width="stretch", key="btn_b1_extract_contract"):
                        extracted_c = extract_contract_from_uploaded_bytes(
                            up_contract.name,
                            up_contract.read(),
                            ticker=curr_ticker or "DN",
                        )
                        st.session_state.underwriting_inputs["credit_contract"] = extracted_c
                        reset_widget_keys_fn()
                        push_flash_fn("success", f"✅ Đã trích xuất tự động HĐTD **{extracted_c['contract_no']}**!")
                        st.rerun()

        if not st.session_state.profile_loaded:
            st.info("Hãy chọn một Khách hàng hiện hữu ở khung bên trái để hiển thị chi tiết Hợp đồng tín dụng và chuyển sang bước Giải ngân.")
            return

        st.markdown("<br>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown("#### 3. Thông Tin Hợp Đồng Tín Dụng Đã Ký (Cho Phép Chỉnh Sửa Trực Tiếp)")
            c1, c2, c3 = st.columns(3)
            with c1:
                c_no = st.text_input("Số Hợp đồng tín dụng:", value=str(contract.get("contract_no", "")), key="luong_b_c_no")
                c_app = st.number_input(
                    "Hạn mức đã phê duyệt (tỷ VNĐ):",
                    min_value=0.0,
                    max_value=100000.0,
                    value=_clamp_f(contract.get("approved_limit_bil"), 0.0, 100000.0, 300.0),
                    step=10.0,
                    key="luong_b_c_app",
                )
            with c2:
                c_exp = st.text_input("Ngày hết hiệu lực hạn mức:", value=str(contract.get("expiry_date", "15/01/2027")), key="luong_b_c_exp")
                c_out = st.number_input(
                    "Dư nợ các KUNN đang lưu hành (tỷ VNĐ):",
                    min_value=0.0,
                    max_value=100000.0,
                    value=_clamp_f(contract.get("outstanding_bil"), 0.0, 100000.0, 120.0),
                    step=10.0,
                    key="luong_b_c_out",
                )
            with c3:
                c_max_m = st.number_input(
                    "Kỳ hạn tối đa mỗi KUNN (tháng):",
                    min_value=1,
                    max_value=36,
                    value=_clamp_i(contract.get("max_kunn_months"), 1, 36, 6),
                    step=1,
                    key="luong_b_c_max_m",
                )
                c_collat = st.number_input(
                    "Giá trị TSBĐ đã thế chấp theo HĐTD (tỷ VNĐ):",
                    min_value=0.0,
                    max_value=100000.0,
                    value=_clamp_f(contract.get("collateral_locked_bil"), 0.0, 100000.0, 400.0),
                    step=10.0,
                    key="luong_b_c_collat",
                )

            c_desc = st.text_input(
                "Mô tả danh mục Tài sản bảo đảm gắn với HĐTD:",
                value=str(contract.get("collateral_desc", "")),
                key="luong_b_c_desc",
            )

            contract.update(
                {
                    "contract_no": c_no.strip() or "HĐTD-2026",
                    "expiry_date": c_exp.strip() or "31/12/2026",
                    "approved_limit_bil": c_app,
                    "outstanding_bil": c_out,
                    "max_kunn_months": int(c_max_m),
                    "collateral_locked_bil": c_collat,
                    "collateral_desc": c_desc.strip(),
                }
            )

            avail_now = max(0.0, c_app - c_out)
            used_pct = (c_out / c_app * 100.0) if c_app > 0 else 0.0
            curr_ltv = (c_out / c_collat * 100.0) if c_collat > 0 else 0.0

            render_flat_stat_grid(
                [
                    {"label": "Hạn mức HĐTD đã duyệt", "value": f"{c_app:,.1f} tỷ", "sub": f"Số HĐ: {contract['contract_no']}", "color": "#1e3a8a"},
                    {"label": "Dư nợ đang sử dụng", "value": f"{c_out:,.1f} tỷ", "sub": f"Tỷ lệ sử dụng: {used_pct:.1f}%", "color": "#0284c7"},
                    {"label": "Hạn mức còn khả dụng", "value": f"{avail_now:,.1f} tỷ", "sub": f"Kỳ hạn tối đa {int(c_max_m)} tháng/KUNN", "color": "#10b981" if avail_now > 0 else "#b91c1c"},
                    {"label": "TSBĐ đã phong tỏa", "value": f"{c_collat:,.1f} tỷ", "sub": f"LTV hiện tại: {curr_ltv:.1f}%", "color": "#047857"},
                ]
            )

    # Guardrail cho Bước B2 & B3 nếu chưa nạp khách hàng
    elif not st.session_state.profile_loaded:
        st.warning("⚠️ **Bạn chưa chọn Khách hàng hiện hữu!**")
        st.info("Vui lòng quay lại **B1. Hợp Đồng Tín Dụng & Hạn Mức** để nạp khách hàng và hợp đồng tín dụng.")

    # =========================================================================
    # BƯỚC B2: ĐỀ XUẤT GIẢI NGÂN TỪNG KỲ (KUNN) & CHECKLIST CLICK-TO-DO
    # =========================================================================
    elif b_idx == 1:
        render_page_header(
            "Đề Xuất Giải Ngân Kỳ Này (KUNN) & Kiểm Tra Điều Kiện Tự Động",
            f"FinTrust EWS / {disp_ticker} / B2: Kiểm tra giải ngân trong hạn mức",
        )
        st.caption(
            "Thao tác Click-to-do: nhập số tiền giải ngân, tích xác nhận 4 điều kiện kiểm soát và đối chiếu tức thì với hạn mức khả dụng HĐTD."
        )

        with st.container(border=True):
            st.markdown("#### 1. Thông Tin Khế Ước Nhận Nợ (KUNN) Đề Xuất Giải Ngân")
            r1, r2, r3 = st.columns(3)
            with r1:
                kunn_no = st.text_input("Mã Khế ước nhận nợ (KUNN):", value=str(req.get("kunn_no", "KUNN-2026-Q4-01")), key="luong_b_kunn_no")
            with r2:
                req_amt = st.number_input(
                    "Số tiền đề xuất giải ngân kỳ này (tỷ VNĐ):",
                    min_value=0.0,
                    max_value=100000.0,
                    value=_clamp_f(req.get("disbursement_amount_bil"), 0.0, 100000.0, 65.0),
                    step=5.0,
                    key="luong_b_req_amt",
                )
            with r3:
                req_m = st.number_input(
                    "Kỳ hạn KUNN đề xuất (tháng):",
                    min_value=1,
                    max_value=36,
                    value=_clamp_i(req.get("requested_kunn_months"), 1, 36, 5),
                    step=1,
                    key="luong_b_req_m",
                )

            rc1, rc2 = st.columns(2)
            with rc1:
                ben_sup = st.text_input(
                    "Đơn vị thụ hưởng giải ngân (Nhà cung cấp):",
                    value=str(req.get("beneficiary_supplier", "")),
                    key="luong_b_ben_sup",
                )
            with rc2:
                purpose = st.text_input(
                    "Mục đích giải ngân cụ thể:",
                    value=str(req.get("disbursement_purpose", "")),
                    key="luong_b_purpose",
                )

        with st.container(border=True):
            st.markdown("#### 2. Checklist Kiểm Soát Điều Kiện Giải Ngân Nhanh (Click-to-Do)")
            ck1, ck2 = st.columns(2)
            with ck1:
                chk_cic = st.checkbox(
                    "CIC tại thời điểm giải ngân đạt Nhóm 1, không phát sinh nợ xấu mới",
                    value=bool(req.get("chk_cic_clean", True)),
                    key="luong_b_chk_cic",
                )
                chk_collat = st.checkbox(
                    "TSBĐ theo HĐTD còn đầy đủ hiệu lực phong tỏa & bảo hiểm",
                    value=bool(req.get("chk_collateral_valid", True)),
                    key="luong_b_chk_collat",
                )
            with ck2:
                chk_tax = st.checkbox(
                    "Doanh nghiệp không bị cưỡng chế nợ thuế; hóa đơn giải ngân hợp lệ",
                    value=bool(req.get("chk_tax_clean", True)),
                    key="luong_b_chk_tax",
                )
                chk_cf = st.checkbox(
                    "Dòng tiền doanh thu kỳ trước chuyển về TK Ngân hàng đạt tỷ lệ cam kết",
                    value=bool(req.get("chk_cashflow_routed", True)),
                    key="luong_b_chk_cf",
                )

        req.update(
            {
                "kunn_no": kunn_no.strip() or "KUNN-2026-01",
                "disbursement_amount_bil": req_amt,
                "requested_kunn_months": int(req_m),
                "beneficiary_supplier": ben_sup.strip(),
                "disbursement_purpose": purpose.strip(),
                "chk_cic_clean": chk_cic,
                "chk_collateral_valid": chk_collat,
                "chk_tax_clean": chk_tax,
                "chk_cashflow_routed": chk_cf,
            }
        )

        # Hook mở rộng cho Giai đoạn 3 (Chu kỳ từng mặt hàng & Đối chiếu chứng từ)
        extra_cycle_summary = None
        extra_voucher_summary = None
        if cycle_ui_renderer is not None:
            extra_res = cycle_ui_renderer()
            extra_cycle_summary = extra_res.get("cycle_summary")
            extra_voucher_summary = extra_res.get("voucher_summary")

        dyn_b2 = compute_dynamic_appraisal_metrics(
            st.session_state.bctc_override_data,
            st.session_state.active_company,
            st.session_state.qual_criteria_state,
        )
        eval_res = evaluate_disbursement_request(
            contract=contract,
            request=req,
            dynamic_metrics=dyn_b2,
            cycle_summary=extra_cycle_summary,
            voucher_summary=extra_voucher_summary,
        )

        if eval_res["decision"] == "APPROVE":
            st.success(
                f"✅ **{eval_res['decision_label']}** — Dư nợ sau giải ngân: **{eval_res['new_outstanding_bil']:,.2f} / {eval_res['approved_limit_bil']:,.2f} tỷ VNĐ** "
                f"(Hạn mức còn lại: **{eval_res['remaining_after_bil']:,.2f} tỷ**, LTV: **{eval_res['post_ltv_pct']:.1f}%**)."
            )
        elif eval_res["decision"] == "CONDITIONAL":
            st.warning(f"⚠️ **{eval_res['decision_label']}:** " + " | ".join(eval_res["reasons_warn"]))
        else:
            st.error(f"🔴 **{eval_res['decision_label']}:** " + " | ".join(eval_res["reasons_block"]))

    # =========================================================================
    # BƯỚC B3: KẾT LUẬN, KHUYẾN CÁO CHUYÊN GIA & XUẤT TỜ TRÌNH GIẢI NGÂN PDF
    # =========================================================================
    elif b_idx == 2:
        render_page_header(
            "Kết Luận Giải Ngân & Xuất Tờ Trình Giải Ngân Nhanh (PDF)",
            f"FinTrust EWS / {disp_ticker} / B3: Xuất Tờ trình Giải ngân",
        )

        dyn_b3 = compute_dynamic_appraisal_metrics(
            st.session_state.bctc_override_data,
            st.session_state.active_company,
            st.session_state.qual_criteria_state,
        )
        # Luôn tính toán trực tiếp chu kỳ mặt hàng & đối chiếu chứng từ tại B3 (kể cả khi nhảy thẳng B1 -> B3)
        cycle_sum_b3 = (
            analyze_product_cycles(
                uw.get("product_cycles"),
                kunn_tenor_months=_clamp_i(req.get("requested_kunn_months"), 1, 36, 5),
            )
            if uw.get("product_cycles")
            else None
        )
        voucher_sum_b3 = reconcile_vouchers(uw.get("voucher_checks")) if uw.get("voucher_checks") else None
        uw["cycle_summary"] = cycle_sum_b3
        uw["voucher_summary"] = voucher_sum_b3

        eval_res = evaluate_disbursement_request(
            contract=contract,
            request=req,
            dynamic_metrics=dyn_b3,
            cycle_summary=cycle_sum_b3,
            voucher_summary=voucher_sum_b3,
        )

        render_flat_stat_grid(
            [
                {"label": "Hạn mức khả dụng trước GN", "value": f"{eval_res['available_limit_bil']:,.1f} tỷ", "sub": f"HĐTD: {contract['contract_no']}", "color": "#1e3a8a"},
                {"label": "Đề xuất giải ngân kỳ này", "value": f"{eval_res['requested_amount_bil']:,.1f} tỷ", "sub": f"Mã: {req['kunn_no']} ({req['requested_kunn_months']} tháng)", "color": "#0284c7"},
                {"label": "Hạn mức còn lại sau GN", "value": f"{eval_res['remaining_after_bil']:,.1f} tỷ", "sub": f"Sử dụng {eval_res['utilization_pct']:.1f}% HM", "color": "#10b981"},
                {"label": "Kết luận tự động", "value": eval_res["decision"], "sub": eval_res["decision_label"], "color": "#047857" if eval_res["decision"] == "APPROVE" else ("#d97706" if eval_res["decision"] == "CONDITIONAL" else "#b91c1c")},
            ]
        )

        st.markdown("<br>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown("#### Ý Kiến Bổ Sung / Khuyến Cáo Kiểm Soát Giải Ngân (In Vào PDF)")
            officer_note = st.text_area(
                "Khuyến cáo của Chuyên gia / Cán bộ Kiểm soát Tín dụng:",
                value=str(req.get("officer_note", "")),
                height=85,
                placeholder="Nhập ý kiến kiểm soát giải ngân hoặc điều kiện bổ sung chứng từ sau giải ngân...",
                key="luong_b_officer_note",
            )
            req["officer_note"] = officer_note

            b_col1, b_col2 = st.columns(2)
            with b_col1:
                try:
                    from pdf_report_generator import generate_disbursement_memo_pdf_bytes

                    masked_id = mask_customer_identity(
                        company_name=active_comp.get("name", "DOANH NGHIỆP"),
                        ticker=curr_ticker or "DN",
                        enabled=bool(st.session_state.get("privacy_mask_checkbox", False)),
                    )
                    disb_pdf_bytes = generate_disbursement_memo_pdf_bytes(
                        company_name=masked_id["display_name"],
                        ticker=masked_id["display_ticker"],
                        industry=active_comp.get("industry", "Khác"),
                        contract=contract,
                        request=req,
                        eval_result=eval_res,
                        operator_name=st.session_state.operator_name,
                        product_cycles=uw.get("product_cycles"),
                        voucher_checks=uw.get("voucher_checks"),
                    )
                    st.download_button(
                        label="📥 Tải Tờ Trình Giải Ngân KUNN (PDF)",
                        data=disb_pdf_bytes,
                        file_name=f"To_Trinh_Giai_Ngan_{masked_id['display_ticker']}_{req['kunn_no']}.pdf",
                        mime="application/pdf",
                        type="primary",
                        width="stretch",
                        key="btn_b3_download_pdf",
                    )
                except Exception as exc_pdf:
                    st.error(f"Lỗi tạo tệp PDF Giải ngân: {exc_pdf}")

            with b_col2:
                save_lbl_b3 = (
                    "☁️ Lưu Hồ Sơ & HĐTD Lên Supabase Cloud"
                    if storage_status["mode"] == "supabase"
                    else "💾 Lưu Hồ Sơ & HĐTD Vào CSDL"
                )
                if st.button(save_lbl_b3, width="stretch", key="btn_b3_save_db"):
                    ok, msg = save_company_profile(
                        company=st.session_state.active_company,
                        bctc_override_data=st.session_state.bctc_override_data,
                        qual_criteria=st.session_state.qual_criteria_state,
                        quant_w_pct=st.session_state.quant_w_pct,
                        underwriting_inputs=st.session_state.underwriting_inputs,
                        operator=st.session_state.operator_name,
                    )
                    st.session_state.last_sync_info = msg
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)
