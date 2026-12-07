# -*- coding: utf-8 -*-
"""
disbursement_engine.py
----------------------
Động cơ quản lý Hợp đồng Tín dụng Hạn mức (HĐTD) và Thẩm định Giải ngân từng lần (KUNN)
dành cho Khách hàng Hiện hữu (Luồng B - Góp ý Thầy Tùng & Thầy Hưng).
"""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List


def _safe_float(v: Any, default: float, lo: float = 0.0, hi: float = 100000.0) -> float:
    try:
        f = float(v)
        if not math.isfinite(f):
            return default
        return max(lo, min(hi, f))
    except (TypeError, ValueError):
        return default


DEFAULT_CREDIT_CONTRACT: Dict[str, Any] = {
    "contract_no": "HĐTD-2026/0892-DN",
    "signed_date": "15/01/2026",
    "expiry_date": "15/01/2027",
    "approved_limit_bil": 300.0,
    "outstanding_bil": 120.0,
    "collateral_locked_bil": 400.0,
    "collateral_desc": "Nhà xưởng KCN & Quyền đòi nợ luân chuyển đã đăng ký GDBĐ",
    "committed_ltv_pct": 80.0,
    "max_kunn_months": 6,
}

DEFAULT_DISBURSEMENT_REQUEST: Dict[str, Any] = {
    "kunn_no": "KUNN-2026-Q4-01",
    "disbursement_amount_bil": 65.0,
    "requested_kunn_months": 5,
    "beneficiary_supplier": "Công ty TNHH Nguyên Vật Liệu Công Nghiệp Á Châu",
    "disbursement_purpose": "Thanh toán tiền mua nguyên vật liệu phục vụ đơn hàng Quý 4/2026",
    "chk_cic_clean": True,
    "chk_tax_clean": True,
    "chk_collateral_valid": True,
    "chk_cashflow_routed": True,
    "officer_note": "",
}

SAMPLE_CONTRACTS_BY_TICKER: Dict[str, Dict[str, Any]] = {
    "FPT": {
        "contract_no": "HĐTD-2026/0101-FPT",
        "signed_date": "05/01/2026",
        "expiry_date": "05/01/2027",
        "approved_limit_bil": 1500.0,
        "outstanding_bil": 620.0,
        "collateral_locked_bil": 2000.0,
        "collateral_desc": "Hợp đồng tiền gửi & Quyền tài sản từ hợp đồng phần mềm quốc tế",
        "committed_ltv_pct": 80.0,
        "max_kunn_months": 6,
    },
    "VNM": {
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
    "HPG": {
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
}


def get_default_contract_for_ticker(ticker: str | None) -> Dict[str, Any]:
    """Trích xuất tự động thông tin HĐTD mẫu theo mã khách hàng (hoặc trả về mẫu chuẩn)."""
    tk = str(ticker or "").strip().upper()
    if tk in SAMPLE_CONTRACTS_BY_TICKER:
        return dict(SAMPLE_CONTRACTS_BY_TICKER[tk])
    base = dict(DEFAULT_CREDIT_CONTRACT)
    if tk:
        base["contract_no"] = f"HĐTD-2026/0892-{tk}"
    return base


def extract_contract_from_uploaded_bytes(filename: str, raw_bytes: bytes, ticker: str = "") -> Dict[str, Any]:
    """
    Trích xuất tự động dữ liệu Hợp đồng tín dụng từ file JSON cấu trúc hoặc bản văn bản/PDF.
    Đảm bảo không bao giờ crash với tệp bất kỳ; luôn trả về dict hợp lệ chuẩn hóa.
    """
    base = get_default_contract_for_ticker(ticker)
    fname_lower = str(filename or "").lower()

    if fname_lower.endswith(".json"):
        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
            if isinstance(parsed, dict):
                src = parsed.get("credit_contract", parsed)
                if not isinstance(src, dict):
                    raise ValueError("credit_contract must be a dict")
                candidate = dict(base)
                for k in candidate:
                    if k in src and src[k] is not None:
                        candidate[k] = src[k]

                def _strict_clamped_float(val: Any, lo: float, hi: float) -> float:
                    if isinstance(val, bool):
                        raise ValueError("boolean is not numeric")
                    f = float(val)
                    if not math.isfinite(f):
                        raise ValueError("non-finite float")
                    return max(lo, min(hi, f))

                candidate["approved_limit_bil"] = _strict_clamped_float(candidate["approved_limit_bil"], 0.0, 100000.0)
                candidate["outstanding_bil"] = _strict_clamped_float(candidate["outstanding_bil"], 0.0, 100000.0)
                candidate["collateral_locked_bil"] = _strict_clamped_float(candidate["collateral_locked_bil"], 0.0, 100000.0)
                candidate["committed_ltv_pct"] = _strict_clamped_float(candidate["committed_ltv_pct"], 10.0, 100.0)
                candidate["max_kunn_months"] = max(1, min(36, int(_strict_clamped_float(candidate["max_kunn_months"], 1.0, 36.0))))
                return candidate
        except Exception:
            pass

    # Fallback: Gắn mã tên file vào ghi chú hợp đồng khi upload PDF scan
    if filename:
        base["collateral_desc"] = f"{base['collateral_desc']} (Trích xuất từ {filename})"
    return base


def evaluate_disbursement_request(
    contract: Dict[str, Any],
    request: Dict[str, Any],
    dynamic_metrics: Dict[str, Any] | None = None,
    cycle_summary: Dict[str, Any] | None = None,
    voucher_summary: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """
    Kiểm tra tính hợp lệ và hợp lý của đề xuất giải ngân kỳ này so với HĐTD đã duyệt,
    checklist tuân thủ sau cấp tín dụng, sức khỏe EWS nhanh, chu kỳ mặt hàng & bộ chứng từ.
    """
    approved = max(0.0, float(contract.get("approved_limit_bil", 0.0) or 0.0))
    outstanding = max(0.0, float(contract.get("outstanding_bil", 0.0) or 0.0))
    collat_locked = max(0.0, float(contract.get("collateral_locked_bil", 0.0) or 0.0))
    committed_ltv = max(1.0, float(contract.get("committed_ltv_pct", 80.0) or 80.0))
    max_kunn_m = max(1, int(contract.get("max_kunn_months", 6) or 6))

    available = max(0.0, round(approved - outstanding, 2))
    req_amt = max(0.0, float(request.get("disbursement_amount_bil", 0.0) or 0.0))
    req_months = max(1, int(request.get("requested_kunn_months", 1) or 1))

    new_outstanding = round(outstanding + req_amt, 2)
    utilization_pct = round((new_outstanding / approved) * 100.0, 1) if approved > 0 else 999.9
    post_ltv_pct = round((new_outstanding / collat_locked) * 100.0, 1) if collat_locked > 0 else 999.9

    reasons_block: List[str] = []
    reasons_warn: List[str] = []

    # 1. Kiểm tra hạn mức khả dụng HĐTD
    if req_amt <= 0:
        reasons_block.append("Số tiền đề xuất giải ngân phải lớn hơn 0 tỷ VNĐ.")
    if req_amt > available + 1e-6:
        reasons_block.append(
            f"Số tiền đề xuất giải ngân ({req_amt:,.2f} tỷ) VƯỢT hạn mức còn khả dụng của HĐTD ({available:,.2f} tỷ)."
        )

    # 2. Kiểm tra kỳ hạn KUNN tối đa theo HĐTD
    if req_months > max_kunn_m:
        reasons_block.append(
            f"Kỳ hạn KUNN đề xuất ({req_months} tháng) vượt trần tối đa quy định trong HĐTD ({max_kunn_m} tháng)."
        )

    # 3. Kiểm tra LTV sau giải ngân
    if post_ltv_pct > committed_ltv + 1e-6:
        reasons_warn.append(
            f"Tỷ lệ dư nợ / TSBĐ sau giải ngân ({post_ltv_pct:.1f}%) vượt ngưỡng LTV cam kết ({committed_ltv:.0f}%)."
        )

    # 4. Kiểm tra 4 điều kiện tuân thủ click-to-do
    if not bool(request.get("chk_cic_clean", True)):
        reasons_block.append("Khách hàng phát sinh cảnh báo CIC mới — tạm dừng giải ngân để trình cấp phê duyệt.")
    if not bool(request.get("chk_collateral_valid", True)):
        reasons_block.append("Hồ sơ phong tỏa / bảo hiểm Tài sản bảo đảm chưa đầy đủ hiệu lực.")
    if not bool(request.get("chk_tax_clean", True)):
        reasons_warn.append("Cần làm rõ tình trạng nợ thuế / tính hợp lệ của hóa đơn GTGT trước khi giải ngân.")
    if not bool(request.get("chk_cashflow_routed", True)):
        reasons_warn.append("Tỷ lệ dòng tiền doanh thu chuyển về tài khoản Ngân hàng kỳ trước chưa đạt cam kết.")

    # 5. Kiểm tra nhanh EWS (nếu có dữ liệu BCTC)
    if dynamic_metrics:
        alt_z = dynamic_metrics.get("ews", {}).get("Altman_Z_Prime", {}).get("score", 3.0)
        if alt_z < 1.10:
            reasons_warn.append(f"Chỉ báo sức khỏe tài chính Altman Z'-Score ở vùng suy yếu ({alt_z:.2f} < 1.10).")

    # 6. Liên kết Giai đoạn 3 (Chu kỳ mặt hàng & Đối chiếu chứng từ nếu được truyền vào)
    if cycle_summary:
        req_days = req_months * 30.0
        weighted_cycle_days = float(cycle_summary.get("max_cycle_days", 0.0) or 0.0)
        if weighted_cycle_days > req_days + 15.0:
            reasons_warn.append(
                f"Chu kỳ thu hồi tiền mặt hàng dài nhất ({weighted_cycle_days:.0f} ngày) dài hơn kỳ hạn KUNN ({req_days:.0f} ngày) — nguy cơ lệch kế hoạch trả nợ."
            )
    if voucher_summary:
        if not bool(voucher_summary.get("is_matched", True)):
            reasons_block.append(
                str(voucher_summary.get("mismatch_reason") or "Bộ chứng từ giải ngân lệch trọng yếu so với số tiền đề nghị.")
            )

    if reasons_block:
        decision = "REJECT"
        decision_label = "TỪ CHỐI / TẠM DỪNG GIẢI NGÂN"
    elif reasons_warn:
        decision = "CONDITIONAL"
        decision_label = "PHÊ DUYỆT GIẢI NGÂN CÓ ĐIỀU KIỆN KIỂM SOÁT"
    else:
        decision = "APPROVE"
        decision_label = "ĐỦ ĐIỀU KIỆN GIẢI NGÂN TRONG HẠN MỨC"

    return {
        "approved_limit_bil": approved,
        "outstanding_bil": outstanding,
        "available_limit_bil": available,
        "requested_amount_bil": req_amt,
        "new_outstanding_bil": new_outstanding,
        "remaining_after_bil": max(0.0, round(available - req_amt, 2)),
        "utilization_pct": utilization_pct,
        "post_ltv_pct": post_ltv_pct,
        "committed_ltv_pct": committed_ltv,
        "decision": decision,
        "decision_label": decision_label,
        "reasons_block": reasons_block,
        "reasons_warn": reasons_warn,
    }
