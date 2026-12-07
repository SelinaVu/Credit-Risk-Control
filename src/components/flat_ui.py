"""Các UI Component tái sử dụng theo ngôn ngữ thiết kế Flat Able (Phương án B: Banking Navy)."""

import html
import streamlit as st


def _clean_html(raw: str) -> str:
    """Nén chuỗi HTML về một dòng gọn để tránh CommonMark tách khối hoặc biến thành <pre><code>."""
    return " ".join(line.strip() for line in raw.splitlines() if line.strip())


def render_sidebar_user_card(operator_name: str, role_label: str, email: str | None = None) -> None:
    """Hiển thị khối hồ sơ cán bộ thẩm định ở đầu Dark Sidebar kiểu Flat Able."""
    safe_name = html.escape(operator_name or "Cán bộ Thẩm định")
    safe_role = html.escape(role_label or "Chuyên viên Thẩm định")
    email_html = (
        f'<div style="font-size: 0.72rem; color: #94a3b8; margin-top: 2px;">{html.escape(email)}</div>'
        if email
        else ""
    )
    st.markdown(
        _clean_html(
            f"""
            <div class="sidebar-user-block">
                <div style="font-size: 0.7rem; color: #60a5fa; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em;">{safe_role}</div>
                <div style="font-size: 0.95rem; font-weight: 700; color: #ffffff; margin-top: 2px;">{safe_name}</div>
                {email_html}
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def render_page_header(title: str, breadcrumb: str, right_badge: str = "") -> None:
    """Hiển thị tiêu đề trang + breadcrumb chuẩn Flat Able."""
    safe_title = html.escape(title)
    safe_bc = html.escape(breadcrumb)
    badge_html = f"<div>{_clean_html(right_badge)}</div>" if right_badge else ""
    st.markdown(
        _clean_html(
            f"""
            <div class="flat-page-header">
                <div>
                    <div class="flat-page-title">{safe_title}</div>
                    <div class="flat-breadcrumb">{safe_bc}</div>
                </div>
                {badge_html}
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def render_flat_stat_grid(items: list[dict]) -> None:
    """Render thẻ lưới 2x2 (4 ô chỉ số) theo mẫu .flat-card của Flat Able.

    Mỗi phần tử trong `items` gồm: label, value, sub, color (hex).
    """
    cells_html = []
    for item in items[:4]:
        color = item.get("color", "#0f172a")
        cells_html.append(
            _clean_html(
                f"""
                <div class="flat-stat-cell">
                    <div class="flat-stat-label">{html.escape(str(item.get("label", "")))}</div>
                    <div class="flat-stat-num" style="color: {color};">{html.escape(str(item.get("value", "")))}</div>
                    <div class="flat-stat-sub">{html.escape(str(item.get("sub", "")))}</div>
                </div>
                """
            )
        )
    st.markdown(
        _clean_html(f'<div class="flat-stat-2x2">{"".join(cells_html)}</div>'),
        unsafe_allow_html=True,
    )


def render_flat_metric_card(
    title: str,
    value: str,
    badge_text: str,
    desc: str,
    tone: str = "safe",
    unit: str = "",
) -> None:
    """Render 1 thẻ chỉ số Flat Able với viền trên 3px theo trạng thái rủi ro."""
    tone_map = {
        "safe": ("flat-card-safe", "badge-safe", "#047857"),
        "warning": ("flat-card-warning", "badge-warning", "#b45309"),
        "danger": ("flat-card-danger", "badge-danger", "#b91c1c"),
        "info": ("flat-card-info", "badge-cloud", "#1d4ed8"),
        "primary": ("", "badge-navy", "#1e3a8a"),
    }
    card_cls, badge_cls, val_color = tone_map.get(tone, tone_map["primary"])
    unit_html = (
        f' <span style="font-size:0.85rem; font-weight:500; color:#64748b;">{html.escape(unit)}</span>'
        if unit
        else ""
    )
    st.markdown(
        _clean_html(
            f"""
            <div class="flat-card {card_cls}" style="height: 100%; margin-bottom: 0;">
                <div class="metric-title">{html.escape(title)}</div>
                <div class="metric-val" style="color: {val_color};">{html.escape(value)}{unit_html}</div>
                <div class="badge-pill {badge_cls}">{html.escape(badge_text)}</div>
                <div class="metric-desc">{html.escape(desc)}</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def render_flat_summary_footer_card(
    title: str,
    big_value: str,
    badge_text: str,
    subtitle: str,
    footer_cols: list[tuple[str, str]],
) -> None:
    """Render thẻ tóm tắt có chân 3 cột màu Navy (kiểu widget Support Requests của Flat Able)."""
    cols_html = "".join(
        f'<div><div class="flat-footer-val">{html.escape(str(val))}</div>'
        f'<div class="flat-footer-lbl">{html.escape(str(lbl))}</div></div>'
        for val, lbl in footer_cols[:3]
    )
    st.markdown(
        _clean_html(
            f"""
            <div class="flat-summary-card">
                <div class="flat-summary-body">
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
                        <span style="font-size:1.5rem; font-weight:800; color:#0f172a;" class="tabular-nums">{html.escape(big_value)}</span>
                        <span class="badge-pill badge-navy" style="margin-top:0;">{html.escape(badge_text)}</span>
                    </div>
                    <div style="font-size:0.86rem; font-weight:700; color:#1e3a8a; margin-top:4px;">{html.escape(title)}</div>
                    <div style="font-size:0.76rem; color:#64748b; margin-top:4px;">{html.escape(subtitle)}</div>
                </div>
                <div class="flat-footer-3col">{cols_html}</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def render_flat_hybrid_banner(
    grade: str,
    hybrid_score: float,
    quant_w_pct: int,
    quant_score: float,
    qual_score: float,
    max_ltv: str,
) -> None:
    """Render Banner ngang hiển thị Điểm Hybrid & Hạng tín dụng nội bộ."""
    qual_w_pct = 100 - quant_w_pct
    st.markdown(
        _clean_html(
            f"""
            <div class="flat-hybrid-banner">
                <div class="flat-hybrid-grade-rail">
                    <div style="font-size:0.68rem; text-transform:uppercase; color:#93c5fd; font-weight:700; letter-spacing:0.05em;">Hạng TD</div>
                    <div style="font-size:1.85rem; font-weight:900; line-height:1.1;">{html.escape(grade)}</div>
                </div>
                <div class="flat-hybrid-content">
                    <div>
                        <div style="font-size:0.75rem; color:#93c5fd; font-weight:700; text-transform:uppercase;">Điểm Xếp Hạng Hỗn Hợp (Hybrid Credit Score)</div>
                        <div style="font-size:1.65rem; font-weight:800; line-height:1.2;" class="tabular-nums">{hybrid_score:.1f} <span style="font-size:0.9rem; font-weight:400; color:#cbd5e1;">/ 100 điểm</span></div>
                        <div style="font-size:0.8rem; color:#e2e8f0; margin-top:2px;">
                            Định lượng ({quant_w_pct}%): <strong>{quant_score:.1f}đ</strong> &nbsp;|&nbsp;
                            Định tính 5Cs ({qual_w_pct}%): <strong>{qual_score:.1f}đ</strong>
                        </div>
                    </div>
                    <div style="text-align:right;">
                        <span style="display:inline-block; background:rgba(16,185,129,0.22); border:1px solid rgba(110,231,183,0.45); color:#ecfdf5; padding:6px 12px; border-radius:4px; font-size:0.82rem; font-weight:700;">
                            Trần LTV khuyến nghị: {html.escape(max_ltv)}
                        </span>
                    </div>
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
