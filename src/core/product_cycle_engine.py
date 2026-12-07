# -*- coding: utf-8 -*-
"""
product_cycle_engine.py
-----------------------
Động cơ bóc tách Chu kỳ Sản xuất – Kinh doanh theo từng Mặt hàng cụ thể (5 khâu:
NVL -> Sản xuất/BTP -> Thành phẩm -> Bán hàng -> Thu tiền) và Tự động Đối chiếu
Bộ chứng từ thực tế với số liệu sổ sách kế toán (Góp ý chuyên sâu của Thầy Tùng).
"""

from __future__ import annotations

import csv
import io
import json
import math
from typing import Any, Dict, List


DEFAULT_PRODUCT_CYCLES: List[Dict[str, Any]] = [
    {
        "product_name": "Mặt hàng A: Linh kiện cơ khí chính xác (Đơn hàng xuất khẩu)",
        "supplier_name": "CTCP Thép Đặc Chủng Nippon VN",
        "days_raw_material": 15.0,
        "days_wip": 25.0,
        "days_finished_goods": 15.0,
        "days_selling": 5.0,
        "days_collection": 45.0,
        "disbursement_allocated_bil": 45.0,
        "repayment_plan_days": 120.0,
    },
    {
        "product_name": "Mặt hàng B: Phụ tùng thay thế tiêu chuẩn (Nội địa quay vòng nhanh)",
        "supplier_name": "Công ty TNHH Kim Khí Á Châu",
        "days_raw_material": 5.0,
        "days_wip": 4.0,
        "days_finished_goods": 5.0,
        "days_selling": 2.0,
        "days_collection": 14.0,
        "disbursement_allocated_bil": 20.0,
        "repayment_plan_days": 60.0,
    },
]

DEFAULT_VOUCHER_CHECKS: List[Dict[str, Any]] = [
    {
        "stage": "1. Mua nguyên vật liệu",
        "doc_type": "HĐ mua bán + Hóa đơn GTGT + PNK",
        "doc_ref": "HĐ-NVL-089 / HĐGTGT #004512 / PNK-1102",
        "book_amount_bil": 45.00,
        "doc_amount_bil": 45.00,
    },
    {
        "stage": "2. Sản xuất & Nhập kho TP",
        "doc_type": "Lệnh SX + Định mức + PNK Thành phẩm",
        "doc_ref": "LSX-2026-11 / PNK-TP-0940",
        "book_amount_bil": 52.40,
        "doc_amount_bil": 52.40,
    },
    {
        "stage": "3. Tiêu thụ & Giao hàng",
        "doc_type": "Đơn đặt hàng (PO) + PXK + Biên bản nghiệm thu",
        "doc_ref": "PO-JP-8821 / PXK-1208 / BBNT-12",
        "book_amount_bil": 68.50,
        "doc_amount_bil": 68.50,
    },
    {
        "stage": "4. Thu tiền qua Ngân hàng",
        "doc_type": "Sao kê TK thanh toán & UNC giải ngân",
        "doc_ref": "UNC-GN-2026 / Sao kê TK 1121",
        "book_amount_bil": 20.00,
        "doc_amount_bil": 20.00,
    },
]


def _clean_nonneg(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or isinstance(val, bool):
            return default
        f = float(val)
        if not math.isfinite(f):
            return default
        return max(0.0, f)
    except (TypeError, ValueError):
        return default


def analyze_product_cycles(
    cycles: List[Dict[str, Any]] | None,
    kunn_tenor_months: int | None = None,
) -> Dict[str, Any]:
    """
    Tính toán chu kỳ thực tế từng mặt hàng (không dùng trung bình cộng mơ hồ để che lấp rủi ro),
    kiểm tra độ khớp giữa thời gian thu hồi tiền của từng mặt hàng với kế hoạch trả nợ / kỳ hạn KUNN.
    """
    rows = cycles if cycles else []
    evaluated_items: List[Dict[str, Any]] = []
    mismatched_products: List[str] = []

    total_allocated = 0.0
    weighted_sum = 0.0
    max_cycle_days = 0.0
    min_cycle_days: float | None = None
    kunn_days = _clean_nonneg(kunn_tenor_months, 0.0) * 30.0 if kunn_tenor_months else 0.0

    for idx, r in enumerate(rows):
        if not isinstance(r, dict):
            continue
        name = str(r.get("product_name") or f"Mặt hàng #{idx + 1}").strip() or f"Mặt hàng #{idx + 1}"
        supplier = str(r.get("supplier_name") or "").strip()
        d_rm = _clean_nonneg(r.get("days_raw_material"), 0.0)
        d_wip = _clean_nonneg(r.get("days_wip"), 0.0)
        d_fg = _clean_nonneg(r.get("days_finished_goods"), 0.0)
        d_sell = _clean_nonneg(r.get("days_selling"), 0.0)
        d_col = _clean_nonneg(r.get("days_collection"), 0.0)
        alloc = _clean_nonneg(r.get("disbursement_allocated_bil"), 0.0)
        plan_days = _clean_nonneg(r.get("repayment_plan_days"), kunn_days if kunn_days > 0 else 90.0)

        # Tổng chu kỳ từ lúc giải ngân mua NVL đến khi thu tiền về tài khoản
        total_days = round(d_rm + d_wip + d_fg + d_sell + d_col, 1)
        effective_cap_days = min(plan_days, kunn_days) if (kunn_days > 0 and plan_days > 0) else (plan_days or kunn_days)

        repayment_aligned = True
        gap_days = 0.0
        if effective_cap_days > 0 and total_days > effective_cap_days:
            repayment_aligned = False
            gap_days = round(total_days - effective_cap_days, 1)
            mismatched_products.append(
                f"{name}: chu kỳ thu hồi vốn {total_days:.0f} ngày > hạn trả nợ {effective_cap_days:.0f} ngày (lệch +{gap_days:.0f} ngày)"
            )

        max_cycle_days = max(max_cycle_days, total_days)
        min_cycle_days = total_days if min_cycle_days is None else min(min_cycle_days, total_days)
        total_allocated += alloc
        weighted_sum += total_days * alloc

        evaluated_items.append(
            {
                "product_name": name,
                "supplier_name": supplier,
                "days_raw_material": d_rm,
                "days_wip": d_wip,
                "days_finished_goods": d_fg,
                "days_selling": d_sell,
                "days_collection": d_col,
                "total_cycle_days": total_days,
                "disbursement_allocated_bil": round(alloc, 2),
                "repayment_plan_days": round(plan_days, 1),
                "repayment_aligned": repayment_aligned,
                "gap_days": gap_days,
            }
        )

    weighted_cycle = round(weighted_sum / total_allocated, 1) if total_allocated > 0 else round(max_cycle_days, 1)
    spread_days = round(max_cycle_days - (min_cycle_days or 0.0), 1)

    return {
        "items": evaluated_items,
        "total_allocated_bil": round(total_allocated, 2),
        "max_cycle_days": round(max_cycle_days, 1),
        "min_cycle_days": round(min_cycle_days or 0.0, 1),
        "cycle_spread_days": spread_days,
        "weighted_cycle_days": weighted_cycle,
        "all_repayment_aligned": len(mismatched_products) == 0,
        "mismatched_products": mismatched_products,
    }


def reconcile_vouchers(
    vouchers: List[Dict[str, Any]] | None,
    requested_disbursement_bil: float | None = None,
    tolerance_pct: float = 2.0,
    critical_pct: float = 5.0,
    enforce_disbursement_cap: bool = False,
) -> Dict[str, Any]:
    """
    Đối chiếu tự động giữa số liệu sổ sách kế toán doanh nghiệp kê khai và giá trị
    bộ chứng từ thực tế (Hợp đồng, Hóa đơn GTGT, PNK/PXK, Sao kê).
    """
    rows = vouchers if vouchers else []
    evaluated_rows: List[Dict[str, Any]] = []
    critical_mismatches: List[str] = []
    minor_warnings: List[str] = []

    total_book = 0.0
    total_doc = 0.0
    input_stage_doc_bil = 0.0

    for idx, r in enumerate(rows):
        if not isinstance(r, dict):
            continue
        stage = str(r.get("stage") or f"Khâu #{idx + 1}").strip()
        doc_type = str(r.get("doc_type") or "Chứng từ gốc").strip()
        doc_ref = str(r.get("doc_ref") or "").strip()
        book_v = _clean_nonneg(r.get("book_amount_bil"), 0.0)
        doc_v = _clean_nonneg(r.get("doc_amount_bil"), 0.0)

        diff_bil = round(doc_v - book_v, 2)
        denom = max(book_v, 0.01)
        diff_pct = round(abs(diff_bil) / denom * 100.0, 2) if (book_v > 0 or doc_v > 0) else 0.0

        if abs(diff_bil) <= 0.05 or diff_pct <= tolerance_pct:
            status = "MATCHED"
            status_label = "Khớp minh bạch"
        elif diff_pct <= critical_pct:
            status = "MINOR_DIFF"
            status_label = f"Lệch nhẹ ({diff_pct:.1f}%)"
            minor_warnings.append(f"{stage} ({doc_ref or doc_type}): chứng từ lệch {diff_bil:+,.2f} tỷ ({diff_pct:.1f}%) so với sổ sách.")
        else:
            status = "CRITICAL_MISMATCH"
            status_label = f"Lệch trọng yếu ({diff_pct:.1f}%)"
            critical_mismatches.append(f"{stage} ({doc_ref or doc_type}): chứng từ {doc_v:,.2f} tỷ lệch {diff_bil:+,.2f} tỷ ({diff_pct:.1f}%) so với sổ sách {book_v:,.2f} tỷ.")

        if "1." in stage or "nguyên vật liệu" in stage.lower() or "mua" in stage.lower():
            input_stage_doc_bil += doc_v

        total_book += book_v
        total_doc += doc_v

        evaluated_rows.append(
            {
                "stage": stage,
                "doc_type": doc_type,
                "doc_ref": doc_ref,
                "book_amount_bil": round(book_v, 2),
                "doc_amount_bil": round(doc_v, 2),
                "diff_bil": diff_bil,
                "diff_pct": diff_pct,
                "status": status,
                "status_label": status_label,
            }
        )

    # Nếu bật chế độ kiểm soát trần giải ngân theo chứng từ đầu vào
    req_disb_clean = _clean_nonneg(requested_disbursement_bil, 0.0)
    if enforce_disbursement_cap and req_disb_clean > 0 and input_stage_doc_bil > 0:
        if req_disb_clean > input_stage_doc_bil * 1.05 + 0.05:
            critical_mismatches.append(
                f"Số tiền đề nghị giải ngân ({req_disb_clean:,.2f} tỷ) cao hơn giá trị bộ chứng từ mua hàng đầu vào ({input_stage_doc_bil:,.2f} tỷ)."
            )

    is_matched = len(critical_mismatches) == 0
    mismatch_reason = " | ".join(critical_mismatches) if critical_mismatches else ""

    return {
        "rows": evaluated_rows,
        "total_book_bil": round(total_book, 2),
        "total_doc_bil": round(total_doc, 2),
        "input_stage_doc_bil": round(input_stage_doc_bil, 2),
        "is_matched": is_matched,
        "has_minor_warnings": len(minor_warnings) > 0,
        "critical_mismatches": critical_mismatches,
        "minor_warnings": minor_warnings,
        "mismatch_reason": mismatch_reason,
    }


def parse_uploaded_vouchers_bytes(filename: str, raw_bytes: bytes) -> List[Dict[str, Any]]:
    """
    Đọc danh sách chứng từ đối chiếu từ tệp JSON hoặc CSV người dùng tải lên.
    Trả về danh sách hợp lệ; nếu tệp lỗi định dạng sẽ trả về danh sách rỗng an toàn (không crash).
    """
    fname = str(filename or "").lower()
    try:
        if fname.endswith(".json"):
            data = json.loads(raw_bytes.decode("utf-8-sig"))
            items = data.get("voucher_checks", data) if isinstance(data, dict) else data
            if isinstance(items, list):
                out = []
                for it in items:
                    if isinstance(it, dict):
                        out.append(
                            {
                                "stage": str(it.get("stage") or "Khâu bổ sung"),
                                "doc_type": str(it.get("doc_type") or "Chứng từ scan"),
                                "doc_ref": str(it.get("doc_ref") or ""),
                                "book_amount_bil": _clean_nonneg(it.get("book_amount_bil"), 0.0),
                                "doc_amount_bil": _clean_nonneg(it.get("doc_amount_bil"), 0.0),
                            }
                        )
                return out
        elif fname.endswith(".csv"):
            reader = csv.DictReader(io.StringIO(raw_bytes.decode("utf-8-sig")))
            expected_fields = {"stage", "doc_type", "doc_ref", "book_amount_bil", "doc_amount_bil"}
            if not reader.fieldnames or not (set(reader.fieldnames) & expected_fields):
                return []
            out = []
            for row in reader:
                if not isinstance(row, dict):
                    continue
                out.append(
                    {
                        "stage": str(row.get("stage") or "Khâu bổ sung"),
                        "doc_type": str(row.get("doc_type") or "Chứng từ CSV"),
                        "doc_ref": str(row.get("doc_ref") or ""),
                        "book_amount_bil": _clean_nonneg(row.get("book_amount_bil"), 0.0),
                        "doc_amount_bil": _clean_nonneg(row.get("doc_amount_bil"), 0.0),
                    }
                )
            return out
    except Exception:
        return []
    return []
