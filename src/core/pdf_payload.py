# -*- coding: utf-8 -*-
"""
pdf_payload.py
--------------
Bộ chuyển đổi dữ liệu chuẩn giữa giao diện FinTrust EWS (streamlit_app.py)
và bộ sinh Tờ trình Thẩm định PDF (pdf_report_generator.py).
Đảm bảo đồng nhất đơn vị (VNĐ), tính toán động 100% EWS/CCC, ngữ cảnh Big 4 và ý kiến chuyên gia.
"""

from typing import Any, Dict, List, Optional

from src.core.financial_analytics import compute_dynamic_appraisal_metrics


def build_step5_pdf_payload(
    bctc_override_data: List[Dict[str, Any]],
    qual_score: float,
    c_breakdown: Dict[str, float],
    grade: str,
    rec_ltv_pct: float,
    proposed_limit_bil: float,
    rev_plan_bil: float,
    collateral_val_bil: float,
    evaluation_year: int = 2024,
    company: Optional[Dict[str, Any]] = None,
    qual_criteria_state: Optional[Dict[str, Any]] = None,
    expert_recommendations: str = "",
    operator_name: str = "",
    extra_underwriting_meta: Optional[Dict[str, Any]] = None,
    bctc_by_year: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """
    Xây dựng bộ tham số đầy đủ, chuẩn hóa đơn vị VNĐ và khớp 100% schema cho
    `pdf_report_generator.generate_full_credit_appraisal_pdf_bytes`.
    """
    dyn = compute_dynamic_appraisal_metrics(
        bctc_override_data=bctc_override_data,
        company=company,
        qual_criteria_state=qual_criteria_state,
        bctc_by_year=bctc_by_year,
        selected_year=evaluation_year if bctc_by_year else None,
    )
    rb = dyn["raw_bil"]

    total_assets = rb["ta"] * 1e9
    equity = rb["eq"] * 1e9
    net_sales = rb["sales"] * 1e9
    cogs = rb["cogs"] * 1e9
    cash = rb["cash"] * 1e9
    receivables = rb["ar"] * 1e9
    inventories = rb["inv"] * 1e9
    current_liab = rb["cl"] * 1e9
    st_debt = rb["st_debt"] * 1e9
    interest_exp = rb["interest"] * 1e9
    net_income = rb["ni"] * 1e9
    ocf = rb["ocf"] * 1e9

    current_assets = rb["ca"] * 1e9
    total_liabilities = rb["tl"] * 1e9
    gross_profit = rb["gp"] * 1e9

    extracted_data = {
        evaluation_year: {
            "Total_Assets": total_assets,
            "Equity": equity,
            "Total_Liabilities": total_liabilities,
            "Net_Sales": net_sales,
            "COGS": cogs,
            "Gross_Profit": gross_profit,
            "Current_Assets": current_assets,
            "Current_Liabilities": current_liab,
            "Cash_Equivalents": cash,
            "Accounts_Receivable": receivables,
            "Current_Receivables": receivables,
            "Inventories": inventories,
            "Payables": rb["ap"] * 1e9,
            "Short_Term_Debt": st_debt,
            "Short_Term_Borrowings": st_debt,
            "Interest_Expense": interest_exp,
            "Interest_Expenses": interest_exp,
            "EBT": net_income * 1.25 if net_income > 0 else net_income,
            "Net_Income": net_income,
            "OCF": ocf,
        }
    }

    ews_results = {evaluation_year: dyn["ews"]}

    ccc_info = dyn["ccc"]
    wc_results = {
        "dso": ccc_info["dso"],
        "dsi": ccc_info["dsi"],
        "dpo": ccc_info["dpo"],
        "ccc": ccc_info["ccc"],
        "wctr": ccc_info["wctr"],
        "recommended_ku_tenor_months": max(1, min(12, round(max(30.0, ccc_info["ccc"]) / 30.0))),
    }

    qual_results = {
        "total_qual_score": float(qual_score),
        "group_scores": dict(c_breakdown or {}),
        "radar_data": dict(c_breakdown or {}),
        "big4_unqualified": bool(dyn["big4_unqualified"]),
    }

    underwriting_data: Dict[str, Any] = {
        "requested_limit_branch": float(proposed_limit_bil) * 1e9,
        "planned_sales": float(rev_plan_bil) * 1e9,
        "internal_grade": f"Hạng {grade} (Đạt chuẩn)",
        "collateral_items": [
            {
                "type": "Tài sản bảo đảm đề xuất",
                "description": "Danh mục Tài sản bảo đảm theo định giá thẩm định tại Bước 5",
                "market_value": float(collateral_val_bil) * 1e9,
                "ltv_rate": float(rec_ltv_pct) / 100.0,
            }
        ],
        "audit_trail_logs": list(bctc_override_data or []),
        "expert_recommendations": str(expert_recommendations or "").strip(),
        "operator_name": str(operator_name or "").strip(),
        "big4_unqualified": bool(dyn["big4_unqualified"]),
    }
    if extra_underwriting_meta:
        underwriting_data.update(extra_underwriting_meta)

    return {
        "extracted_data": extracted_data,
        "ews_results": ews_results,
        "wc_results": wc_results,
        "qual_results": qual_results,
        "underwriting_data": underwriting_data,
        "dynamic_metrics": dyn,
    }
