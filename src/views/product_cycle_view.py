# -*- coding: utf-8 -*-
"""
product_cycle_view.py
---------------------
Giao diện tương tác bóc tách Chu kỳ SXKD theo từng mặt hàng (5 khâu) và Tự động đối chiếu
Bộ chứng từ giải ngân với sổ sách kế toán (dùng chung cho cả Luồng A Bước 2.2 và Luồng B Bước B2).
"""

from __future__ import annotations

import copy
from typing import Any, Dict

import pandas as pd
import streamlit as st

from src.components import render_flat_stat_grid
from src.core.product_cycle_engine import (
    DEFAULT_PRODUCT_CYCLES,
    DEFAULT_VOUCHER_CHECKS,
    analyze_product_cycles,
    parse_uploaded_vouchers_bytes,
    reconcile_vouchers,
)


def _safe_num(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or isinstance(val, bool) or pd.isna(val):
            return default
        f = float(val)
        if not pd.notna(f) or f in (float("inf"), float("-inf")):
            return default
        return max(0.0, f)
    except Exception:
        return default


def render_product_cycle_and_voucher_panel(
    key_prefix: str = "luong_a",
    kunn_tenor_months: int | None = None,
    requested_disbursement_bil: float | None = None,
) -> Dict[str, Any]:
    """
    Render bảng bóc tách chu kỳ từng mặt hàng & đối chiếu chứng từ tự động.
    Lưu kết quả vào `st.session_state.underwriting_inputs` và trả về dict tóm tắt.
    """
    uw = st.session_state.underwriting_inputs
    if not isinstance(uw.get("product_cycles"), list) or len(uw.get("product_cycles")) == 0:
        uw["product_cycles"] = copy.deepcopy(DEFAULT_PRODUCT_CYCLES)
    if not isinstance(uw.get("voucher_checks"), list) or len(uw.get("voucher_checks")) == 0:
        uw["voucher_checks"] = copy.deepcopy(DEFAULT_VOUCHER_CHECKS)

    st.info(
        "📌 **Nguyên tắc Thẩm định Chu kỳ Thực tế:** Không dùng số bình quân gộp BCTC hay báo cáo thuế để thay thế chu kỳ SXKD. "
        "Mỗi mặt hàng phải được bóc tách riêng từ khâu Nguyên vật liệu → Sản xuất/BTP → Thành phẩm → Tiêu thụ → Thu tiền và gắn trực tiếp với kế hoạch trả nợ."
    )

    with st.container(border=True):
        st.markdown("#### Bóc Tách Chu Kỳ Sản Xuất – Kinh Doanh Theo Từng Mặt Hàng")
        st.caption(
            "Thêm/sửa/xóa từng mặt hàng hoặc đơn hàng xin giải ngân (tick cột **🗑️ Xóa** rồi bấm nút **Xóa dòng đã chọn**, hoặc chọn ô đầu dòng và nhấn phím Delete):"
        )

        raw_cycles = [
            c
            for c in (uw.get("product_cycles") or [])
            if isinstance(c, dict)
            and (str(c.get("product_name") or "").strip() or _safe_num(c.get("disbursement_allocated_bil")) > 0)
        ]
        cyc_df_in = pd.DataFrame(raw_cycles)
        expected_cyc_cols = [
            "_delete",
            "product_name",
            "supplier_name",
            "days_raw_material",
            "days_wip",
            "days_finished_goods",
            "days_selling",
            "days_collection",
            "disbursement_allocated_bil",
            "repayment_plan_days",
        ]
        for col in expected_cyc_cols:
            if col not in cyc_df_in.columns:
                if col == "_delete":
                    cyc_df_in[col] = False
                elif "name" in col:
                    cyc_df_in[col] = ""
                else:
                    cyc_df_in[col] = 0.0
        cyc_df_in["_delete"] = cyc_df_in["_delete"].fillna(False).astype(bool)
        cyc_df_in = cyc_df_in[expected_cyc_cols]

        cyc_editor_key = f"{key_prefix}_product_cycle_editor"
        edited_cyc_df = st.data_editor(
            cyc_df_in,
            width="stretch",
            hide_index=True,
            num_rows="dynamic",
            column_config={
                "_delete": st.column_config.CheckboxColumn(
                    "🗑️ Xóa",
                    width="small",
                    default=False,
                    help="Tick chọn dòng cần xóa rồi bấm nút 'Xóa dòng đã chọn' bên dưới",
                ),
                "product_name": st.column_config.TextColumn("Mặt hàng / Đơn hàng"),
                "supplier_name": st.column_config.TextColumn("Nhà cung cấp đầu vào"),
                "days_raw_material": st.column_config.NumberColumn("NVL (ngày)", min_value=0.0, max_value=365.0, format="%.0f", default=0.0),
                "days_wip": st.column_config.NumberColumn("SX / BTP (ngày)", min_value=0.0, max_value=365.0, format="%.0f", default=0.0),
                "days_finished_goods": st.column_config.NumberColumn("TP / Kho (ngày)", min_value=0.0, max_value=365.0, format="%.0f", default=0.0),
                "days_selling": st.column_config.NumberColumn("Bán hàng (ngày)", min_value=0.0, max_value=365.0, format="%.0f", default=0.0),
                "days_collection": st.column_config.NumberColumn("Thu tiền (ngày)", min_value=0.0, max_value=365.0, format="%.0f", default=0.0),
                "disbursement_allocated_bil": st.column_config.NumberColumn("Vốn GN (tỷ)", min_value=0.0, max_value=50000.0, format="%.2f", default=0.0),
                "repayment_plan_days": st.column_config.NumberColumn("Hạn trả nợ (ngày)", min_value=1.0, max_value=720.0, format="%.0f", default=90.0),
            },
            key=cyc_editor_key,
        )

        act_c1, act_c2 = st.columns([1.2, 1.8])
        with act_c1:
            if st.button("➕ Thêm dòng mặt hàng", width="stretch", key=f"{key_prefix}_btn_add_cycle_row"):
                uw.setdefault("product_cycles", []).append(
                    {
                        "product_name": f"Mặt hàng mới #{len(uw.get('product_cycles', [])) + 1}",
                        "supplier_name": "Nhà cung cấp đầu vào",
                        "days_raw_material": 10.0,
                        "days_wip": 10.0,
                        "days_finished_goods": 10.0,
                        "days_selling": 5.0,
                        "days_collection": 30.0,
                        "disbursement_allocated_bil": 5.0,
                        "repayment_plan_days": 90.0,
                    }
                )
                if cyc_editor_key in st.session_state:
                    del st.session_state[cyc_editor_key]
                st.rerun()
        with act_c2:
            marked_cnt = int(edited_cyc_df["_delete"].fillna(False).astype(bool).sum()) if "_delete" in edited_cyc_df.columns else 0
            del_btn_lbl = (
                f"🗑️ Xóa {marked_cnt} dòng đã chọn"
                if marked_cnt > 0
                else "🗑️ Xóa dòng trống / dòng cuối"
            )
            if st.button(del_btn_lbl, width="stretch", key=f"{key_prefix}_btn_del_cycle_row"):
                kept_rows = []
                for _, r in edited_cyc_df.iterrows():
                    if bool(r.get("_delete", False)):
                        continue
                    p_name = "" if pd.isna(r.get("product_name")) else str(r.get("product_name") or "").strip()
                    s_name = "" if pd.isna(r.get("supplier_name")) else str(r.get("supplier_name") or "").strip()
                    if not p_name and _safe_num(r.get("disbursement_allocated_bil")) == 0.0:
                        continue
                    kept_rows.append(
                        {
                            "product_name": p_name or "Mặt hàng bổ sung",
                            "supplier_name": s_name,
                            "days_raw_material": _safe_num(r.get("days_raw_material"), 0.0),
                            "days_wip": _safe_num(r.get("days_wip"), 0.0),
                            "days_finished_goods": _safe_num(r.get("days_finished_goods"), 0.0),
                            "days_selling": _safe_num(r.get("days_selling"), 0.0),
                            "days_collection": _safe_num(r.get("days_collection"), 0.0),
                            "disbursement_allocated_bil": _safe_num(r.get("disbursement_allocated_bil"), 0.0),
                            "repayment_plan_days": _safe_num(r.get("repayment_plan_days"), 90.0),
                        }
                    )
                if marked_cnt == 0 and len(kept_rows) == len(uw.get("product_cycles", [])) and len(kept_rows) > 1:
                    kept_rows = kept_rows[:-1]
                uw["product_cycles"] = kept_rows
                if cyc_editor_key in st.session_state:
                    del st.session_state[cyc_editor_key]
                st.rerun()

        cleaned_cycles = []
        for _, r in edited_cyc_df.iterrows():
            if bool(r.get("_delete", False)):
                continue
            p_name = "" if pd.isna(r.get("product_name")) else str(r.get("product_name") or "").strip()
            s_name = "" if pd.isna(r.get("supplier_name")) else str(r.get("supplier_name") or "").strip()
            if not p_name and _safe_num(r.get("disbursement_allocated_bil")) == 0.0:
                continue
            cleaned_cycles.append(
                {
                    "product_name": p_name or "Mặt hàng bổ sung",
                    "supplier_name": s_name,
                    "days_raw_material": _safe_num(r.get("days_raw_material"), 0.0),
                    "days_wip": _safe_num(r.get("days_wip"), 0.0),
                    "days_finished_goods": _safe_num(r.get("days_finished_goods"), 0.0),
                    "days_selling": _safe_num(r.get("days_selling"), 0.0),
                    "days_collection": _safe_num(r.get("days_collection"), 0.0),
                    "disbursement_allocated_bil": _safe_num(r.get("disbursement_allocated_bil"), 0.0),
                    "repayment_plan_days": _safe_num(r.get("repayment_plan_days"), 90.0),
                }
            )
        uw["product_cycles"] = cleaned_cycles

        cycle_summary = analyze_product_cycles(uw["product_cycles"], kunn_tenor_months=kunn_tenor_months)
        uw["cycle_summary"] = cycle_summary

        render_flat_stat_grid(
            [
                {
                    "label": "Chu kỳ ngắn nhất",
                    "value": f"{cycle_summary['min_cycle_days']:.0f} ngày",
                    "sub": "Mặt hàng quay vòng nhanh",
                    "color": "#10b981",
                },
                {
                    "label": "Chu kỳ dài nhất",
                    "value": f"{cycle_summary['max_cycle_days']:.0f} ngày",
                    "sub": f"Chênh lệch mặt hàng: {cycle_summary['cycle_spread_days']:.0f} ngày",
                    "color": "#1e3a8a" if cycle_summary["all_repayment_aligned"] else "#d97706",
                },
                {
                    "label": "Tổng vốn gắn mặt hàng",
                    "value": f"{cycle_summary['total_allocated_bil']:,.2f} tỷ",
                    "sub": f"{len(cycle_summary['items'])} mặt hàng / đơn hàng",
                    "color": "#0284c7",
                },
                {
                    "label": "Khớp kế hoạch trả nợ",
                    "value": "Đạt chuẩn" if cycle_summary["all_repayment_aligned"] else "Lệch kỳ hạn",
                    "sub": "Tất cả mặt hàng thu tiền kịp hạn" if cycle_summary["all_repayment_aligned"] else "Có mặt hàng thu tiền chậm hơn hạn trả nợ",
                    "color": "#047857" if cycle_summary["all_repayment_aligned"] else "#b91c1c",
                },
            ]
        )

        if not cycle_summary["all_repayment_aligned"]:
            st.warning(
                "⚠️ **Cảnh báo lệch kế hoạch trả nợ theo mặt hàng:** "
                + " | ".join(cycle_summary["mismatched_products"])
            )

    with st.container(border=True):
        st.markdown("#### Tự Động Đối Chiếu Bộ Chứng Từ Giải Ngân Với Sổ Sách Kế Toán")
        st.caption("Đối chiếu chứng từ thực tế của từng khâu (Hợp đồng, Hóa đơn GTGT, Phiếu nhập/xuất kho, Sao kê) với số liệu doanh nghiệp kê khai:")

        up_vch = st.file_uploader(
            "Tải lên bảng kê chứng từ scan / kế toán (.json, .csv) để đối chiếu tự động:",
            type=["json", "csv"],
            key=f"{key_prefix}_voucher_uploader",
        )
        if up_vch is not None:
            if st.button("Đối chiếu tự động tệp chứng từ vừa tải", key=f"{key_prefix}_btn_parse_vouchers"):
                parsed_v = parse_uploaded_vouchers_bytes(up_vch.name, up_vch.read())
                if parsed_v:
                    uw["voucher_checks"] = parsed_v
                    # Xóa state của data_editor để nạp bảng mới
                    ed_key = f"{key_prefix}_voucher_editor"
                    if ed_key in st.session_state:
                        del st.session_state[ed_key]
                    st.rerun()
                else:
                    st.warning("Tệp tải lên không có dòng chứng từ hợp lệ; giữ nguyên bảng hiện tại.")

        vch_df_in = pd.DataFrame(uw["voucher_checks"])
        expected_vch_cols = ["stage", "doc_type", "doc_ref", "book_amount_bil", "doc_amount_bil"]
        for col in expected_vch_cols:
            if col not in vch_df_in.columns:
                vch_df_in[col] = 0.0 if "amount" in col else ""
        vch_df_in = vch_df_in[expected_vch_cols]

        edited_vch_df = st.data_editor(
            vch_df_in,
            width="stretch",
            hide_index=True,
            num_rows="dynamic",
            column_config={
                "stage": st.column_config.TextColumn("Khâu trong chu kỳ"),
                "doc_type": st.column_config.TextColumn("Danh mục chứng từ bắt buộc"),
                "doc_ref": st.column_config.TextColumn("Số hiệu chứng từ gốc"),
                "book_amount_bil": st.column_config.NumberColumn("Sổ sách kê khai (tỷ)", min_value=0.0, max_value=50000.0, format="%.2f"),
                "doc_amount_bil": st.column_config.NumberColumn("Chứng từ thực tế (tỷ)", min_value=0.0, max_value=50000.0, format="%.2f"),
            },
            key=f"{key_prefix}_voucher_editor",
        )

        cleaned_vouchers = []
        for _, r in edited_vch_df.iterrows():
            stg = "" if pd.isna(r.get("stage")) else str(r.get("stage") or "").strip()
            if not stg and _safe_num(r.get("doc_amount_bil")) == 0.0:
                continue
            cleaned_vouchers.append(
                {
                    "stage": stg or "Khâu bổ sung",
                    "doc_type": "" if pd.isna(r.get("doc_type")) else str(r.get("doc_type") or "").strip(),
                    "doc_ref": "" if pd.isna(r.get("doc_ref")) else str(r.get("doc_ref") or "").strip(),
                    "book_amount_bil": _safe_num(r.get("book_amount_bil"), 0.0),
                    "doc_amount_bil": _safe_num(r.get("doc_amount_bil"), 0.0),
                }
            )
        if cleaned_vouchers:
            uw["voucher_checks"] = cleaned_vouchers

        voucher_summary = reconcile_vouchers(
            uw["voucher_checks"],
            requested_disbursement_bil=requested_disbursement_bil,
        )
        uw["voucher_summary"] = voucher_summary

        # Hiển thị kết quả đối chiếu từng dòng
        res_preview_df = pd.DataFrame(
            [
                {
                    "Khâu Chu Kỳ": r["stage"],
                    "Số Hiệu Chứng Từ": r["doc_ref"],
                    "Sổ Sách (tỷ)": f"{r['book_amount_bil']:,.2f}",
                    "Chứng Từ (tỷ)": f"{r['doc_amount_bil']:,.2f}",
                    "Chênh Lệch": f"{r['diff_bil']:+,.2f} tỷ ({r['diff_pct']:.1f}%)",
                    "Kết Luận Đối Chiếu": r["status_label"],
                }
                for r in voucher_summary["rows"]
            ]
        )
        st.dataframe(res_preview_df, width="stretch", hide_index=True)

        if not voucher_summary["is_matched"]:
            st.error("🔴 **Phát hiện sai lệch trọng yếu bộ chứng từ:** " + voucher_summary["mismatch_reason"])
        elif voucher_summary["has_minor_warnings"]:
            st.warning("🟡 **Chênh lệch nhỏ cần giải trình:** " + " | ".join(voucher_summary["minor_warnings"]))
        else:
            st.success("🟢 **Đối chiếu minh bạch 100%:** Toàn bộ chứng từ gốc khớp với số liệu sổ sách kế toán kê khai.")

    return {
        "cycle_summary": cycle_summary,
        "voucher_summary": voucher_summary,
    }
