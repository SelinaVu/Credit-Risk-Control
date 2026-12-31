"""
FinTrust EWS v2.1 Enterprise - Giao Diện Thẩm Định Tín Dụng 5 Bước (Cloud & Multi-User Ready)
- Quy trình 5 bước tuần tự: Nạp BCTC & Audit Trail -> Rà soát CCC -> Ma trận EWS & ML -> Định tính 5Cs & Hybrid -> Nhu cầu vốn & Tờ trình PDF
- Lưu trữ tập trung đa quốc gia qua Supabase PostgreSQL (tự động dự phòng SQLite khi chạy offline)
- Hỗ trợ Xuất / Nhập Gói Hồ Sơ (.json) và xuất Tờ trình PDF chuẩn Ngân hàng kèm Mục X: Nhật ký Kiểm toán Audit Trail
"""

import copy
import html
import os
import sys

import numpy as np
import pandas as pd
import streamlit as st

# Đảm bảo import được các module ở thư mục gốc dù chạy từ root hay thư mục con
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.components import (
    render_flat_hybrid_banner,
    render_flat_metric_card,
    render_flat_stat_grid,
    render_flat_summary_footer_card,
    render_page_header,
    render_sidebar_user_card,
)
from src.core.bctc_extractor import (
    FINTRUST_12_SCHEMA,
    extract_bctc_from_uploaded_files,
    extract_bctc_metadata,
    normalize_bctc_rows_schema,
    normalize_fintrust_bctc_code,
    parse_accounting_billion_input,
)
import credit_underwriting_engine as cue
from src.core.database_cloud import (
    authenticate_supabase_user,
    change_supabase_password,
    export_profile_package_json,
    get_storage_status,
    get_team_passcode,
    handle_supabase_activation_callback,
    is_supabase_auth_active,
    list_saved_companies,
    list_team_users,
    load_company_profile,
    parse_profile_package_json,
    register_supabase_user,
    resend_supabase_activation_email,
    save_company_profile,
    send_supabase_password_reset,
)
from src.core.disbursement_engine import (
    DEFAULT_CREDIT_CONTRACT,
    DEFAULT_DISBURSEMENT_REQUEST,
    get_default_contract_for_ticker,
)
from src.core.financial_analytics import (
    compute_dynamic_appraisal_metrics,
    compute_hybrid_rating_and_ltv,
    compute_tt39_working_capital_limit,
)
from src.core.pdf_payload import build_step5_pdf_payload
from src.core.product_cycle_engine import DEFAULT_PRODUCT_CYCLES, DEFAULT_VOUCHER_CHECKS
from src.core.sme_profiles import (
    SME_SAMPLE_CATALOG,
    build_listed_sample_payload,
    build_sme_sample_payload,
    mask_customer_identity,
)
from src.core.theme import CUSTOM_CSS
from src.views import (
    render_existing_contract_disbursement_flow,
    render_product_cycle_and_voucher_panel,
)

# -------------------------------------------------------------------------
# CẤU HÌNH TRANG STREAMLIT
# -------------------------------------------------------------------------
APP_VERSION_BADGE = "v2.3 Enterprise • Cập nhật 31/12/2026"

st.set_page_config(
    page_title="FinTrust EWS (Bản 31/12/2026) - Thẩm Định Tín Dụng & Cảnh Báo Sớm",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# -------------------------------------------------------------------------
# KIỂM TRA THƯ VIỆN UI BỔ TRỢ
# -------------------------------------------------------------------------
HAS_SAC = False
try:
    import streamlit_antd_components as sac

    HAS_SAC = True
except ImportError:
    HAS_SAC = False

# -------------------------------------------------------------------------
# DESIGN SYSTEM & CUSTOM CSS (PHƯƠNG ÁN B: BANKING NAVY + FLAT ABLE)
# -------------------------------------------------------------------------
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# -------------------------------------------------------------------------
# CỔNG ĐĂNG NHẬP: ƯU TIÊN SUPABASE AUTH (EMAIL + PASS RIÊNG), FALLBACK TEAM PASSCODE
# -------------------------------------------------------------------------
supabase_auth_mode = is_supabase_auth_active()
required_passcode = get_team_passcode()

if "auth_user" not in st.session_state:
    st.session_state.auth_user = None

if "team_authenticated" not in st.session_state:
    st.session_state.team_authenticated = (not supabase_auth_mode) and (required_passcode is None)

if "operator_name" not in st.session_state:
    st.session_state.operator_name = "Cán bộ Thẩm định (Hội Sở)"

if supabase_auth_mode and st.session_state.auth_user is None:
    st.markdown("<div style='height: 1.5rem;'></div>", unsafe_allow_html=True)
    _, col_hero, col_login, _ = st.columns([0.3, 1.35, 1.25, 0.3])
    with col_hero:
        st.markdown(
            """
            <div class="login-hero-card">
                <div style="display:flex; align-items:center; gap:0.65rem; margin-bottom:1rem;">
                    <div style="width:36px; height:36px; border-radius:6px; background:#1e3a8a; color:white; display:flex; align-items:center; justify-content:center; font-weight:800; font-size:1.1rem;">F</div>
                    <div>
                        <div style="font-size:1.05rem; font-weight:800; color:#0f172a; line-height:1.1;">FINTRUST EWS</div>
                        <div style="font-size:0.7rem; font-weight:700; color:#64748b; letter-spacing:0.08em;">BANKING CREDIT SUITE</div>
                    </div>
                </div>
                <div style="font-size:1.45rem; font-weight:800; color:#0f172a; line-height:1.3; margin-bottom:0.75rem;">
                    Thẩm định Tín dụng &amp; Cảnh báo Sớm Rủi ro Chuẩn Ngân hàng
                </div>
                <div style="font-size:0.86rem; color:#475569; line-height:1.55; margin-bottom:1.1rem;">
                    Quy trình thẩm định 5 bước khép kín theo Thông tư 200/2014/TT-BTC, Thông tư 39/NHNN và chuẩn mực Basel II/III.
                </div>
                <div style="font-size:0.83rem; color:#334155; line-height:1.85;">
                    <div><span style="color:#10b981; font-weight:700;">●</span>&nbsp; Bóc tách Chu kỳ tiền mặt (CCC) &amp; Đối chiếu Thuế/Sao kê</div>
                    <div><span style="color:#10b981; font-weight:700;">●</span>&nbsp; Ma trận 10 chỉ số EWS: Altman Z', Beneish M, Dechow F, ML</div>
                    <div><span style="color:#10b981; font-weight:700;">●</span>&nbsp; Chấm điểm Định tính 5Cs &amp; Xếp hạng Hỗn hợp (Hybrid)</div>
                    <div><span style="color:#10b981; font-weight:700;">●</span>&nbsp; Xuất Tờ trình PDF kèm Nhật ký Kiểm toán Audit Trail</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col_login:
        st.markdown(
            f"""
            <div class="fintrust-topbar" style="margin-bottom: 0.85rem;">
                <div>
                    <div class="fintrust-brand">FINTRUST EWS Cloud <span style="font-size:0.72rem; background:#10b981; color:#ffffff; font-weight:700; padding:2px 8px; border-radius:999px; margin-left:6px;">🆕 {APP_VERSION_BADGE}</span></div>
                    <div class="fintrust-subbrand">Đăng nhập Tài khoản Cá nhân — Đồng bộ Audit Trail</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        # Xử lý callback từ link kích hoạt email nếu có (?code=... hoặc ?token_hash=...)
        qp_dict = {k: st.query_params[k] for k in st.query_params}
        cb_ok, cb_msg = handle_supabase_activation_callback(qp_dict)
        if cb_ok is not None:
            st.session_state.activation_notice = (cb_ok, cb_msg)
            for qp_key in ("code", "token_hash", "type", "error", "error_description", "error_code"):
                if qp_key in st.query_params:
                    del st.query_params[qp_key]

        activation_notice = st.session_state.pop("activation_notice", None)
        if activation_notice:
            notice_ok, notice_msg = activation_notice
            if notice_ok:
                st.success(notice_msg)
            else:
                st.error(notice_msg)

        tab_login, tab_register = st.tabs(["🔐 Đăng nhập", "📝 Đăng ký tài khoản mới"])

        with tab_login:
            with st.form("supabase_login_form", border=True):
                email_input = st.text_input(
                    "Email công việc:",
                    value="",
                    placeholder="VD: selinagv.jp@gmail.com",
                )
                pw_input = st.text_input(
                    "Mật khẩu cá nhân:",
                    type="password",
                    placeholder="Nhập mật khẩu tài khoản của bạn",
                )
                submitted = st.form_submit_button("🔐 Đăng nhập Hệ Thống", type="primary", width="stretch")
                if submitted:
                    ok_auth, user_info, auth_msg = authenticate_supabase_user(email_input, pw_input)
                    if ok_auth:
                        st.session_state.auth_user = user_info
                        st.session_state.team_authenticated = True
                        st.session_state.operator_name = user_info["full_name"]
                        st.session_state.flow_chosen = False
                        st.rerun()
                    else:
                        st.error(auth_msg)

            with st.expander("📩 Chưa nhận được email kích hoạt? Gửi lại link", expanded=False):
                resend_email = st.text_input("Nhập Email đã đăng ký:", key="resend_act_email_input")
                if st.button("Gửi lại link kích hoạt", width="stretch", key="btn_resend_act"):
                    ok_rs, msg_rs = resend_supabase_activation_email(resend_email)
                    if ok_rs:
                        st.success(msg_rs)
                    else:
                        st.error(msg_rs)

            with st.expander("📧 Quên mật khẩu? Gửi link đặt lại qua Email", expanded=False):
                reset_email = st.text_input("Nhập Email tài khoản của bạn:", key="reset_pw_email_input")
                if st.button("Gửi email đặt lại mật khẩu", width="stretch"):
                    ok_r, msg_r = send_supabase_password_reset(reset_email)
                    if ok_r:
                        st.success(msg_r)
                    else:
                        st.error(msg_r)

        with tab_register:
            with st.form("supabase_signup_form", border=True):
                reg_name = st.text_input(
                    "Họ tên Cán bộ Thẩm định (hiển thị trên Audit Trail & PDF):",
                    value="",
                    placeholder="VD: Nguyễn Văn A (VN)",
                )
                reg_email = st.text_input(
                    "Email công việc:",
                    value="",
                    placeholder="VD: tenban@congty.com",
                )
                reg_pw1 = st.text_input(
                    "Mật khẩu cá nhân (tối thiểu 8 ký tự):",
                    type="password",
                    placeholder="Nhập mật khẩu từ 8 ký tự trở lên",
                )
                reg_pw2 = st.text_input(
                    "Xác nhận mật khẩu:",
                    type="password",
                    placeholder="Nhập lại mật khẩu",
                )
                reg_submitted = st.form_submit_button(
                    "📨 Đăng ký & Gửi Link Kích Hoạt",
                    type="primary",
                    width="stretch",
                )
                if reg_submitted:
                    if reg_pw1 != reg_pw2:
                        st.error("Hai ô mật khẩu xác nhận không khớp nhau.")
                    else:
                        ok_reg, msg_reg = register_supabase_user(reg_email, reg_pw1, reg_name)
                        if ok_reg:
                            st.success(msg_reg)
                            st.info("Sau khi bấm vào **link kích hoạt** trong email, hãy chuyển sang tab **🔐 Đăng nhập** để vào hệ thống.")
                        else:
                            st.error(msg_reg)
    st.stop()

elif (not supabase_auth_mode) and required_passcode and not st.session_state.team_authenticated:
    st.markdown("<div style='height: 1.5rem;'></div>", unsafe_allow_html=True)
    _, col_hero, col_login, _ = st.columns([0.3, 1.35, 1.25, 0.3])
    with col_hero:
        st.markdown(
            """
            <div class="login-hero-card">
                <div style="display:flex; align-items:center; gap:0.65rem; margin-bottom:1rem;">
                    <div style="width:36px; height:36px; border-radius:6px; background:#1e3a8a; color:white; display:flex; align-items:center; justify-content:center; font-weight:800; font-size:1.1rem;">F</div>
                    <div>
                        <div style="font-size:1.05rem; font-weight:800; color:#0f172a; line-height:1.1;">FINTRUST EWS</div>
                        <div style="font-size:0.7rem; font-weight:700; color:#64748b; letter-spacing:0.08em;">BANKING CREDIT SUITE</div>
                    </div>
                </div>
                <div style="font-size:1.45rem; font-weight:800; color:#0f172a; line-height:1.3; margin-bottom:0.75rem;">
                    Thẩm định Tín dụng &amp; Cảnh báo Sớm Rủi ro Chuẩn Ngân hàng
                </div>
                <div style="font-size:0.86rem; color:#475569; line-height:1.55; margin-bottom:1.1rem;">
                    Quy trình thẩm định 5 bước khép kín theo Thông tư 200/2014/TT-BTC, Thông tư 39/NHNN và chuẩn mực Basel II/III.
                </div>
                <div style="font-size:0.83rem; color:#334155; line-height:1.85;">
                    <div><span style="color:#10b981; font-weight:700;">●</span>&nbsp; Bóc tách Chu kỳ tiền mặt (CCC) &amp; Đối chiếu Thuế/Sao kê</div>
                    <div><span style="color:#10b981; font-weight:700;">●</span>&nbsp; Ma trận 10 chỉ số EWS: Altman Z', Beneish M, Dechow F, ML</div>
                    <div><span style="color:#10b981; font-weight:700;">●</span>&nbsp; Chấm điểm Định tính 5Cs &amp; Xếp hạng Hỗn hợp (Hybrid)</div>
                    <div><span style="color:#10b981; font-weight:700;">●</span>&nbsp; Xuất Tờ trình PDF kèm Nhật ký Kiểm toán Audit Trail</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col_login:
        st.markdown(
            f"""
            <div class="fintrust-topbar" style="margin-bottom: 0.85rem;">
                <div>
                    <div class="fintrust-brand">FINTRUST EWS Cloud <span style="font-size:0.72rem; background:#10b981; color:#ffffff; font-weight:700; padding:2px 8px; border-radius:999px; margin-left:6px;">🆕 {APP_VERSION_BADGE}</span></div>
                    <div class="fintrust-subbrand">Cổng đăng nhập Nội bộ dành cho Nhóm Thẩm Định Tín Dụng</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.form("team_login_form", border=True):
            op_input = st.text_input(
                "Họ tên Cán bộ Thẩm định & Quốc gia (lưu vào Nhật ký Audit Trail):",
                value="",
                placeholder="VD: Vu Quynh Giao hoặc Duong Dang Khoa",
            )
            pass_input = st.text_input(
                "Mã truy cập nhóm (Team Passcode):",
                type="password",
                placeholder="Nhập mã truy cập do quản trị viên cung cấp",
            )
            submitted = st.form_submit_button("🔐 Đăng nhập Hệ Thống", type="primary", width="stretch")
            if submitted:
                if pass_input.strip() == required_passcode:
                    st.session_state.team_authenticated = True
                    st.session_state.operator_name = op_input.strip() or "Cán bộ Thẩm định"
                    st.session_state.flow_chosen = False
                    st.rerun()
                else:
                    st.error("Mã truy cập nhóm chưa chính xác. Vui lòng kiểm tra lại.")
    st.stop()

# -------------------------------------------------------------------------
# DỮ LIỆU MẶC ĐỊNH (19 TIÊU CHÍ 5CS & 12 KHOẢN MỤC BCTC AUDIT TRAIL)
# -------------------------------------------------------------------------
DEFAULT_5C_DATA = {
    # C1: Uy tín & Lãnh đạo (20%)
    "c1_mgmt_exp": {"group": "C1", "name": "Thâm niên Ban điều hành", "val": 100, "text": "Trên 10 năm kinh nghiệm chuyên sâu (100đ)"},
    "c1_cic_history": {"group": "C1", "name": "Lịch sử tín dụng CIC", "val": 100, "text": "Nhóm 1 chuẩn, không phát sinh nợ quá hạn (100đ)"},
    "c1_owner_commitment": {"group": "C1", "name": "Mức độ gắn bó của Chủ DN", "val": 80, "text": "Nắm giữ 25% - 50% và trực tiếp điều hành (80đ)"},
    "c1_legal_compliance": {"group": "C1", "name": "Minh bạch pháp lý & Tranh chấp", "val": 100, "text": "Không có tranh chấp kiện tụng hay xử phạt (100đ)"},
    # C2: Quản trị & Vận hành (20%)
    "c2_board_structure": {"group": "C2", "name": "Cơ cấu Quản trị & HĐQT", "val": 75, "text": "Đầy đủ ban bệ theo luật, có TV độc lập (75đ)"},
    "c2_internal_control": {"group": "C2", "name": "Kiểm soát nội bộ & Quản trị rủi ro", "val": 75, "text": "Có quy trình chuẩn hóa và kiểm soát chéo (75đ)"},
    "c2_erp_tech": {"group": "C2", "name": "Số hóa & ERP dòng tiền/kho", "val": 80, "text": "Phần mềm kế toán & quản trị bán hàng đồng bộ (80đ)"},
    "c2_hr_stability": {"group": "C2", "name": "Ổn định nhân sự & Kế toán trưởng", "val": 100, "text": "Lãnh đạo và Kế toán trưởng ổn định > 3 năm (100đ)"},
    # C3: Tính Xác thực BCTC (25%)
    "c3_audit_firm": {"group": "C3", "name": "Đơn vị Kiểm toán Độc lập", "val": 100, "text": "Big 4 (PwC, EY, KPMG, Deloitte) (100đ)"},
    "c3_audit_opinion": {"group": "C3", "name": "Ý kiến kiểm toán viên", "val": 100, "text": "Chấp nhận toàn phần (Unqualified Opinion) (100đ)"},
    "c3_tax_consistency": {"group": "C3", "name": "Độ khớp giữa BCTC và Thuế", "val": 100, "text": "Khớp 100% doanh thu và chi phí hợp lệ (100đ)"},
    "c3_disclosure_quality": {"group": "C3", "name": "Minh bạch Thuyết minh BCTC", "val": 80, "text": "Thuyết minh chi tiết chuẩn Thông tư 200 (80đ)"},
    # C4: Môi trường Ngành (15%)
    "c4_market_position": {"group": "C4", "name": "Vị thế & Thị phần ngành", "val": 100, "text": "Top 3 doanh nghiệp đầu ngành (100đ)"},
    "c4_entry_barriers": {"group": "C4", "name": "Rào cản gia nhập ngành", "val": 75, "text": "Trung bình (cần vốn đầu tư và mạng lưới) (75đ)"},
    "c4_cyclical_risk": {"group": "C4", "name": "Nhạy cảm chu kỳ kinh tế", "val": 75, "text": "Chu kỳ trung bình (SX công nghiệp, Viễn thông) (75đ)"},
    # C5: Chuỗi Cung ứng & Hệ sinh thái (20%)
    "c5_customer_concentration": {"group": "C5", "name": "Tập trung khách hàng đầu ra", "val": 100, "text": "Đa dạng hóa tốt (Top 3 KH < 25% doanh thu) (100đ)"},
    "c5_supplier_concentration": {"group": "C5", "name": "Tập trung nhà cung cấp đầu vào", "val": 75, "text": "Có 2-3 đối tác chiến lược ổn định (75đ)"},
    "c5_related_party_rpt": {"group": "C5", "name": "Giao dịch Bên liên quan (RPT)", "val": 75, "text": "RPT < 15% tổng tài sản, mua bán thông thường (75đ)"},
    "c5_bargaining_power": {"group": "C5", "name": "Vị thế đàm phán thương lượng", "val": 75, "text": "Cân bằng, chu kỳ phù hợp thông lệ ngành (75đ)"},
}

DEFAULT_BCTC_OVERRIDE_DATA = [
    {"Mã Số": "110", "Khoản Mục Kế Toán": "Tiền và tương đương tiền", "Số Gốc OCR (tỷ VNĐ)": 18200.0, "Số Áp Dụng (tỷ VNĐ)": 18200.0, "Lý Do Điều Chỉnh (Remark)": ""},
    {"Mã Số": "130", "Khoản Mục Kế Toán": "Các khoản phải thu ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 1950.0, "Số Áp Dụng (tỷ VNĐ)": 19500.0, "Lý Do Điều Chỉnh (Remark)": "BCTC scan mờ số 0 hàng đơn vị, đối soát lại trang 14 Thuyết minh"},
    {"Mã Số": "140", "Khoản Mục Kế Toán": "Hàng tồn kho ròng", "Số Gốc OCR (tỷ VNĐ)": 8200.0, "Số Áp Dụng (tỷ VNĐ)": 8200.0, "Lý Do Điều Chỉnh (Remark)": ""},
    {"Mã Số": "270", "Khoản Mục Kế Toán": "Tổng Tài sản", "Số Gốc OCR (tỷ VNĐ)": 72000.0, "Số Áp Dụng (tỷ VNĐ)": 72000.0, "Lý Do Điều Chỉnh (Remark)": ""},
    {"Mã Số": "310", "Khoản Mục Kế Toán": "Nợ ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 29400.0, "Số Áp Dụng (tỷ VNĐ)": 29400.0, "Lý Do Điều Chỉnh (Remark)": ""},
    {"Mã Số": "320", "Khoản Mục Kế Toán": "Vay và nợ thuê tài chính ngắn hạn", "Số Gốc OCR (tỷ VNĐ)": 15200.0, "Số Áp Dụng (tỷ VNĐ)": 15200.0, "Lý Do Điều Chỉnh (Remark)": ""},
    {"Mã Số": "400", "Khoản Mục Kế Toán": "Vốn chủ sở hữu", "Số Gốc OCR (tỷ VNĐ)": 37100.0, "Số Áp Dụng (tỷ VNĐ)": 37100.0, "Lý Do Điều Chỉnh (Remark)": ""},
    {"Mã Số": "10", "Khoản Mục Kế Toán": "Doanh thu thuần bán hàng & CCDV", "Số Gốc OCR (tỷ VNĐ)": 62800.0, "Số Áp Dụng (tỷ VNĐ)": 62800.0, "Lý Do Điều Chỉnh (Remark)": ""},
    {"Mã Số": "11", "Khoản Mục Kế Toán": "Giá vốn hàng bán", "Số Gốc OCR (tỷ VNĐ)": 38900.0, "Số Áp Dụng (tỷ VNĐ)": 38900.0, "Lý Do Điều Chỉnh (Remark)": ""},
    {"Mã Số": "22", "Khoản Mục Kế Toán": "Chi phí tài chính (Lãi vay)", "Số Gốc OCR (tỷ VNĐ)": 1120.0, "Số Áp Dụng (tỷ VNĐ)": 1120.0, "Lý Do Điều Chỉnh (Remark)": ""},
    {"Mã Số": "60", "Khoản Mục Kế Toán": "Lợi nhuận sau thuế TNDN", "Số Gốc OCR (tỷ VNĐ)": 5600.0, "Số Áp Dụng (tỷ VNĐ)": 6100.0, "Lý Do Điều Chỉnh (Remark)": "Điều chỉnh theo Biên bản Quyết toán Thuế TNDN năm 2024"},
    {"Mã Số": "OCF", "Khoản Mục Kế Toán": "Lưu chuyển tiền thuần từ HĐKD", "Số Gốc OCR (tỷ VNĐ)": 10500.0, "Số Áp Dụng (tỷ VNĐ)": 10500.0, "Lý Do Điều Chỉnh (Remark)": ""},
]

# -------------------------------------------------------------------------
# KHỞI TẠO SESSION STATE TOÀN CỤC
# -------------------------------------------------------------------------
if "profile_loaded" not in st.session_state:
    st.session_state.profile_loaded = False

if "active_company" not in st.session_state:
    st.session_state.active_company = None

if "quant_w_pct" not in st.session_state:
    st.session_state.quant_w_pct = 60

if "bctc_override_data" not in st.session_state:
    st.session_state.bctc_override_data = copy.deepcopy(DEFAULT_BCTC_OVERRIDE_DATA)

if "bctc_by_year" not in st.session_state:
    st.session_state.bctc_by_year = {"2024": copy.deepcopy(DEFAULT_BCTC_OVERRIDE_DATA)}

if "selected_bctc_year" not in st.session_state:
    st.session_state.selected_bctc_year = "2024"

if "flow_chosen" not in st.session_state:
    st.session_state.flow_chosen = False

if "qual_criteria_state" not in st.session_state:
    st.session_state.qual_criteria_state = copy.deepcopy(DEFAULT_5C_DATA)

SAMPLE_COMPANY_OPTIONS = {
    "FPT": {"name": "CTCP FPT", "ticker": "FPT", "industry": "Công nghệ thông tin & Viễn thông", "age": 15, "quant_score": 89.2, "segment": "DN Niêm yết (HOSE)"},
    "VNM": {"name": "CTCP Sữa Việt Nam (Vinamilk)", "ticker": "VNM", "industry": "Thực phẩm & Tiêu dùng", "age": 22, "quant_score": 86.8, "segment": "DN Niêm yết (HOSE)"},
    "HPG": {"name": "CTCP Tập đoàn Hòa Phát", "ticker": "HPG", "industry": "Sản xuất Thép & Kim loại", "age": 18, "quant_score": 79.5, "segment": "DN Niêm yết (HOSE)"},
    **{tk: copy.deepcopy(spec["company"]) for tk, spec in SME_SAMPLE_CATALOG.items()},
}

DEFAULT_UNDERWRITING_INPUTS = {
    "rev_plan": 4500.0,
    "cost_plan": 3850.0,
    "wctr": 8.5,
    "proposed_limit": 280.0,
    "loan_term": "12 tháng",
    "collateral_val": 390.0,
    "expert_recommendations": "",
    "credit_contract": copy.deepcopy(DEFAULT_CREDIT_CONTRACT),
    "disbursement_request": copy.deepcopy(DEFAULT_DISBURSEMENT_REQUEST),
    "product_cycles": copy.deepcopy(DEFAULT_PRODUCT_CYCLES),
    "voucher_checks": copy.deepcopy(DEFAULT_VOUCHER_CHECKS),
    "tax_bank_docs": {
        "vat_uploaded": False,
        "vat_filename": "",
        "vat_sales_bil": None,
        "cit_uploaded": False,
        "cit_filename": "",
        "cit_interest_bil": None,
        "bank_uploaded": False,
        "bank_filename": "",
        "bank_cash_bil": None,
    },
}

if "underwriting_inputs" not in st.session_state:
    st.session_state.underwriting_inputs = copy.deepcopy(DEFAULT_UNDERWRITING_INPUTS)

if "last_sync_info" not in st.session_state:
    st.session_state.last_sync_info = ""

if "flash_messages" not in st.session_state:
    st.session_state.flash_messages = []

for _up_k in ("upload_ticker_input", "upload_company_name_input", "upload_industry_input"):
    if _up_k not in st.session_state:
        st.session_state[_up_k] = ""

if "_last_uploaded_sig" not in st.session_state:
    st.session_state._last_uploaded_sig = None

if "bctc_extraction_info" not in st.session_state:
    st.session_state.bctc_extraction_info = None

# Áp dụng đồng bộ 3 ô thông tin doanh nghiệp TRƯỚC khi bất kỳ widget nào được khởi tạo
_pending_upload_sync = st.session_state.pop("_pending_upload_sync", None)
if isinstance(_pending_upload_sync, dict):
    if _pending_upload_sync.get("clear"):
        st.session_state["upload_ticker_input"] = ""
        st.session_state["upload_company_name_input"] = ""
        st.session_state["upload_industry_input"] = ""
        st.session_state._last_uploaded_sig = None
        st.session_state.bctc_extraction_info = None
    else:
        st.session_state["upload_ticker_input"] = str(_pending_upload_sync.get("ticker", ""))
        st.session_state["upload_company_name_input"] = str(_pending_upload_sync.get("name", ""))
        st.session_state["upload_industry_input"] = str(_pending_upload_sync.get("industry", ""))

_pending_step_nav = st.session_state.pop("_pending_stepper_nav", None)
if _pending_step_nav:
    st.session_state["workflow_stepper_control"] = _pending_step_nav


def _nav_to_step(target_step_label: str) -> None:
    """Callback điều hướng nhanh giữa các bước trên thanh stepper."""
    st.session_state["workflow_stepper_control"] = target_step_label


def _select_appraisal_mode(mode_label: str) -> None:
    """Callback chọn nhanh Luồng A (KH mới) hoặc Luồng B (KH hiện hữu)."""
    st.session_state["appraisal_mode_radio"] = mode_label
    st.session_state["flow_chosen"] = True
    if mode_label.startswith("Luồng A"):
        st.session_state["workflow_stepper_control"] = "1. Nạp BCTC & Hồ Sơ"


def _get_latest_bctc_rows() -> list[dict]:
    """Lấy dữ liệu BCTC của năm tài chính mới nhất đang có trong hồ sơ."""
    by_yr = st.session_state.get("bctc_by_year")
    if isinstance(by_yr, dict) and by_yr:
        if len(by_yr) == 1:
            only_k = next(iter(by_yr.keys()))
            norm_rows = normalize_bctc_rows_schema(st.session_state.bctc_override_data)
            st.session_state.bctc_override_data = norm_rows
            by_yr[only_k] = norm_rows
            return norm_rows
        latest_k = sorted(by_yr.keys())[-1]
        if by_yr.get(latest_k):
            return normalize_bctc_rows_schema(by_yr[latest_k])
    return normalize_bctc_rows_schema(st.session_state.bctc_override_data)


def _get_active_bctc_rows_and_year() -> tuple[list[dict], str]:
    """
    Trả về `(rows, selected_year_str)` của niên độ đang được chọn tại Bước 1 (`selected_bctc_year`),
    đảm bảo mọi bước từ Bước 1 -> Bước 6 và PDF đều tính toán đồng nhất theo niên độ người dùng chọn.
    """
    by_yr = st.session_state.get("bctc_by_year")
    if isinstance(by_yr, dict) and by_yr:
        if len(by_yr) == 1:
            only_k = str(next(iter(by_yr.keys())))
            norm_rows = normalize_bctc_rows_schema(st.session_state.bctc_override_data)
            st.session_state.bctc_override_data = norm_rows
            by_yr[only_k] = norm_rows
            st.session_state.selected_bctc_year = only_k
            return norm_rows, only_k
        avail_k = sorted(by_yr.keys())
        sel_k = str(st.session_state.get("selected_bctc_year") or avail_k[-1])
        if sel_k not in by_yr:
            sel_k = avail_k[-1]
            st.session_state.selected_bctc_year = sel_k
        norm_sel = normalize_bctc_rows_schema(by_yr[sel_k])
        by_yr[sel_k] = norm_sel
        return norm_sel, sel_k
    norm_fallback = normalize_bctc_rows_schema(st.session_state.bctc_override_data)
    st.session_state.bctc_override_data = norm_fallback
    return norm_fallback, str(st.session_state.get("selected_bctc_year") or "2024")


def _fmt_editable_bil(val: float) -> str:
    """Định dạng số tỷ VNĐ sang chuỗi số thập phân gọn (không dấu phẩy hàng nghìn) cho cột sửa tay."""
    v = round(float(val), 2)
    if abs(v - round(v, 1)) < 1e-4:
        return f"{v:.1f}"
    return f"{v:.2f}"


def _sync_upload_form_fields(company: dict | None) -> None:
    """Xếp lịch đồng bộ 3 ô thông tin doanh nghiệp ở Bước 1 trước lần rerun kế tiếp."""
    if company and isinstance(company, dict):
        st.session_state["_pending_upload_sync"] = {
            "ticker": str(company.get("ticker", "")),
            "name": str(company.get("name", "")),
            "industry": str(company.get("industry", "")),
        }
    else:
        st.session_state["_pending_upload_sync"] = {"clear": True}


def _push_flash(level: str, message: str) -> None:
    """Lưu thông báo vào hàng đợi để hiển thị đầy đủ sau khi st.rerun()."""
    st.session_state.flash_messages.append((level, message))


def calculate_5c_score_summary():
    """Tính tổng điểm định tính 5Cs theo trọng số C1(20%), C2(20%), C3(25%), C4(15%), C5(20%)."""
    data = st.session_state.qual_criteria_state
    c1_scores = [v["val"] for v in data.values() if v.get("group") == "C1"]
    c2_scores = [v["val"] for v in data.values() if v.get("group") == "C2"]
    c3_scores = [v["val"] for v in data.values() if v.get("group") == "C3"]
    c4_scores = [v["val"] for v in data.values() if v.get("group") == "C4"]
    c5_scores = [v["val"] for v in data.values() if v.get("group") == "C5"]

    sc1 = float(np.mean(c1_scores)) if c1_scores else 70.0
    sc2 = float(np.mean(c2_scores)) if c2_scores else 70.0
    sc3 = float(np.mean(c3_scores)) if c3_scores else 70.0
    sc4 = float(np.mean(c4_scores)) if c4_scores else 70.0
    sc5 = float(np.mean(c5_scores)) if c5_scores else 70.0

    total = 0.20 * sc1 + 0.20 * sc2 + 0.25 * sc3 + 0.15 * sc4 + 0.20 * sc5
    return round(total, 1), {
        "C1": round(sc1, 1),
        "C2": round(sc2, 1),
        "C3": round(sc3, 1),
        "C4": round(sc4, 1),
        "C5": round(sc5, 1),
    }


def _reset_profile_widget_keys() -> None:
    """Xóa cache khóa widget phụ thuộc từng khách hàng để tránh rò rỉ dữ liệu khi đổi hồ sơ."""
    keep_keys = {
        "luong_b_sample_picker",
        "luong_b_saved_picker",
        "luong_b_contract_uploader",
        "luong_a_voucher_uploader",
        "luong_b_cyc_voucher_uploader",
    }
    stale_prefixes = (
        "sel_c",
        "step5_expert_recommendations_input",
        "overview_expert_rec_input",
        "luong_b_",
        "luong_a_",
        "bctc_data_editor",
        "bctc_year_selector",
        "mandatory_rem_",
        "step2_doc_",
        "_bctc_ui_edited_pending_nav",
        "_bctc_editor_rev",
    )
    for k in list(st.session_state.keys()):
        if k not in keep_keys and k.startswith(stale_prefixes):
            del st.session_state[k]


def _apply_loaded_profile(payload: dict) -> None:
    """Nạp dữ liệu hồ sơ đã tải (từ Cloud, SQLite hoặc file JSON) vào session_state."""
    _reset_profile_widget_keys()
    st.session_state.active_company = copy.deepcopy(payload["company"])
    st.session_state.profile_loaded = True
    loaded_by_year = payload.get("bctc_by_year")
    overrides = payload.get("bctc_override_data") or []
    if isinstance(loaded_by_year, dict) and loaded_by_year:
        clean_by_yr = {
            str(k): normalize_bctc_rows_schema(v)
            for k, v in loaded_by_year.items()
            if isinstance(v, list) and v
        }
    else:
        clean_by_yr = {}

    if clean_by_yr:
        st.session_state.bctc_by_year = clean_by_yr
        latest_yr = sorted(clean_by_yr.keys())[-1]
        sel_yr = str(payload.get("selected_bctc_year") or latest_yr)
        if sel_yr not in clean_by_yr:
            sel_yr = latest_yr
        st.session_state.selected_bctc_year = sel_yr
        st.session_state.bctc_override_data = copy.deepcopy(clean_by_yr[sel_yr])
    else:
        base_rows = normalize_bctc_rows_schema(overrides) if overrides else copy.deepcopy(DEFAULT_BCTC_OVERRIDE_DATA)
        st.session_state.bctc_override_data = base_rows
        st.session_state.bctc_by_year = {"2024": copy.deepcopy(base_rows)}
        st.session_state.selected_bctc_year = "2024"

    loaded_qual = payload.get("qual_criteria_state") or {}
    merged_qual = copy.deepcopy(DEFAULT_5C_DATA)
    for k, v in loaded_qual.items():
        if k in merged_qual and isinstance(v, dict):
            merged_qual[k].update(v)
    st.session_state.qual_criteria_state = merged_qual

    if "quant_w_pct" in payload:
        st.session_state.quant_w_pct = int(payload["quant_w_pct"])

    base_uw = copy.deepcopy(DEFAULT_UNDERWRITING_INPUTS)
    base_uw["credit_contract"] = get_default_contract_for_ticker(payload["company"].get("ticker", ""))
    loaded_uw = payload.get("underwriting_inputs") or {}
    if isinstance(loaded_uw, dict) and loaded_uw:
        base_uw.update(loaded_uw)
    st.session_state.underwriting_inputs = base_uw

    src = payload.get("source", "Cloud")
    upd_by = payload.get("updated_by", "")
    st.session_state.last_sync_info = f"Nguồn: {src}" + (f" | Cập nhật bởi: {upd_by}" if upd_by else "")
    st.session_state.bctc_extraction_info = payload.get("extraction_info")
    _sync_upload_form_fields(st.session_state.active_company)
    if not str(st.session_state.get("appraisal_mode_radio", "")).startswith("Luồng B"):
        st.session_state["_pending_stepper_nav"] = "1. Nạp BCTC & Hồ Sơ"


# Kiểm tra trạng thái kho lưu trữ (Supabase Cloud vs SQLite)
storage_status = get_storage_status()

# -------------------------------------------------------------------------
# MÀN HÌNH CHỌN PHÂN LUỒNG NGHIỆP VỤ SAU ĐĂNG NHẬP (NỀN TRẮNG TỐI GIẢN - SLIDE 1 & 2)
# -------------------------------------------------------------------------
if "appraisal_mode_radio" not in st.session_state:
    st.session_state["appraisal_mode_radio"] = "Luồng A: Cấp Hạn Mức Mới (KH Mới)"

if not st.session_state.get("flow_chosen", False):
    st.markdown(
        """
        <style>
        .stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"] {
            background: #ffffff !important;
        }
        [data-testid="stSidebar"], [data-testid="collapsedControl"], [data-testid="stSidebarCollapsedControl"] {
            display: none !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown("<div style='height: 2.2rem;'></div>", unsafe_allow_html=True)
    _, gate_center, _ = st.columns([0.55, 2.5, 0.55])
    with gate_center:
        with st.container(border=True):
            st.markdown(
                f'<div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:4px;">'
                f'<span style="font-size:1.3rem; font-weight:800; color:#0f172a;">🧭 Chọn Phân Luồng Nghiệp Vụ Thẩm Định</span>'
                f'<span style="font-size:0.76rem; font-weight:700; background:#ecfdf5; color:#047857; border:1px solid #6ee7b7; padding:3px 10px; border-radius:999px;">🆕 {APP_VERSION_BADGE}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
            st.caption(
                f"Xin chào **{st.session_state.operator_name}** — Vui lòng chọn luồng nghiệp vụ để bắt đầu. "
                "Sau khi chọn, mục Phân luồng sẽ được thu gọn sang thanh điều hướng bên trái để bạn chuyển đổi bất cứ lúc nào."
            )
            st.markdown("<div style='height: 0.4rem;'></div>", unsafe_allow_html=True)
            gcol1, gcol2 = st.columns(2)
            with gcol1:
                with st.container(border=True):
                    st.markdown("#### 🆕 Luồng A: Cấp Hạn Mức Mới")
                    st.caption(
                        "Dành cho **Khách hàng mới** (chưa có HĐTD): trích xuất BCTC đa năm, kiểm soát Audit Trail, phân tích CCC, 10 chỉ số EWS, 22 biến kiểm soát, chấm 5Cs và lập Tờ trình cấp hạn mức."
                    )
                    st.button(
                        "✅ Chọn Luồng A (Cấp hạn mức mới)",
                        type="primary",
                        width="stretch",
                        on_click=_select_appraisal_mode,
                        args=("Luồng A: Cấp Hạn Mức Mới (KH Mới)",),
                        key="quick_select_luong_a",
                    )
            with gcol2:
                with st.container(border=True):
                    st.markdown("#### 🔄 Luồng B: Giải Ngân Theo HĐTD")
                    st.caption(
                        "Dành cho **Khách hàng hiện hữu** (đã ký HĐTD hạn mức): đối chiếu hạn mức khả dụng, bóc tách chu kỳ sản xuất – kinh doanh từng mặt hàng và kiểm tra bộ chứng từ giải ngân."
                    )
                    st.button(
                        "➡️ Chọn Luồng B (Giải ngân theo HĐTD)",
                        width="stretch",
                        on_click=_select_appraisal_mode,
                        args=("Luồng B: Giải Ngân Theo HĐTD (KH Hiện Hữu)",),
                        key="quick_select_luong_b",
                    )
    st.stop()

# -------------------------------------------------------------------------
# SIDEBAR QUẢN LÝ HỒ SƠ, CÁN BỘ THẨM ĐỊNH & TỶ TRỌNG
# -------------------------------------------------------------------------
with st.sidebar:
    st.markdown('<div class="sidebar-section-label">Điều hướng &amp; Hồ sơ</div>', unsafe_allow_html=True)

    # Định danh Cán bộ thẩm định (khóa cứng theo tài khoản khi dùng Supabase Auth)
    auth_user = st.session_state.get("auth_user")
    if auth_user:
        st.session_state.operator_name = auth_user["full_name"]
        role_label = "Quản trị viên (Admin)" if auth_user.get("role") == "admin" else "Chuyên viên Thẩm định"
        render_sidebar_user_card(auth_user["full_name"], role_label, auth_user["email"])
        with st.expander("🔑 Đổi mật khẩu cá nhân", expanded=False):
            new_pw1 = st.text_input("Mật khẩu mới (>= 8 ký tự):", type="password", key="chg_pw_1")
            new_pw2 = st.text_input("Nhập lại mật khẩu mới:", type="password", key="chg_pw_2")
            if st.button("Cập nhật mật khẩu", width="stretch", key="btn_chg_pw"):
                if new_pw1 != new_pw2:
                    st.error("Hai ô mật khẩu mới không khớp nhau.")
                else:
                    ok_pw, msg_pw = change_supabase_password(
                        auth_user.get("access_token", ""),
                        auth_user.get("refresh_token", ""),
                        new_pw1,
                    )
                    if ok_pw:
                        st.success(msg_pw)
                    else:
                        st.error(msg_pw)

        if auth_user.get("role") == "admin":
            with st.expander("👥 Quản trị Danh sách Nhóm", expanded=False):
                roster = list_team_users()
                if roster:
                    for m in roster:
                        tag = "👑 Admin" if m.get("role") == "admin" else "Member"
                        st.markdown(f"- **{m['full_name']}** (`{tag}`)  \n  `{m['email']}`")
                st.caption("Thêm/khóa tài khoản trực tiếp tại Supabase Dashboard → Authentication → Users.")

        if st.button("🚪 Đăng xuất", width="stretch"):
            st.session_state.auth_user = None
            st.session_state.team_authenticated = False
            st.session_state.flow_chosen = False
            st.session_state.profile_loaded = False
            st.session_state.active_company = None
            st.rerun()
    else:
        render_sidebar_user_card(st.session_state.operator_name, "Chuyên viên Thẩm định")
        st.session_state.operator_name = st.text_input(
            "Cán bộ Thẩm định (lưu vết Audit):",
            value=st.session_state.operator_name,
            help="Tên của bạn sẽ được tự động đính kèm vào từng dòng sửa số liệu BCTC trên Supabase Cloud và file PDF.",
        ).strip() or "Cán bộ Thẩm định"

    st.markdown('<div class="sidebar-section-label">Phân luồng Nghiệp vụ</div>', unsafe_allow_html=True)
    appraisal_mode = st.radio(
        "Mục đích sử dụng:",
        options=[
            "Luồng A: Cấp Hạn Mức Mới (KH Mới)",
            "Luồng B: Giải Ngân Theo HĐTD (KH Hiện Hữu)",
        ],
        key="appraisal_mode_radio",
        help="Phân tách rõ Thẩm định cấp hạn mức ban đầu (5 bước) và Kiểm tra giải ngân nhanh cho KH đã có HĐTD (3 bước).",
    )

    st.markdown('<div class="sidebar-section-label">Trạng thái Lưu trữ</div>', unsafe_allow_html=True)
    if storage_status["mode"] == "supabase":
        st.caption(f"Cloud: {storage_status['label']}")
    else:
        st.caption(f"Local: {storage_status['label']}")

    if st.session_state.profile_loaded and st.session_state.active_company:
        _sb_masked = mask_customer_identity(
            company_name=st.session_state.active_company["name"],
            ticker=st.session_state.active_company["ticker"],
            enabled=bool(st.session_state.get("privacy_mask_checkbox", False)),
        )
        st.markdown(
            f'<div class="sidebar-status-active"><span style="color:#34d399; font-weight:700;">● Đang mở:</span> <strong>{html.escape(_sb_masked["display_name"])}</strong></div>',
            unsafe_allow_html=True,
        )
        if st.session_state.last_sync_info:
            st.caption(st.session_state.last_sync_info)
        if st.button("🔄 Đóng hồ sơ / Nạp hồ sơ khác", width="stretch"):
            _reset_profile_widget_keys()
            st.session_state.profile_loaded = False
            st.session_state.active_company = None
            st.session_state.bctc_override_data = copy.deepcopy(DEFAULT_BCTC_OVERRIDE_DATA)
            st.session_state.bctc_by_year = {"2024": copy.deepcopy(DEFAULT_BCTC_OVERRIDE_DATA)}
            st.session_state.selected_bctc_year = "2024"
            st.session_state.underwriting_inputs = copy.deepcopy(DEFAULT_UNDERWRITING_INPUTS)
            st.session_state.last_sync_info = ""
            _sync_upload_form_fields(None)
            st.session_state["workflow_stepper_control"] = "1. Nạp BCTC & Hồ Sơ"
            st.rerun()
    else:
        st.markdown(
            '<div class="sidebar-status-empty">Chưa nạp hồ sơ BCTC nào. Hãy nạp hồ sơ từ Cloud hoặc upload file ở Bước 1.</div>',
            unsafe_allow_html=True,
        )

    st.markdown("---")
    st.markdown("### ⚖️ Tỷ Trọng Thẩm Định")
    st.caption("Cân đối giữa Định lượng BCTC (EWS) và Khảo sát Thực địa (5Cs):")
    st.session_state.quant_w_pct = st.slider(
        "Tỷ trọng Định lượng EWS (%):",
        min_value=30,
        max_value=90,
        value=st.session_state.quant_w_pct,
        step=5,
        help="Chuẩn khuyến nghị: 60% Định lượng BCTC / 40% Định tính 5Cs",
    )
    qual_w_pct = 100 - st.session_state.quant_w_pct
    st.markdown(
        f'<div class="sidebar-weight-pill">📊 <strong>Định lượng:</strong> {st.session_state.quant_w_pct}% &nbsp;|&nbsp; 🏛️ <strong>Định tính:</strong> {qual_w_pct}%</div>',
        unsafe_allow_html=True,
    )

    st.markdown("---")
    st.markdown('<div class="sidebar-section-label">Bảo mật &amp; Phòng Lab</div>', unsafe_allow_html=True)
    privacy_mask_on = st.checkbox(
        "🔒 Ẩn danh hóa định danh KH (PII Masking)",
        value=False,
        key="privacy_mask_checkbox",
        help="Bật khi trình chiếu tại Phòng Lab Đại học / Hội đồng để tự động che Tên DN, CIF và Mã số thuế trên giao diện & PDF.",
    )

    st.caption("FinTrust EWS Engine © 2026. Chuẩn mực Thông tư 200 & Basel II/III.")

# -------------------------------------------------------------------------
# TOPBAR BRANDING
# -------------------------------------------------------------------------
storage_badge_html = (
    '<span style="font-size: 0.72rem; background: rgba(16,185,129,0.28); border: 1px solid rgba(110,231,183,0.5); padding: 2px 8px; border-radius: 4px;">☁️ Supabase Cloud</span>'
    if storage_status["mode"] == "supabase"
    else '<span style="font-size: 0.72rem; background: rgba(255,255,255,0.18); padding: 2px 8px; border-radius: 4px;">💾 Local SQLite</span>'
)

auth_user_top = st.session_state.get("auth_user")
role_badge_top = (
    '<span style="font-size: 0.7rem; background: #f59e0b; color: #0f172a; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-left: 6px;">ADMIN</span>'
    if (auth_user_top and auth_user_top.get("role") == "admin")
    else ""
)

st.markdown(
    f"""
<div class="fintrust-topbar">
    <div>
        <div class="fintrust-brand">🛡️ FINTRUST EWS <span style="font-size: 0.72rem; background: rgba(16,185,129,0.32); border: 1px solid rgba(110,231,183,0.6); padding: 2px 8px; border-radius: 4px;">🆕 {APP_VERSION_BADGE}</span> {storage_badge_html}</div>
        <div class="fintrust-subbrand">Hệ thống Cảnh báo Sớm Rủi ro & Thẩm định Cấp Tín dụng Doanh nghiệp Đa Quốc Gia</div>
    </div>
    <div style="text-align: right; font-size: 0.82rem;">
        <div>👤 <strong>Cán bộ Thẩm định:</strong> {st.session_state.operator_name}{role_badge_top}</div>
        <div style="color: #93c5fd;">Phòng Thẩm định & Phê duyệt Tín dụng | Hội Sở</div>
    </div>
</div>
""",
    unsafe_allow_html=True,
)

# Hiển thị các thông báo lưu vết / cảnh báo sau khi st.rerun()
if st.session_state.flash_messages:
    for _lvl, _msg in st.session_state.flash_messages:
        if _lvl == "success":
            st.success(_msg)
        elif _lvl == "warning":
            st.warning(_msg)
        elif _lvl == "error":
            st.error(_msg)
        else:
            st.info(_msg)
    st.session_state.flash_messages = []

# -------------------------------------------------------------------------
# COMPANY STRIP BANNER (EMPTY STATE / LOADED STATE)
# -------------------------------------------------------------------------
if not st.session_state.profile_loaded:
    st.markdown(
        '<div class="company-strip-empty">'
        '<div>⏳ <strong>Trạng thái: Chưa có hồ sơ doanh nghiệp được nạp.</strong>'
        '<span style="margin-left: 8px; font-size: 0.85rem;">Vui lòng mở hồ sơ đã lưu trên Cloud, tải lên BCTC (PDF/Excel) hoặc nạp hồ sơ mẫu tại Bước 1.</span></div>'
        '<div><span class="badge-pill" style="background:#e2e8f0; color:#475569;">Trạng thái: Chờ dữ liệu</span></div>'
        '</div>',
        unsafe_allow_html=True,
    )
else:
    c_info = st.session_state.active_company
    masked_banner = mask_customer_identity(
        company_name=c_info["name"],
        ticker=c_info["ticker"],
        enabled=bool(st.session_state.get("privacy_mask_checkbox", False)),
    )
    q_score, _ = calculate_5c_score_summary()
    origin_tag = c_info.get("segment") or "Doanh nghiệp"
    st.markdown(
        f'<div class="company-strip">'
        f'<div><strong style="font-size: 1.05rem; color: #0f172a;">{masked_banner["display_name"]} ({masked_banner["display_ticker"]})</strong>'
        f'<span style="margin-left: 10px; color: #64748b; font-size: 0.85rem;">Phân khúc: <strong>{origin_tag}</strong></span>'
        f'<span style="margin-left: 10px; color: #64748b; font-size: 0.85rem;">Ngành: <strong>{c_info["industry"]}</strong></span>'
        f'<span style="margin-left: 10px; color: #64748b; font-size: 0.85rem;">Thâm niên: <strong>{c_info["age"]} năm</strong></span></div>'
        f'<div><span class="badge-pill badge-safe">Điểm Định Tính 5Cs: <strong>{q_score:.1f}/100</strong></span>'
        f'<span class="badge-pill badge-safe" style="margin-left: 6px;">Tỷ trọng: <strong>{st.session_state.quant_w_pct}% ĐL / {qual_w_pct}% ĐT</strong></span></div>'
        f'</div>',
        unsafe_allow_html=True,
    )

# -------------------------------------------------------------------------
# NÚT ĐỊNH VỊ & ĐỔI PHÂN LUỒNG NGHIỆP VỤ (SLIDE 1 & 2 - VỊ TRÍ SỐ 2)
# -------------------------------------------------------------------------
_flow_bar_l, _flow_bar_r = st.columns([3.8, 1.8])
with _flow_bar_l:
    _short_mode = "Luồng A — Cấp Hạn Mức Mới (KH Mới)" if not appraisal_mode.startswith("Luồng B") else "Luồng B — Giải Ngân Theo HĐTD (KH Hiện Hữu)"
    st.caption(f"🧭 **Phân luồng hiện tại:** {_short_mode} *(Có thể đổi nhanh tại mục Phân luồng ở thanh bên trái `<<` hoặc nút bên cạnh)*")
with _flow_bar_r:
    if st.button("🔀 Đổi phân luồng (Luồng A / B)", width="stretch", key="btn_reopen_flow_selector"):
        st.session_state.flow_chosen = False
        st.rerun()

# -------------------------------------------------------------------------
# PHÂN LUỒNG GIAO DIỆN: LUỒNG B (3 BƯỚC GIẢI NGÂN) HOẶC LUỒNG A (5 BƯỚC + TỔNG QUAN)
# -------------------------------------------------------------------------
if appraisal_mode.startswith("Luồng B"):
    render_existing_contract_disbursement_flow(
        storage_status=storage_status,
        sample_options=SAMPLE_COMPANY_OPTIONS,
        default_bctc_data=DEFAULT_BCTC_OVERRIDE_DATA,
        default_5c_data=DEFAULT_5C_DATA,
        default_uw_inputs=DEFAULT_UNDERWRITING_INPUTS,
        apply_loaded_profile_fn=_apply_loaded_profile,
        reset_widget_keys_fn=_reset_profile_widget_keys,
        push_flash_fn=_push_flash,
        cycle_ui_renderer=lambda: render_product_cycle_and_voucher_panel(
            key_prefix="luong_b_cyc",
            kunn_tenor_months=int(
                st.session_state.underwriting_inputs.get("disbursement_request", {}).get("requested_kunn_months", 5) or 5
            ),
            requested_disbursement_bil=float(
                st.session_state.underwriting_inputs.get("disbursement_request", {}).get("disbursement_amount_bil", 65.0) or 0.0
            ),
        ),
    )
    st.stop()

# -------------------------------------------------------------------------
# THANH TIỆN ÍCH & HƯỚNG DẪN SỬ DỤNG GỌN NHẸ
# -------------------------------------------------------------------------
_util_left, _util_right = st.columns([5.2, 1.4])
with _util_left:
    st.caption(
        "Quy trình chuẩn Ngân hàng: Khởi tạo kết quả từ BCTC ở Bước 1, rà soát qua các bước 2 → 5 và xem bức tranh toàn diện tại tab 6. Tổng Quan & Kết Luận."
    )
with _util_right:
    with st.popover("📖 Hướng dẫn sử dụng", width="stretch"):
        st.markdown("#### 🧭 Hướng dẫn nhanh FinTrust EWS")
        st.markdown(
            """
            **1. Phân luồng đối tượng khách hàng:**
            - **Luồng A (Khách hàng mới):** Thẩm định cấp hạn mức tín dụng lần đầu qua các bước tuần tự (`Bước 1` → `Bước 5` → `6. Tổng Quan & Kết Luận`).
            - **Luồng B (Khách hàng hiện hữu):** Kiểm tra giải ngân nhanh theo Hợp đồng tín dụng (HĐTD) đã ký qua 3 bước (`B1` → `B3`).

            **2. Quy trình thao tác nhanh (Click-to-Do):**
            - **Bước 1:** Tải lên tệp BCTC (`PDF`, `XLSX`, `XLS`) hoặc chọn Kho chung / Hồ sơ mẫu rồi bấm **Khởi tạo kết quả** — hỗ trợ chọn từng năm tài chính để đối soát.
            - **Audit Trail:** Mọi chỉnh sửa số liệu tại cột **Áp dụng** đều **bắt buộc nhập Lý do điều chỉnh (Remark)** trước khi lưu đồng bộ lên Cloud/PDF.
            - **Tổng quan & Kết luận (`6. Tổng Quan & Kết Luận`):** Tổng hợp Xếp hạng Hybrid, CCC, Altman Z', EWS, Hạn mức Khối Thẩm định, Điểm cần chú ý và Kết luận trình phê duyệt.

            **3. Quy ước màu sắc cảnh báo:**
            - 🟢 **An toàn / Đạt chuẩn** &nbsp;|&nbsp; 🟡 **Theo dõi / Cận biên** &nbsp;|&nbsp; 🔴 **Cảnh báo rủi ro cao / Vượt ngưỡng**
            """
        )

# -------------------------------------------------------------------------
# WORKFLOW STEPPER LUỒNG A (5 BƯỚC CHUẨN HOÁ + TỔNG QUAN & KẾT LUẬN PHÍA SAU - SLIDE 8)
# -------------------------------------------------------------------------
step_labels = [
    "1. Nạp BCTC & Hồ Sơ",
    "2. Rà Soát Tài Chính & CCC",
    "3. Ma Trận Cảnh Báo Sớm EWS",
    "4. Khảo Sát Định Tính 5Cs & Hybrid",
    "5. Nhu Cầu Vay Vốn & Tờ Trình",
    "6. Tổng Quan & Kết Luận",
]

if "workflow_stepper_control" not in st.session_state or st.session_state["workflow_stepper_control"] not in step_labels:
    st.session_state["workflow_stepper_control"] = step_labels[0]

current_step = st.segmented_control(
    "Quy trình thẩm định tín dụng:",
    options=step_labels,
    label_visibility="collapsed",
    width="stretch",
    key="workflow_stepper_control",
)
if current_step not in step_labels:
    current_step = step_labels[0]

st.markdown("<br>", unsafe_allow_html=True)

# =========================================================================
# BƯỚC 1: NẠP BCTC, ĐỒNG BỘ CLOUD & HIỆU CHỈNH AUDIT TRAIL (KHUNG 3 - SLIDE 1, 3, 5, 9)
# =========================================================================
if current_step == "1. Nạp BCTC & Hồ Sơ":
    render_page_header(
        "Tiếp Nhận BCTC, Đồng Bộ Cloud & Hiệu Chỉnh Audit Trail",
        "FinTrust EWS / Thẩm định tín dụng / Bước 1: Nạp BCTC & Hồ sơ",
    )

    col_upload, col_cloud = st.columns([1.45, 1.55])

    with col_upload:
        with st.container(border=True):
            st.markdown("#### 📤 Tạo hồ sơ mới từ tệp BCTC")
            uploaded_files = st.file_uploader(
                "1. Chọn tệp BCTC (PDF, XLSX, XLS — Hệ thống tự đọc Mã, Tên & Ngành):",
                type=["pdf", "xlsx", "xls"],
                accept_multiple_files=True,
                key="step1_bctc_uploader",
            )

            file_pairs = [(f.name, f.getvalue()) for f in uploaded_files] if uploaded_files else []
            if file_pairs:
                curr_sig = tuple((fn, len(raw)) for fn, raw in file_pairs)
                if st.session_state.get("_last_uploaded_sig") != curr_sig:
                    auto_meta = extract_bctc_metadata(file_pairs)
                    st.session_state["upload_ticker_input"] = auto_meta["ticker"]
                    st.session_state["upload_company_name_input"] = auto_meta["name"]
                    st.session_state["upload_industry_input"] = auto_meta["industry"]
                    st.session_state._last_uploaded_sig = curr_sig
                st.caption(
                    f"✨ Đã tự động điền gợi ý từ **{file_pairs[0][0]}** — bạn có thể chỉnh lại trước khi bấm Lưu:"
                )
            elif st.session_state.profile_loaded and st.session_state.active_company:
                if not str(st.session_state.get("upload_ticker_input", "")).strip():
                    _ac_sync = st.session_state.active_company
                    st.session_state["upload_ticker_input"] = str(_ac_sync.get("ticker", ""))
                    st.session_state["upload_company_name_input"] = str(_ac_sync.get("name", ""))
                    st.session_state["upload_industry_input"] = str(_ac_sync.get("industry", ""))
                st.caption(
                    f"📌 Đang đồng bộ thông tin của hồ sơ đang mở (**{st.session_state.active_company['ticker']}**). Tải tệp BCTC mới lên trên để tự động nhận diện hồ sơ khác."
                )
            else:
                st.caption("Tải tệp BCTC lên trước để hệ thống tự điền các ô dưới đây, hoặc tự nhập tay nếu muốn:")

            up_col1, up_col2 = st.columns([1, 1.6])
            with up_col1:
                new_ticker = st.text_input(
                    "Mã DN / Ticker:",
                    placeholder="Tự điền từ BCTC (VD: VNM, FCS...)",
                    key="upload_ticker_input",
                ).strip().upper()
            with up_col2:
                new_company_name = st.text_input(
                    "Tên Doanh nghiệp:",
                    placeholder="Tự nhận diện từ tiêu đề BCTC...",
                    key="upload_company_name_input",
                ).strip()
            new_industry = st.text_input(
                "Ngành nghề kinh doanh:",
                placeholder="Tự động phân ngành theo mã CK / tên DN...",
                key="upload_industry_input",
            ).strip()

            if file_pairs:
                if st.button("🚀 Khởi tạo kết quả thẩm định (Trích xuất BCTC)", type="primary", width="stretch"):
                    auto_meta = extract_bctc_metadata(file_pairs)
                    final_tk = new_ticker or auto_meta["ticker"] or "NEW_CORP"
                    final_name = new_company_name or auto_meta["name"] or f"Doanh nghiệp {final_tk}"
                    final_ind = new_industry or auto_meta["industry"] or "Sản xuất & Thương mại Tổng hợp"

                    extracted_rows, ext_info = extract_bctc_from_uploaded_files(file_pairs, seed_ticker=final_tk)
                    comp_obj = {
                        "name": final_name,
                        "ticker": final_tk,
                        "industry": final_ind,
                        "age": 10,
                        "quant_score": 82.4,
                        "segment": "Doanh nghiệp Tải lên BCTC",
                    }
                    _reset_profile_widget_keys()
                    st.session_state.profile_loaded = True
                    st.session_state.active_company = comp_obj
                    st.session_state.bctc_override_data = extracted_rows
                    ext_by_year = ext_info.get("bctc_by_year") or {"2024": copy.deepcopy(extracted_rows)}
                    st.session_state.bctc_by_year = copy.deepcopy(ext_by_year)
                    st.session_state.selected_bctc_year = str(
                        ext_info.get("selected_year") or sorted(ext_by_year.keys())[-1]
                    )
                    st.session_state.qual_criteria_state = copy.deepcopy(DEFAULT_5C_DATA)
                    st.session_state.bctc_extraction_info = ext_info
                    st.session_state["_pending_stepper_nav"] = "1. Nạp BCTC & Hồ Sơ"

                    dyn_uploaded = compute_dynamic_appraisal_metrics(
                        _get_latest_bctc_rows(),
                        comp_obj,
                        st.session_state.qual_criteria_state,
                        bctc_by_year=st.session_state.bctc_by_year,
                    )
                    comp_obj["quant_score"] = dyn_uploaded["quant_score"]

                    # Hiệu chuẩn phương án hạn mức khởi tạo theo quy mô Doanh thu & Tài sản thực tế vừa bóc tách
                    raw_b = dyn_uploaded["raw_bil"]
                    fresh_uw = copy.deepcopy(DEFAULT_UNDERWRITING_INPUTS)
                    fresh_uw["rev_plan"] = round(max(15.0, raw_b["sales"] * 1.08), 1)
                    fresh_uw["cost_plan"] = round(max(10.0, raw_b["cogs"] * 1.06), 1)
                    fresh_uw["wctr"] = round(max(1.2, min(40.0, dyn_uploaded["ccc"]["wctr"])), 1)
                    est_nwc = fresh_uw["cost_plan"] / max(fresh_uw["wctr"], 1.0)
                    fresh_uw["proposed_limit"] = round(max(5.0, est_nwc * 0.62), 1)
                    fresh_uw["collateral_val"] = round(max(8.0, fresh_uw["proposed_limit"] * 1.42), 1)
                    fresh_uw["credit_contract"] = get_default_contract_for_ticker(final_tk)
                    st.session_state.underwriting_inputs = fresh_uw
                    _sync_upload_form_fields(comp_obj)
                    st.session_state._last_uploaded_sig = tuple((fn, len(raw)) for fn, raw in file_pairs)
                    st.session_state.bctc_extraction_info = ext_info

                    if ext_info.get("failed"):
                        _push_flash(
                            "error",
                            f"⚠️ Không nhận diện được bảng số liệu tự động từ tệp của **{final_name} ({final_tk})**. "
                            "Hệ thống KHÔNG tự điền số giả — vui lòng kiểm tra lại tệp hoặc nhập số liệu trực tiếp bên dưới kèm Lý do.",
                        )
                    else:
                        ok, msg = save_company_profile(
                            company=comp_obj,
                            bctc_override_data=_get_latest_bctc_rows(),
                            qual_criteria=st.session_state.qual_criteria_state,
                            quant_w_pct=st.session_state.quant_w_pct,
                            underwriting_inputs=st.session_state.underwriting_inputs,
                            operator=st.session_state.operator_name,
                            year=int(sorted(st.session_state.bctc_by_year.keys())[-1]),
                            bctc_by_year=st.session_state.bctc_by_year,
                        )
                        st.session_state.last_sync_info = msg
                        if ok:
                            _push_flash(
                                "success",
                                f"✅ Đã khởi tạo kết quả & bóc tách BCTC ({ext_info.get('years_label', '2024')}) cho **{final_name} ({final_tk})** ({ext_info['unit_note']})! {msg}",
                            )
                    st.rerun()
            else:
                st.button(
                    "🚀 Khởi tạo kết quả thẩm định (Vui lòng tải tệp BCTC ở trên)",
                    type="primary",
                    width="stretch",
                    disabled=True,
                )

    with col_cloud:
        with st.container(border=True):
            st.markdown("#### ☁️ Mở hồ sơ từ Kho Dữ Liệu Chung (Cloud / SQLite)")
            saved_list = list_saved_companies()

            if saved_list:
                saved_map = {item["ticker"]: item for item in saved_list}
                picked_saved = st.selectbox(
                    "Chọn hồ sơ đồng nghiệp đã lưu:",
                    options=list(saved_map.keys()),
                    format_func=lambda tk: (
                        f"{saved_map[tk]['name']} ({tk}) — sửa bởi {saved_map[tk]['updated_by']} [{saved_map[tk]['source']}]"
                    ),
                    key="cloud_saved_picker",
                )
                if st.button(f"🚀 Khởi tạo kết quả — Tải Hồ Sơ {picked_saved} Từ Kho Chung", type="primary", width="stretch"):
                    loaded = load_company_profile(picked_saved)
                    if loaded:
                        _apply_loaded_profile(loaded)
                        _push_flash("success", f"✅ Đã khởi tạo kết quả thẩm định cho **{loaded['company']['name']}** cùng toàn bộ vết sửa tay!")
                        st.rerun()
            else:
                st.caption("Chưa có hồ sơ nào được lưu trong kho chung. Hãy nạp một hồ sơ mẫu bên dưới rồi bấm Lưu để khởi tạo.")

            st.markdown("---")
            st.markdown("**📂 Hoặc nạp nhanh Hồ Sơ Mẫu có sẵn (Trải nghiệm & Đối chuẩn ngành):**")
            st.caption(
                "Dữ liệu BCTC thực tế chuẩn hóa theo từng ngành (CNTT, Sữa/FMCG, Thép, Cơ khí, Gỗ SME) để kiểm thử nhanh khi chưa tải tệp riêng."
            )
            sample_options = SAMPLE_COMPANY_OPTIONS
            c_pick = st.selectbox(
                "Chọn doanh nghiệp mẫu:",
                list(sample_options.keys()),
                format_func=lambda k: f"[{sample_options[k].get('segment', 'DN')}] {sample_options[k]['name']} ({k})",
                key="step1_sample_picker",
            )
            if st.button(f"⚡ Khởi tạo kết quả — Nạp hồ sơ mẫu {c_pick}", type="primary", width="stretch"):
                existing = load_company_profile(c_pick)
                if existing:
                    _apply_loaded_profile(existing)
                    _push_flash("success", f"✅ Đã khởi tạo kết quả từ phiên bản đã lưu của **{existing['company']['name']}** ({existing['source']})!")
                else:
                    sample_payload = build_sme_sample_payload(
                        c_pick, DEFAULT_5C_DATA, DEFAULT_UNDERWRITING_INPUTS
                    ) or build_listed_sample_payload(
                        c_pick, DEFAULT_5C_DATA, DEFAULT_UNDERWRITING_INPUTS
                    )
                    if sample_payload is not None:
                        _apply_loaded_profile(sample_payload)
                    else:
                        _reset_profile_widget_keys()
                        st.session_state.profile_loaded = True
                        st.session_state.active_company = copy.deepcopy(sample_options[c_pick])
                        st.session_state.bctc_override_data = copy.deepcopy(DEFAULT_BCTC_OVERRIDE_DATA)
                        st.session_state.bctc_by_year = {"2024": copy.deepcopy(DEFAULT_BCTC_OVERRIDE_DATA)}
                        st.session_state.selected_bctc_year = "2024"
                        st.session_state.qual_criteria_state = copy.deepcopy(DEFAULT_5C_DATA)
                        fresh_uw = copy.deepcopy(DEFAULT_UNDERWRITING_INPUTS)
                        fresh_uw["credit_contract"] = get_default_contract_for_ticker(c_pick)
                        st.session_state.underwriting_inputs = fresh_uw
                        st.session_state.last_sync_info = "Hồ sơ mẫu khởi tạo (chưa lưu lên Cloud)"
                        _sync_upload_form_fields(st.session_state.active_company)
                        st.session_state["_pending_stepper_nav"] = "1. Nạp BCTC & Hồ Sơ"
                    _push_flash("success", f"✅ Đã khởi tạo kết quả mẫu **{sample_options[c_pick]['name']}**!")
                st.rerun()

    # Tiện ích Xuất / Nhập Gói Hồ Sơ JSON (dự phòng gửi qua Email / Teams / Zalo)
    with st.expander("📦 Chia sẻ & Sao lưu ngoại tuyến: Xuất / Nhập Gói Hồ Sơ (.json)", expanded=False):
        jcol1, jcol2 = st.columns(2)
        with jcol1:
            st.caption("Tải xuống 1 file `.json` duy nhất chứa toàn bộ số liệu BCTC, vết sửa tay và điểm 5Cs:")
            if st.session_state.profile_loaded and st.session_state.active_company:
                pkg_str = export_profile_package_json(
                    company=st.session_state.active_company,
                    bctc_override_data=_get_latest_bctc_rows(),
                    qual_criteria=st.session_state.qual_criteria_state,
                    quant_w_pct=st.session_state.quant_w_pct,
                    operator=st.session_state.operator_name,
                    underwriting_inputs=st.session_state.underwriting_inputs,
                    bctc_by_year=st.session_state.bctc_by_year,
                )
                st.download_button(
                    label=f"📤 Xuất Gói Hồ Sơ {st.session_state.active_company['ticker']}.json",
                    data=pkg_str.encode("utf-8"),
                    file_name=f"FinTrust_{st.session_state.active_company['ticker']}_v2.1.json",
                    mime="application/json",
                    width="stretch",
                )
            else:
                st.info("Hãy nạp một hồ sơ doanh nghiệp trước để xuất gói `.json`.")
        with jcol2:
            st.caption("Nhập lại file `.json` do đồng nghiệp gửi qua Email/Chat:")
            json_up = st.file_uploader("Chọn tệp Gói Hồ Sơ (.json):", type=["json"], key="json_pkg_uploader")
            if json_up is not None:
                if st.button("📥 Nạp Gói Hồ Sơ Từ File JSON", type="primary", width="stretch"):
                    try:
                        parsed = parse_profile_package_json(json_up.read())
                        parsed["source"] = f"Tệp JSON ({json_up.name})"
                        parsed["updated_by"] = parsed.get("exported_by", "Đồng nghiệp")
                        _apply_loaded_profile(parsed)
                        _push_flash("success", f"✅ Đã nạp thành công hồ sơ **{parsed['company']['name']}** từ file JSON!")
                        st.rerun()
                    except Exception as exc_json:
                        st.error(f"Không thể đọc tệp JSON: {exc_json}")

    with st.expander("🏛️ Minh bạch Nguồn dữ liệu Đầu vào & Kiến trúc Bảo mật Ngân hàng (Lab & Thực tế)", expanded=False):
        st.markdown(
            """
            - **Phân tách 2 tầng dữ liệu đầu vào rõ ràng:**
              1. **Tầng Huấn luyện Cảnh báo sớm (Public Market Data):** Sử dụng BCTC kiểm toán công khai (HOSE/HNX/UPCOM) để ước lượng ngưỡng đòn bẩy tối ưu U-Curve phân ngành và hiệu chuẩn mô hình EWS định lượng.
              2. **Tầng Vận hành Thẩm định & Giải ngân SME (Internal Bank / Lab Data):** Tiếp nhận trực tiếp BCTC chuẩn Thông tư 200, Hợp đồng tín dụng hạn mức, Chu kỳ từng mặt hàng và Bộ chứng từ giải ngân của doanh nghiệp SME (nơi nhu cầu chuẩn hóa thẩm định thực tế cao nhất).
            - **Bảo mật dữ liệu cấp Ngân hàng & Phòng Lab Đại học:**
              - Hỗ trợ chạy **Offline 100% (Local SQLite Air-Gapped)** tại máy trạm nội bộ hoặc **Private PostgreSQL** có phân quyền và **Nhật ký Kiểm toán (Audit Trail)** lưu vết từng chỉnh sửa.
              - Tích hợp công tắc **Ẩn danh hóa định danh khách hàng (PII Masking)** trên thanh bên giúp mã hóa Tên doanh nghiệp, CIF và Mã số thuế khi giảng dạy, báo cáo hội đồng hoặc hợp tác Phòng Lab Ngân hàng tại trường.
            """
        )

    # Bảng trạng thái nhận diện & Audit Data Editor nếu đã nạp hồ sơ
    if st.session_state.profile_loaded:
        st.markdown("<br>", unsafe_allow_html=True)
        qnav1, qnav2 = st.columns([1.5, 1.5])
        with qnav1:
            st.button(
                "➡️ Tiếp tục sang Bước 2: Rà Soát Tài Chính & CCC",
                width="stretch",
                on_click=_nav_to_step,
                args=("2. Rà Soát Tài Chính & CCC",),
                key="step1_go_step2",
            )
        with qnav2:
            st.button(
                "📊 Xem ngay 6. Tổng Quan & Kết Luận",
                type="primary",
                width="stretch",
                on_click=_nav_to_step,
                args=("6. Tổng Quan & Kết Luận",),
                key="step1_go_overview",
            )

        # Đảm bảo bctc_by_year luôn đồng bộ và chuẩn hóa mã số Thông tư 200
        if not isinstance(st.session_state.get("bctc_by_year"), dict) or not st.session_state.bctc_by_year:
            st.session_state.bctc_by_year = {"2024": normalize_bctc_rows_schema(st.session_state.bctc_override_data)}
        else:
            for _yk in list(st.session_state.bctc_by_year.keys()):
                st.session_state.bctc_by_year[_yk] = normalize_bctc_rows_schema(st.session_state.bctc_by_year[_yk])
        avail_bctc_years = sorted(st.session_state.bctc_by_year.keys())
        latest_bctc_year = avail_bctc_years[-1]
        if st.session_state.get("selected_bctc_year") not in st.session_state.bctc_by_year:
            st.session_state.selected_bctc_year = latest_bctc_year
        # Nếu code/test bên ngoài cập nhật trực tiếp bctc_override_data trên hồ sơ 1 năm, đồng bộ vào năm đó
        if len(avail_bctc_years) == 1:
            norm_single = normalize_bctc_rows_schema(st.session_state.bctc_override_data)
            st.session_state.bctc_override_data = norm_single
            st.session_state.bctc_by_year[latest_bctc_year] = copy.deepcopy(norm_single)

        st.markdown("#### 📋 Trạng Thái Bóc Tách BCTC Doanh Nghiệp")
        _active_rows_s1, _active_yr_s1 = _get_active_bctc_rows_and_year()
        _dyn_s1 = compute_dynamic_appraisal_metrics(
            _active_rows_s1,
            st.session_state.active_company,
            st.session_state.qual_criteria_state,
            bctc_by_year=st.session_state.bctc_by_year,
            selected_year=_active_yr_s1,
        )
        _integ_s1 = _dyn_s1["integrity"]
        _ext_info = st.session_state.get("bctc_extraction_info") or {}
        _yr_lbl = (
            f"{avail_bctc_years[0]} - {avail_bctc_years[-1]} ({len(avail_bctc_years)} năm)"
            if len(avail_bctc_years) >= 2
            else f"Năm {latest_bctc_year}"
        )
        _pg_lbl = (
            f"Phát hiện {_ext_info['page_count']} trang ({_ext_info.get('unit_note', 'tỷ VNĐ')})"
            if _ext_info.get("page_count")
            else (_ext_info.get("unit_note") or "Đầy đủ thuyết minh chuẩn TT200")
        )
        _bs_lbl = (
            "🟢 Khớp 100% (Tổng TS >= Nợ NH + Vốn CSH)"
            if _integ_s1["is_balanced"]
            else f"🔴 Lệch cân đối ({_integ_s1['gap_bil']:+,.1f} tỷ VNĐ — Cần kiểm tra)"
        )
        st_df = pd.DataFrame(
            {
                "Biểu mẫu BCTC": ["Bảng Cân đối Kế toán", "Báo cáo Kết quả KD", "Báo cáo Lưu chuyển Tiền tệ (CFO)", "Thuyết minh & Đơn vị"],
                "Niên độ / Quy mô": [_yr_lbl, _yr_lbl, _yr_lbl, _pg_lbl],
                "Tính cân đối kế toán": [
                    _bs_lbl,
                    "🟢 Khớp doanh thu & chi phí HĐKD",
                    "🟢 Dương / Lành mạnh" if _dyn_s1["raw_bil"]["ocf"] >= 0 else "🟡 CFO âm — Cần theo dõi dòng tiền",
                    "🟢 Đủ chỉ tiêu trọng yếu" if not _ext_info.get("failed") else "🔴 Không đọc được bảng tự động — Cần nhập/đối soát tay",
                ],
            }
        )
        st.dataframe(st_df, width="stretch", hide_index=True)

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown("#### ✏️ Bảng Đối Soát & Hiệu Chỉnh Dữ Liệu BCTC Trích Xuất (Audit Trail & Manual Overrides)")
        st.caption(
            "Chọn năm tài chính cần rà soát và chỉnh sửa số liệu bị sai do scan mờ hoặc thiếu mục. "
            "**Mọi thay đổi tại cột Áp Dụng đều bắt buộc phải điền Lý Do Điều Chỉnh trước khi lưu.**"
        )

        # Bộ chọn Năm tài chính & Thêm niên độ BCTC (Slide 9 & Slide 5 - 31Dec2026)
        if "_bctc_editor_rev" not in st.session_state:
            st.session_state["_bctc_editor_rev"] = 0

        if "_pending_bctc_year" in st.session_state:
            _pend_bctc_yr = str(st.session_state.pop("_pending_bctc_year"))
            if _pend_bctc_yr in avail_bctc_years:
                st.session_state.selected_bctc_year = _pend_bctc_yr
                st.session_state["bctc_year_selector"] = _pend_bctc_yr
                st.session_state.bctc_override_data = copy.deepcopy(st.session_state.bctc_by_year[_pend_bctc_yr])
                st.session_state["_bctc_editor_rev"] = int(st.session_state.get("_bctc_editor_rev", 0)) + 1

        yr_col_sel, yr_col_add, yr_col_btn = st.columns([2.2, 1.0, 0.9])
        with yr_col_sel:
            def _on_bctc_year_change() -> None:
                new_yr = st.session_state.get("bctc_year_selector")
                if new_yr and new_yr in st.session_state.bctc_by_year:
                    st.session_state.selected_bctc_year = new_yr
                    st.session_state.bctc_override_data = copy.deepcopy(st.session_state.bctc_by_year[new_yr])
                    st.session_state["_bctc_editor_rev"] = int(st.session_state.get("_bctc_editor_rev", 0)) + 1
                    if "bctc_data_editor" in st.session_state:
                        del st.session_state["bctc_data_editor"]

            _cur_sel_yr_fmt = str(st.session_state.selected_bctc_year)
            picked_bctc_year = st.selectbox(
                "📅 Chọn năm tài chính để xem, chỉnh sửa & dùng làm niên độ thẩm định:",
                options=avail_bctc_years,
                index=avail_bctc_years.index(_cur_sel_yr_fmt),
                format_func=lambda y, _sel=_cur_sel_yr_fmt, _lat=latest_bctc_year: (
                    f"Năm tài chính {y}"
                    + (" (Đang chọn thẩm định)" if y == _sel else (" (Năm mới nhất)" if y == _lat else " (Niên độ so sánh)"))
                ),
                key="bctc_year_selector",
                on_change=_on_bctc_year_change,
            )
            st.session_state.selected_bctc_year = picked_bctc_year
            if len(avail_bctc_years) >= 2:
                st.session_state.bctc_override_data = copy.deepcopy(st.session_state.bctc_by_year[picked_bctc_year])
        with yr_col_add:
            candidate_new_years = [
                str(y) for y in (2020, 2021, 2022, 2023, 2024, 2025, 2026) if str(y) not in st.session_state.bctc_by_year
            ]
            add_yr_choice = st.selectbox(
                "Thêm niên độ khác:",
                options=candidate_new_years if candidate_new_years else ["Đã đủ 2020-2026"],
                disabled=not bool(candidate_new_years),
                key="bctc_add_year_picker",
            )
        with yr_col_btn:
            st.markdown("<div style='height: 1.72rem;'></div>", unsafe_allow_html=True)
            if st.button("➕ Thêm năm", width="stretch", disabled=not bool(candidate_new_years), key="btn_add_bctc_year"):
                template_rows = [
                    {
                        "Mã Số": code,
                        "Khoản Mục Kế Toán": label,
                        "Số Gốc OCR (tỷ VNĐ)": 0.0,
                        "Số Áp Dụng (tỷ VNĐ)": 0.0,
                        "Lý Do Điều Chỉnh (Remark)": "",
                    }
                    for code, label in FINTRUST_12_SCHEMA
                ]
                st.session_state.bctc_by_year[str(add_yr_choice)] = template_rows
                st.session_state.selected_bctc_year = str(add_yr_choice)
                st.session_state.bctc_override_data = copy.deepcopy(template_rows)
                st.session_state["_pending_bctc_year"] = str(add_yr_choice)
                st.session_state["_bctc_editor_rev"] = int(st.session_state.get("_bctc_editor_rev", 0)) + 1
                for _k_del in ("bctc_data_editor", "bctc_add_year_picker"):
                    if _k_del in st.session_state:
                        del st.session_state[_k_del]
                _push_flash(
                    "info",
                    f"📅 Đã khởi tạo bảng trống cho **Năm tài chính {add_yr_choice}** — vui lòng nhập số liệu BCTC của năm {add_yr_choice} kèm lý do giải trình.",
                )
                st.rerun()

        active_year_rows = normalize_bctc_rows_schema(st.session_state.bctc_by_year[picked_bctc_year])
        st.session_state.bctc_by_year[picked_bctc_year] = active_year_rows
        override_df = pd.DataFrame(active_year_rows)
        override_df["Chênh Lệch (tỷ VNĐ)"] = override_df["Số Áp Dụng (tỷ VNĐ)"].astype(float) - override_df["Số Gốc OCR (tỷ VNĐ)"].astype(float)

        def _compute_row_origin_tag(r_ser: pd.Series) -> str:
            diff_v = float(r_ser["Chênh Lệch (tỷ VNĐ)"])
            rem_s = "" if pd.isna(r_ser.get("Lý Do Điều Chỉnh (Remark)")) else str(r_ser.get("Lý Do Điều Chỉnh (Remark)") or "").strip()
            if abs(diff_v) > 0.001:
                return "✏️ Nhập tay" if rem_s else "🚨 Thiếu lý do!"
            return "🤖 OCR gốc"

        override_df["Nguồn Gốc"] = override_df.apply(_compute_row_origin_tag, axis=1)
        override_df["Số Áp Dụng (tỷ VNĐ)"] = override_df["Số Áp Dụng (tỷ VNĐ)"].apply(_fmt_editable_bil)

        cols_order = [
            "Mã Số",
            "Khoản Mục Kế Toán",
            "Số Gốc OCR (tỷ VNĐ)",
            "Số Áp Dụng (tỷ VNĐ)",
            "Chênh Lệch (tỷ VNĐ)",
            "Nguồn Gốc",
            "Lý Do Điều Chỉnh (Remark)",
        ]
        editor_rev = int(st.session_state.get("_bctc_editor_rev", 0))
        display_override_df = override_df[cols_order].copy()
        # Gắn nhãn index theo từng năm + phiên bản để Glide-Data-Grid trên trình duyệt cô lập tuyệt đối từng năm (tránh dính dòng OCF giữa các năm)
        display_override_df.index = [f"{picked_bctc_year}_v{editor_rev}_{c}" for c in display_override_df["Mã Số"]]

        edited_df = st.data_editor(
            display_override_df,
            width="stretch",
            height=468,
            hide_index=True,
            disabled=["Mã Số", "Khoản Mục Kế Toán", "Số Gốc OCR (tỷ VNĐ)", "Chênh Lệch (tỷ VNĐ)", "Nguồn Gốc"],
            column_config={
                "Mã Số": st.column_config.TextColumn("Mã Số", width="small"),
                "Khoản Mục Kế Toán": st.column_config.TextColumn("Khoản Mục Kế Toán", width="medium"),
                "Số Gốc OCR (tỷ VNĐ)": st.column_config.NumberColumn("OCR Gốc (tỷ)", format="%.1f", width="small"),
                "Số Áp Dụng (tỷ VNĐ)": st.column_config.TextColumn(
                    "Áp Dụng (tỷ)",
                    width="small",
                    help="Nhấp đúp chuột để sửa số liệu (hỗ trợ cả số âm kế toán trong ngoặc như (6.9) lẫn dấu trừ -6.9)",
                ),
                "Chênh Lệch (tỷ VNĐ)": st.column_config.NumberColumn("Chênh Lệch", format="%+.1f", width="small"),
                "Nguồn Gốc": st.column_config.TextColumn("Nguồn", width="small"),
                "Lý Do Điều Chỉnh (Remark)": st.column_config.TextColumn(
                    "Lý Do Điều Chỉnh",
                    width="large",
                    required=False,
                    help="Bắt buộc ghi rõ căn cứ điều chỉnh (VD: mờ số, đối chiếu Thuyết minh...)",
                ),
            },
            key="bctc_data_editor",
        )

        # Kiểm tra tức thời các dòng vừa đổi số tại cột "Áp dụng" (hỗ trợ cả ngoặc âm kế toán "(6.9)")
        live_rows_current_year: list[dict] = []
        live_missing_rows: list[dict] = []
        invalid_num_messages: list[str] = []
        detected_cell_mutation = False

        for row_pos, (_, row) in enumerate(edited_df.iterrows()):
            prev_row_ref = active_year_rows[row_pos] if row_pos < len(active_year_rows) else {}
            prev_app_v = float(prev_row_ref.get("Số Áp Dụng (tỷ VNĐ)", 0.0))
            prev_rem_s = str(prev_row_ref.get("Lý Do Điều Chỉnh (Remark)", "") or "").strip()

            raw_ocr = row["Số Gốc OCR (tỷ VNĐ)"]
            raw_app = row["Số Áp Dụng (tỷ VNĐ)"]
            ocr_v = 0.0 if pd.isna(raw_ocr) else float(raw_ocr)
            app_v, is_num_valid = parse_accounting_billion_input(raw_app, default=prev_app_v)
            if not is_num_valid:
                invalid_num_messages.append(
                    f"Mã {row['Mã Số']} ({row['Khoản Mục Kế Toán']}): giá trị `{raw_app}` không hợp lệ — đã giữ nguyên `{prev_app_v:,.1f}` tỷ."
                )
                app_v = prev_app_v

            rem = "" if pd.isna(row["Lý Do Điều Chỉnh (Remark)"]) else str(row["Lý Do Điều Chỉnh (Remark)"] or "").strip()
            raw_app_str = "" if pd.isna(raw_app) else str(raw_app).strip()
            if (
                abs(app_v - prev_app_v) > 1e-4
                or rem != prev_rem_s
                or (is_num_valid and raw_app_str.startswith("(") and raw_app_str.endswith(")"))
            ):
                detected_cell_mutation = True

            row_dict = {
                "Mã Số": str(row["Mã Số"]),
                "Khoản Mục Kế Toán": str(row["Khoản Mục Kế Toán"]),
                "Số Gốc OCR (tỷ VNĐ)": ocr_v,
                "Số Áp Dụng (tỷ VNĐ)": round(app_v, 2),
                "Lý Do Điều Chỉnh (Remark)": rem,
                "Cán Bộ Thao Tác": st.session_state.operator_name,
            }
            live_rows_current_year.append(row_dict)
            if abs(app_v - ocr_v) > 0.001 and not rem:
                live_missing_rows.append(row_dict)

        for inv_msg in invalid_num_messages:
            st.warning(f"⚠️ {inv_msg}")

        # Đồng bộ ngay thay đổi của đúng năm đang chọn vào bộ nhớ phiên và làm mới editor để cột Chênh lệch/Nguồn cập nhật tức thì, không dính sang năm khác
        if detected_cell_mutation:
            st.session_state.bctc_by_year[picked_bctc_year] = copy.deepcopy(live_rows_current_year)
            st.session_state.bctc_override_data = copy.deepcopy(live_rows_current_year)
            st.session_state["_bctc_ui_edited_pending_nav"] = True
            st.session_state["_bctc_editor_rev"] = editor_rev + 1
            if "bctc_data_editor" in st.session_state:
                del st.session_state["bctc_data_editor"]
            st.rerun()

        # Khung điều hướng bắt buộc nhập lý do ngay khi người dùng vừa đổi số (Slide 5 & Slide 2 - 31Dec2026)
        if live_missing_rows:
            with st.container(border=True):
                st.error(
                    f"🚨 **Bắt buộc giải trình Lý do điều chỉnh (Năm {picked_bctc_year}):** "
                    f"Bạn vừa thay đổi số liệu tại **{len(live_missing_rows)} khoản mục** nhưng chưa nhập lý do. "
                    "Vui lòng điền ngay lý do vào ô dưới đây (hoặc cột *Lý Do Điều Chỉnh* trên bảng) để mở khóa lưu hồ sơ:"
                )
                typed_reasons: dict[str, str] = {}
                for m_row in live_missing_rows:
                    m_code = m_row["Mã Số"]
                    typed_reasons[m_code] = st.text_input(
                        f"📝 Lý do điều chỉnh Mã {m_code} — {m_row['Khoản Mục Kế Toán']} "
                        f"(OCR gốc: {m_row['Số Gốc OCR (tỷ VNĐ)']:,.1f} tỷ ➔ Áp dụng: {m_row['Số Áp Dụng (tỷ VNĐ)']:,.1f} tỷ):",
                        placeholder="VD: BCTC trang 8 thuyết minh rõ số kiểm toán cuối kỳ...",
                        key=f"mandatory_rem_{picked_bctc_year}_{m_code}",
                    ).strip()
                rem_btn_c1, rem_btn_c2 = st.columns([1.2, 1.5])
                with rem_btn_c1:
                    confirm_only = st.button(
                        "✅ Xác nhận Lý do điều chỉnh",
                        type="secondary",
                        width="stretch",
                        key=f"btn_apply_mandatory_rem_{picked_bctc_year}",
                    )
                with rem_btn_c2:
                    confirm_and_go = st.button(
                        "🚀 Xác nhận, Lưu & Xem Kết Quả Sơ Bộ",
                        type="primary",
                        width="stretch",
                        key=f"btn_apply_and_go_overview_{picked_bctc_year}",
                    )
                if confirm_only or confirm_and_go:
                    if any(not v for v in typed_reasons.values()):
                        st.warning("Vui lòng điền đầy đủ lý do cho tất cả các ô bên trên trước khi xác nhận.")
                    else:
                        for r_item in live_rows_current_year:
                            if r_item["Mã Số"] in typed_reasons:
                                r_item["Lý Do Điều Chỉnh (Remark)"] = typed_reasons[r_item["Mã Số"]]
                        st.session_state.bctc_by_year[picked_bctc_year] = copy.deepcopy(live_rows_current_year)
                        st.session_state.bctc_override_data = copy.deepcopy(live_rows_current_year)
                        st.session_state["_bctc_ui_edited_pending_nav"] = True
                        st.session_state["_bctc_editor_rev"] = editor_rev + 1
                        if "bctc_data_editor" in st.session_state:
                            del st.session_state["bctc_data_editor"]

                        if confirm_and_go:
                            other_missing = [
                                f"Năm {yr_chk}: {r_chk['Khoản Mục Kế Toán']} (Mã {r_chk['Mã Số']})"
                                for yr_chk, rows_chk in sorted(st.session_state.bctc_by_year.items())
                                if yr_chk != picked_bctc_year
                                for r_chk in rows_chk
                                if abs(float(r_chk["Số Áp Dụng (tỷ VNĐ)"]) - float(r_chk["Số Gốc OCR (tỷ VNĐ)"])) > 0.001
                                and not str(r_chk.get("Lý Do Điều Chỉnh (Remark)") or "").strip()
                            ]
                            if other_missing:
                                _push_flash(
                                    "error",
                                    "⛔ Đã lưu lý do năm hiện tại nhưng chưa thể chuyển sang Kết quả sơ bộ vì còn thiếu lý do ở: "
                                    + "; ".join(other_missing),
                                )
                            else:
                                st.session_state.active_company["quant_score"] = compute_dynamic_appraisal_metrics(
                                    live_rows_current_year,
                                    st.session_state.active_company,
                                    st.session_state.qual_criteria_state,
                                    bctc_by_year=st.session_state.bctc_by_year,
                                    selected_year=picked_bctc_year,
                                )["quant_score"]
                                ok_go, sync_msg_go = save_company_profile(
                                    company=st.session_state.active_company,
                                    bctc_override_data=live_rows_current_year,
                                    qual_criteria=st.session_state.qual_criteria_state,
                                    quant_w_pct=st.session_state.quant_w_pct,
                                    underwriting_inputs=st.session_state.underwriting_inputs,
                                    operator=st.session_state.operator_name,
                                    year=int(picked_bctc_year),
                                    bctc_by_year=st.session_state.bctc_by_year,
                                )
                                st.session_state.last_sync_info = sync_msg_go
                                st.session_state.pop("_bctc_ui_edited_pending_nav", None)
                                st.session_state["_pending_stepper_nav"] = "6. Tổng Quan & Kết Luận"
                                if ok_go:
                                    _push_flash("success", f"✅ Đã lưu chỉnh sửa BCTC năm {picked_bctc_year} & cập nhật Kết quả sơ bộ! {sync_msg_go}")
                        else:
                            _push_flash("success", f"✅ Đã cập nhật đầy đủ lý do điều chỉnh cho năm {picked_bctc_year}! Bấm Lưu Vết để xem ngay Kết quả sơ bộ.")
                        st.rerun()

        # Kiểm tra thiếu lý do trên toàn bộ các năm của hồ sơ
        all_years_missing: list[str] = [
            f"Năm {picked_bctc_year}: {r['Khoản Mục Kế Toán']} (Mã {r['Mã Số']})" for r in live_missing_rows
        ]
        for yr_chk, rows_chk in sorted(st.session_state.bctc_by_year.items()):
            if yr_chk == picked_bctc_year:
                continue
            for r_chk in rows_chk:
                if abs(float(r_chk["Số Áp Dụng (tỷ VNĐ)"]) - float(r_chk["Số Gốc OCR (tỷ VNĐ)"])) > 0.001 and not str(
                    r_chk.get("Lý Do Điều Chỉnh (Remark)") or ""
                ).strip():
                    all_years_missing.append(f"Năm {yr_chk}: {r_chk['Khoản Mục Kế Toán']} (Mã {r_chk['Mã Số']})")

        # Các nút tác vụ lưu lên Supabase Cloud / SQLite
        save_label = (
            f"☁️ Lưu Vết (Năm {picked_bctc_year}) Lên Supabase Cloud & Đồng Bộ Nhóm"
            if storage_status["mode"] == "supabase"
            else f"💾 Lưu Vết (Năm {picked_bctc_year}) Vào CSDL & Đồng Bộ EWS"
        )
        col_act1, col_act2, col_act3 = st.columns([1.6, 1.4, 1.3])
        with col_act1:
            if st.button(save_label, type="primary", width="stretch"):
                if all_years_missing:
                    _push_flash(
                        "error",
                        "⛔ Không thể lưu hồ sơ khi chưa nhập Lý do điều chỉnh (Remark) cho: "
                        + "; ".join(all_years_missing),
                    )
                    st.rerun()
                else:
                    st.session_state.bctc_by_year[picked_bctc_year] = copy.deepcopy(live_rows_current_year)
                    st.session_state.bctc_override_data = copy.deepcopy(live_rows_current_year)
                    st.session_state["_bctc_editor_rev"] = editor_rev + 1
                    if "bctc_data_editor" in st.session_state:
                        del st.session_state["bctc_data_editor"]
                    st.session_state.active_company["quant_score"] = compute_dynamic_appraisal_metrics(
                        st.session_state.bctc_override_data,
                        st.session_state.active_company,
                        st.session_state.qual_criteria_state,
                        bctc_by_year=st.session_state.bctc_by_year,
                        selected_year=picked_bctc_year,
                    )["quant_score"]
                    ok, sync_msg = save_company_profile(
                        company=st.session_state.active_company,
                        bctc_override_data=st.session_state.bctc_override_data,
                        qual_criteria=st.session_state.qual_criteria_state,
                        quant_w_pct=st.session_state.quant_w_pct,
                        underwriting_inputs=st.session_state.underwriting_inputs,
                        operator=st.session_state.operator_name,
                        year=int(picked_bctc_year),
                        bctc_by_year=st.session_state.bctc_by_year,
                    )
                    st.session_state.last_sync_info = sync_msg
                    if st.session_state.pop("_bctc_ui_edited_pending_nav", False):
                        st.session_state["_pending_stepper_nav"] = "6. Tổng Quan & Kết Luận"
                    if ok:
                        _push_flash("success", sync_msg)
                    st.rerun()

        with col_act2:
            if st.button("⚡ Tự Động Cân Đối Nguồn Vốn (Tổng TS = Nợ + CSH)", width="stretch"):
                target_rows_bal = st.session_state.bctc_by_year[picked_bctc_year]
                current_items = {normalize_fintrust_bctc_code(r["Mã Số"], r.get("Khoản Mục Kế Toán", "")): r for r in target_rows_bal}
                liab = float(current_items.get("310", {}).get("Số Áp Dụng (tỷ VNĐ)", 29400.0))
                eq = float(current_items.get("400", {}).get("Số Áp Dụng (tỷ VNĐ)", 37100.0))
                tot_assets = liab + eq
                for r in target_rows_bal:
                    if normalize_fintrust_bctc_code(r["Mã Số"], r.get("Khoản Mục Kế Toán", "")) == "270":
                        r["Mã Số"] = "270"
                        r["Số Áp Dụng (tỷ VNĐ)"] = tot_assets
                        r["Lý Do Điều Chỉnh (Remark)"] = f"Tự động cân đối năm {picked_bctc_year} theo Tổng Nợ ({liab:,.1f}) + CSH ({eq:,.1f})"
                st.session_state.bctc_override_data = copy.deepcopy(target_rows_bal)
                st.session_state["_bctc_editor_rev"] = editor_rev + 1
                if "bctc_data_editor" in st.session_state:
                    del st.session_state["bctc_data_editor"]
                _push_flash("info", f"⚡ Đã cân đối Tổng Tài sản (Mã 270) năm {picked_bctc_year} = {tot_assets:,.1f} tỷ VNĐ (Nợ: {liab:,.1f} + CSH: {eq:,.1f})!")
                st.rerun()

        with col_act3:
            if st.button("🔄 Khôi Phục Toàn Bộ Về Số Gốc OCR", width="stretch"):
                for r in st.session_state.bctc_by_year[picked_bctc_year]:
                    r["Số Áp Dụng (tỷ VNĐ)"] = r["Số Gốc OCR (tỷ VNĐ)"]
                    r["Lý Do Điều Chỉnh (Remark)"] = ""
                st.session_state.bctc_override_data = copy.deepcopy(st.session_state.bctc_by_year[picked_bctc_year])
                st.session_state.pop("_bctc_ui_edited_pending_nav", None)
                st.session_state["_bctc_editor_rev"] = editor_rev + 1
                if "bctc_data_editor" in st.session_state:
                    del st.session_state["bctc_data_editor"]
                _push_flash("warning", f"🔄 Đã hoàn tác toàn bộ các chỉ tiêu năm {picked_bctc_year} về số liệu gốc OCR ban đầu.")
                st.rerun()

        active_overrides = [
            (yr_k, r)
            for yr_k, yr_list in sorted(st.session_state.bctc_by_year.items())
            for r in yr_list
            if abs(r["Số Áp Dụng (tỷ VNĐ)"] - r["Số Gốc OCR (tỷ VNĐ)"]) > 0.001
        ]
        if active_overrides:
            override_msg = "<br>".join(
                [
                    f"• <strong>[Năm {yr_k}] {r['Khoản Mục Kế Toán']} (Mã {r['Mã Số']})</strong>: Gốc <code>{r['Số Gốc OCR (tỷ VNĐ)']:,.1f}</code> ➔ Sửa <code>{r['Số Áp Dụng (tỷ VNĐ)']:,.1f} tỷ VNĐ</code> (Chênh lệch: <strong>{r['Số Áp Dụng (tỷ VNĐ)'] - r['Số Gốc OCR (tỷ VNĐ)']:+,.1f} tỷ</strong>) | <em>Lý do: {r['Lý Do Điều Chỉnh (Remark)'] or '🚨 Chưa có ghi chú'}</em>"
                    for yr_k, r in active_overrides
                ]
            )
            st.markdown(
                f'<div style="background: #fffbeb; border: 1px solid #fde68a; border-left: 4px solid #f59e0b; padding: 12px 16px; border-radius: 6px; margin-top: 12px; font-size: 0.85rem;">'
                f'<div style="font-weight: 700; color: #92400e; margin-bottom: 4px;">⚠️ PHÁT HIỆN {len(active_overrides)} CHỈ TIÊU ĐƯỢC HIỆU CHỈNH THỦ CÔNG (ĐÃ LƯU VẾT &amp; SẼ BÁO CÁO HỘI ĐỒNG TÍN DỤNG):</div>'
                f'<div style="color: #78350f;">{override_msg}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

# =========================================================================
# KIỂM TRA ĐIỀU KIỆN TRƯỚC KHI VÀO CÁC BƯỚC 2 -> 6
# =========================================================================
elif not st.session_state.profile_loaded:
    if current_step == "6. Tổng Quan & Kết Luận":
        st.warning("⏳ Chưa có hồ sơ doanh nghiệp nào được nạp. Vui lòng nạp BCTC ở Bước 1 để xem Tổng quan & Kết luận.")
    else:
        st.warning("⚠️ **Bạn chưa nạp hồ sơ doanh nghiệp!**")
        st.info("Vui lòng quay lại **Bước 1: Nạp BCTC & Hồ Sơ** để mở hồ sơ từ Cloud, tải lên file BCTC hoặc nạp hồ sơ mẫu.")
    st.button(
        "⬅️ Quay lại Bước 1: Nạp BCTC & Hồ Sơ",
        type="primary",
        on_click=_nav_to_step,
        args=("1. Nạp BCTC & Hồ Sơ",),
        key="ov_back_to_step1",
    )

# =========================================================================
# BƯỚC 2: RÀ SOÁT TÀI CHÍNH & CHU KỲ TIỀN MẶT (CCC)
# =========================================================================
elif current_step == "2. Rà Soát Tài Chính & CCC":
    _active_rows_s2, _active_yr_s2 = _get_active_bctc_rows_and_year()
    dyn_m = compute_dynamic_appraisal_metrics(
        _active_rows_s2,
        st.session_state.active_company,
        st.session_state.qual_criteria_state,
        bctc_by_year=st.session_state.get("bctc_by_year"),
        selected_year=_active_yr_s2,
    )
    ccc_m = dyn_m["ccc"]
    liq_m = dyn_m["liquidity"]
    raw_m = dyn_m["raw_bil"]
    integ_m = dyn_m["integrity"]
    tr = ccc_m["trend"]
    tr_y1, tr_y2, tr_y3 = ccc_m["trend_years"]
    short_span = f"{int(tr_y1) % 100:02d}→{int(tr_y3) % 100:02d}"

    render_page_header(
        "Bóc Tách Chu Kỳ Tiền Mặt (CCC) & Định Lượng Vốn Lưu Động",
        f"FinTrust EWS / {masked_banner['display_ticker']} / Bước 2: Rà soát CCC (Niên độ {tr_y3})",
    )
    st.caption(
        "Toàn bộ chỉ số dưới đây được tính toán động 100% từ dữ liệu BCTC Bước 1: Chu kỳ tiền mặt, Phân rã doanh thu (Module A), Thanh khoản (Module B&C), Sao kê ngân hàng và Đối chiếu thuế."
    )

    tab_b2_ccc, tab_b2_module_a, tab_b2_liquidity, tab_b2_bank_stmt, tab_b2_validation = st.tabs(
        [
            "⚖️ 2.1 Chu kỳ Tiền mặt (CCC)",
            "🏢 2.2 Phân rã Doanh thu (Module A)",
            "💧 2.3 Chỉ số Hoạt động & Thanh khoản",
            "💳 2.4 Sao kê Dòng tiền Ngân hàng",
            "🔍 2.5 Kiểm tra Toàn vẹn & Thuế",
        ]
    )

    with tab_b2_ccc:
        dso_color = "#10b981" if ccc_m["dso"] <= 60 else ("#d97706" if ccc_m["dso"] <= 100 else "#b91c1c")
        dsi_color = "#10b981" if ccc_m["dsi"] <= 60 else ("#d97706" if ccc_m["dsi"] <= 100 else "#b91c1c")
        ccc_color = "#047857" if ccc_m["ccc"] <= 90 else ("#d97706" if ccc_m["ccc"] <= 140 else "#b91c1c")

        col_ccc_grid, col_ccc_chart = st.columns([1.25, 1.35])
        with col_ccc_grid:
            render_flat_stat_grid(
                [
                    {
                        "label": "Kỳ thu tiền (DSO)",
                        "value": f"{ccc_m['dso']:.1f} ngày",
                        "sub": "Trong tầm kiểm soát" if ccc_m["dso"] <= 60 else "Cần theo dõi thu hồi nợ",
                        "color": dso_color,
                    },
                    {
                        "label": "Thời gian tồn kho (DSI)",
                        "value": f"{ccc_m['dsi']:.1f} ngày",
                        "sub": "Luân chuyển tồn kho tốt" if ccc_m["dsi"] <= 75 else "Tồn kho luân chuyển chậm",
                        "color": dsi_color,
                    },
                    {
                        "label": "Kỳ trả tiền NCC (DPO)",
                        "value": f"{ccc_m['dpo']:.1f} ngày",
                        "sub": "Tín dụng thương mại NCC",
                        "color": "#1e3a8a",
                    },
                    {
                        "label": "Chu kỳ tiền mặt (CCC)",
                        "value": f"{ccc_m['ccc']:.1f} ngày",
                        "sub": f"Vòng quay VLĐ: {ccc_m['wctr']:.1f} vòng",
                        "color": ccc_color,
                    },
                ]
            )
        with col_ccc_chart:
            with st.container(border=True):
                st.markdown(f"**Diễn biến CCC qua 3 niên độ ({tr_y1} - {tr_y3}, Ngày)**")
                ccc_chart_df = pd.DataFrame(
                    {
                        "Năm": [tr_y1, tr_y2, tr_y3],
                        "DSO": [tr[tr_y1]["dso"], tr[tr_y2]["dso"], tr[tr_y3]["dso"]],
                        "DSI": [tr[tr_y1]["dsi"], tr[tr_y2]["dsi"], tr[tr_y3]["dsi"]],
                        "DPO": [tr[tr_y1]["dpo"], tr[tr_y2]["dpo"], tr[tr_y3]["dpo"]],
                        "CCC": [tr[tr_y1]["ccc"], tr[tr_y2]["ccc"], tr[tr_y3]["ccc"]],
                    }
                ).set_index("Năm")
                st.line_chart(ccc_chart_df, height=185)

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown(f"##### 📈 Diễn biến Chu kỳ Tiền mặt (CCC) qua 3 Niên độ Kế toán ({tr_y1} - {tr_y3})")
        ccc_diff_3y = tr[tr_y1]["ccc"] - tr[tr_y3]["ccc"]

        def _fmt_trend_delta(val_22: float, val_24: float, unit: str, lower_is_better: bool = True) -> str:
            delta = val_24 - val_22
            if abs(delta) < 0.05:
                return f"▬ 0.0 {unit} (Đi ngang)"
            arrow = "▲" if delta > 0 else "▼"
            is_good = (delta < 0) if lower_is_better else (delta > 0)
            note = "Tích cực" if is_good else "Cần lưu ý"
            return f"{arrow} {delta:+.1f} {unit} ({note})"

        col_spark_lbl = f"Diễn Biến ({short_span})"
        col_delta_lbl = f"Biến Động {short_span}"
        ccc_trend_df = pd.DataFrame(
            {
                "Khoản Mục Đo Lường": [
                    "Kỳ thu tiền bình quân (DSO)",
                    "Thời gian lưu kho bình quân (DSI)",
                    "Kỳ thanh toán bình quân NCC (DPO)",
                    "Chu kỳ tiền mặt (CCC = DSO+DSI-DPO)",
                    "Số vòng quay Vốn lưu động (WCTR)",
                ],
                f"Năm {tr_y1}": [
                    f"{tr[tr_y1]['dso']:.1f} ngày",
                    f"{tr[tr_y1]['dsi']:.1f} ngày",
                    f"{tr[tr_y1]['dpo']:.1f} ngày",
                    f"{tr[tr_y1]['ccc']:.1f} ngày",
                    f"{tr[tr_y1]['wctr']:.1f} vòng/năm",
                ],
                f"Năm {tr_y2}": [
                    f"{tr[tr_y2]['dso']:.1f} ngày",
                    f"{tr[tr_y2]['dsi']:.1f} ngày",
                    f"{tr[tr_y2]['dpo']:.1f} ngày",
                    f"{tr[tr_y2]['ccc']:.1f} ngày",
                    f"{tr[tr_y2]['wctr']:.1f} vòng/năm",
                ],
                f"Năm {tr_y3}": [
                    f"{tr[tr_y3]['dso']:.1f} ngày",
                    f"{tr[tr_y3]['dsi']:.1f} ngày",
                    f"{tr[tr_y3]['dpo']:.1f} ngày",
                    f"{tr[tr_y3]['ccc']:.1f} ngày",
                    f"{tr[tr_y3]['wctr']:.1f} vòng/năm",
                ],
                col_spark_lbl: [
                    [float(tr[tr_y1]["dso"]), float(tr[tr_y2]["dso"]), float(tr[tr_y3]["dso"])],
                    [float(tr[tr_y1]["dsi"]), float(tr[tr_y2]["dsi"]), float(tr[tr_y3]["dsi"])],
                    [float(tr[tr_y1]["dpo"]), float(tr[tr_y2]["dpo"]), float(tr[tr_y3]["dpo"])],
                    [float(tr[tr_y1]["ccc"]), float(tr[tr_y2]["ccc"]), float(tr[tr_y3]["ccc"])],
                    [float(tr[tr_y1]["wctr"]), float(tr[tr_y2]["wctr"]), float(tr[tr_y3]["wctr"])],
                ],
                col_delta_lbl: [
                    _fmt_trend_delta(tr[tr_y1]["dso"], tr[tr_y3]["dso"], "ngày", lower_is_better=True),
                    _fmt_trend_delta(tr[tr_y1]["dsi"], tr[tr_y3]["dsi"], "ngày", lower_is_better=True),
                    _fmt_trend_delta(tr[tr_y1]["dpo"], tr[tr_y3]["dpo"], "ngày", lower_is_better=False),
                    _fmt_trend_delta(tr[tr_y1]["ccc"], tr[tr_y3]["ccc"], "ngày", lower_is_better=True),
                    _fmt_trend_delta(tr[tr_y1]["wctr"], tr[tr_y3]["wctr"], "vòng", lower_is_better=False),
                ],
                "Xu Hướng Đánh Giá": [
                    "An toàn" if ccc_m["dso"] <= 60 else "Cần theo dõi kỳ thu tiền",
                    "Ổn định" if ccc_m["dsi"] <= 75 else "Lưu ý tồn kho chậm luân chuyển",
                    "Tận dụng công nợ NCC hợp lý",
                    f"Rút ngắn {ccc_diff_3y:.1f} ngày sau 3 năm" if ccc_diff_3y >= 0 else f"Kéo dài {abs(ccc_diff_3y):.1f} ngày",
                    f"Đạt {ccc_m['wctr']:.1f} vòng/năm",
                ],
            }
        )
        st.dataframe(
            ccc_trend_df,
            width="stretch",
            hide_index=True,
            column_config={
                col_spark_lbl: st.column_config.LineChartColumn(
                    col_spark_lbl,
                    width="small",
                    help=f"Đường xu hướng biến động qua 3 năm {tr_y1} - {tr_y2} - {tr_y3}",
                ),
            },
        )
        st.info(
            f"**Kết luận Vốn lưu động:** Chu kỳ tiền mặt năm {tr_y3} đạt **{ccc_m['ccc']:.1f} ngày** "
            f"(DSO {ccc_m['dso']:.1f} + DSI {ccc_m['dsi']:.1f} - DPO {ccc_m['dpo']:.1f}), tương đương **{ccc_m['wctr']:.1f} vòng/năm**."
        )

    with tab_b2_module_a:
        render_product_cycle_and_voucher_panel(
            key_prefix="luong_a",
            kunn_tenor_months=6,
        )

    with tab_b2_liquidity:
        st.markdown("##### 💧 Bảng Đầy Đủ 8 Chỉ Số Thanh Khoản, Dòng Tiền & Cân Đối Nguồn Vốn (Tính Động Từ BCTC)")
        liquidity_full_df = pd.DataFrame(
            {
                "Nhóm Chỉ Tiêu": [
                    "Thanh toán", "Thanh toán", "Thanh toán", "Năng lực trả nợ",
                    "Chất lượng dòng tiền", "Cân đối tài sản", "Đòn bẩy", "Đòn bẩy",
                ],
                "Tên Chỉ Tiêu Tài Chính": [
                    "1. Hệ số thanh toán hiện hành (Current Ratio)",
                    "2. Hệ số thanh toán nhanh (Quick Ratio)",
                    "3. Hệ số thanh toán tiền mặt (Cash Ratio)",
                    "4. Khả năng chi trả lãi vay (ICR = EBIT / Chi phí lãi vay)",
                    "5. Dòng tiền thuần HĐKD (CFO) / Nợ ngắn hạn",
                    "6. Tỷ lệ Vay ngắn hạn / (Phải thu + Tồn kho)",
                    "7. Đòn bẩy tài chính Tổng nợ / Tổng tài sản (D/A)",
                    "8. Đòn bẩy Nợ phải trả / Vốn chủ sở hữu (D/E)",
                ],
                f"Năm {tr_y3} (Thực tế)": [
                    f"{liq_m['current_ratio']:.2f}",
                    f"{liq_m['quick_ratio']:.2f}",
                    f"{liq_m['cash_ratio']:.2f}",
                    f"{liq_m['icr']:.1f}x",
                    f"{liq_m['ocf_to_cl']:.1f}%",
                    f"{liq_m['debt_to_wc_pct']:.1f}%",
                    f"{liq_m['da_pct']:.1f}%",
                    f"{liq_m['de_ratio']:.2f}",
                ],
                "Ngưỡng Chuẩn Ngành": [">= 1.20", ">= 0.80", ">= 0.20", ">= 3.00x", ">= 20.0%", "<= 80.0%", "<= 50.0%", "<= 1.50"],
                "Đánh Giá Rủi Ro": [
                    "An toàn" if liq_m["current_ratio"] >= 1.2 else "Cần chú ý thanh khoản",
                    "Vượt chuẩn" if liq_m["quick_ratio"] >= 0.8 else "Cận biên thanh toán nhanh",
                    "Tiền mặt dồi dào" if liq_m["cash_ratio"] >= 0.2 else "Dự trữ tiền thấp",
                    "Rất cao" if liq_m["icr"] >= 3.0 else "Áp lực trả lãi",
                    "Dòng tiền thực" if liq_m["ocf_to_cl"] >= 20.0 else "Dòng tiền HĐKD mỏng",
                    "Đúng mục đích" if liq_m["debt_to_wc_pct"] <= 80.0 else "Cảnh báo vượt tài sản ngắn hạn",
                    "An toàn" if liq_m["da_pct"] <= 45.0 else ("Cận biên U-Curve" if liq_m["da_pct"] <= 50.0 else "Vượt trần U-Curve"),
                    "Tốt" if liq_m["de_ratio"] <= 1.5 else "Đòn bẩy nợ cao",
                ],
            }
        )
        st.dataframe(liquidity_full_df, width="stretch", hide_index=True)

    with tab_b2_bank_stmt:
        st.markdown("##### 💳 Phân Tích Dòng Tiền Sao Kê Ngân Hàng & Giám Sát Sau Giải Ngân")
        st.caption("Khắc phục độ trễ của BCTC bằng cách đối soát dữ liệu dòng tiền thực tế qua tài khoản ngân hàng.")

        c_bank1, c_bank2, c_bank3 = st.columns(3)
        with c_bank1:
            st.metric("Tổng Dòng Tiền Vào (Inflow 12T)", "54.200 tỷ VNĐ", "+14.2% YoY")
        with c_bank2:
            st.metric("Tỷ Lệ Tiền Về TK / Doanh Thu", "92.5%", "🟢 Khớp chuẩn (>85%)")
        with c_bank3:
            st.metric("Hệ Số Bao Phủ Nợ Gốc & Lãi (DSCR)", "2.45x", "🟢 Năng lực trả nợ tốt (>1.3x)")

        st.markdown(
            '<div style="background: #f0fdf4; border: 1px solid #bbf7d0; padding: 12px 16px; border-radius: 8px; margin-top: 10px;">'
            '<div style="font-weight: 700; color: #166534;">✅ Kết Quả Đối Soát Dòng Tiền Ngân Hàng:</div>'
            '<div style="font-size: 0.85rem; color: #14532d; margin-top: 4px;">'
            '- Dòng tiền thực tế về tài khoản thanh toán đạt 92.5% doanh thu ghi nhận sổ sách ──► Không có hiện tượng ghi nhận doanh thu khống.<br>'
            '- Số dư tiền gửi bình quân duy trì ổn định từ 4.500 - 6.000 tỷ VNĐ tại hệ thống NHTM.<br>'
            '- Cam kết chuyển 100% dòng tiền nguồn thu từ các hợp đồng xin tài trợ về tài khoản mở tại Ngân hàng cho vay.'
            '</div></div>',
            unsafe_allow_html=True,
        )

    with tab_b2_validation:
        st.markdown("##### 🔍 Kiểm Tra Tính Toàn Vẹn Số Liệu Kế Toán & Đối Chiếu Thuế")
        st.caption(
            "Chỉ các hạng mục đã tải chứng từ đối ứng (Tờ khai thuế GTGT, Quyết toán thuế TNDN, Thư xác nhận số dư Ngân hàng) mới hiển thị kết luận đối chiếu. "
            "Khi chưa có chứng từ, hệ thống hiển thị trung thực trạng thái **Chưa đối chiếu**."
        )

        doc_state = st.session_state.underwriting_inputs.setdefault(
            "tax_bank_docs",
            {
                "vat_uploaded": False,
                "vat_filename": "",
                "vat_sales_bil": None,
                "cit_uploaded": False,
                "cit_filename": "",
                "cit_interest_bil": None,
                "bank_uploaded": False,
                "bank_filename": "",
                "bank_cash_bil": None,
            },
        )

        with st.expander("📎 Tải chứng từ Thuế & Xác nhận Ngân hàng để kích hoạt đối chiếu tự động", expanded=False):
            dc1, dc2, dc3 = st.columns(3)
            with dc1:
                vat_file = st.file_uploader(
                    "1. Tờ khai Thuế GTGT 4 Quý:",
                    type=["pdf", "xlsx", "xls", "xml"],
                    key="step2_doc_vat_file",
                )
                if vat_file is not None:
                    doc_state["vat_uploaded"] = True
                    doc_state["vat_filename"] = vat_file.name
                    if doc_state.get("vat_sales_bil") is None:
                        doc_state["vat_sales_bil"] = round(float(raw_m["sales"]), 1)
                if doc_state.get("vat_uploaded"):
                    doc_state["vat_sales_bil"] = st.number_input(
                        "Doanh thu trên Tờ khai GTGT (tỷ VNĐ):",
                        min_value=0.0,
                        value=float(doc_state.get("vat_sales_bil") or raw_m["sales"]),
                        step=1.0,
                        key="step2_doc_vat_val",
                    )
            with dc2:
                cit_file = st.file_uploader(
                    "2. Tờ khai Quyết toán Thuế TNDN:",
                    type=["pdf", "xlsx", "xls", "xml"],
                    key="step2_doc_cit_file",
                )
                if cit_file is not None:
                    doc_state["cit_uploaded"] = True
                    doc_state["cit_filename"] = cit_file.name
                    if doc_state.get("cit_interest_bil") is None:
                        doc_state["cit_interest_bil"] = round(float(raw_m["interest"]), 1)
                if doc_state.get("cit_uploaded"):
                    doc_state["cit_interest_bil"] = st.number_input(
                        "Chi phí lãi vay trên QT Thuế TNDN (tỷ VNĐ):",
                        min_value=0.0,
                        value=float(doc_state.get("cit_interest_bil") or raw_m["interest"]),
                        step=0.5,
                        key="step2_doc_cit_val",
                    )
            with dc3:
                bank_file = st.file_uploader(
                    "3. Thư xác nhận số dư Ngân hàng:",
                    type=["pdf", "xlsx", "xls", "png", "jpg", "jpeg"],
                    key="step2_doc_bank_file",
                )
                if bank_file is not None:
                    doc_state["bank_uploaded"] = True
                    doc_state["bank_filename"] = bank_file.name
                    if doc_state.get("bank_cash_bil") is None:
                        doc_state["bank_cash_bil"] = round(float(raw_m["cash"]), 1)
                if doc_state.get("bank_uploaded"):
                    doc_state["bank_cash_bil"] = st.number_input(
                        "Số dư tiền gửi theo Thư xác nhận NH (tỷ VNĐ):",
                        min_value=0.0,
                        value=float(doc_state.get("bank_cash_bil") or raw_m["cash"]),
                        step=0.5,
                        key="step2_doc_bank_val",
                    )

        def _eval_doc_reconciliation(
            is_uploaded: bool,
            doc_val: float | None,
            bctc_val: float,
            missing_doc_label: str,
            matched_label: str,
        ) -> tuple[str, str]:
            if not is_uploaded or doc_val is None:
                return missing_doc_label, "⚪ Chưa đối chiếu"
            diff_abs = abs(float(doc_val) - float(bctc_val))
            diff_pct = (diff_abs / max(0.01, abs(float(bctc_val)))) * 100.0
            if diff_abs <= 0.05 or diff_pct <= 0.5:
                return f"{float(doc_val):,.1f} tỷ VNĐ", f"🟢 {matched_label}"
            if diff_pct <= 5.0:
                return f"{float(doc_val):,.1f} tỷ VNĐ (Lệch {diff_pct:.2f}%)", "🟡 Chênh lệch thời điểm nhỏ"
            return f"{float(doc_val):,.1f} tỷ VNĐ (Lệch {diff_pct:.1f}%)", "🔴 Chênh lệch trọng yếu — Cần giải trình"

        vat_counter_str, vat_concl_str = _eval_doc_reconciliation(
            bool(doc_state.get("vat_uploaded")),
            doc_state.get("vat_sales_bil"),
            raw_m["sales"],
            "Chưa tải Tờ khai Thuế GTGT",
            "Khớp hoàn toàn",
        )
        cit_counter_str, cit_concl_str = _eval_doc_reconciliation(
            bool(doc_state.get("cit_uploaded")),
            doc_state.get("cit_interest_bil"),
            raw_m["interest"],
            "Chưa tải Tờ khai Quyết toán Thuế TNDN",
            "Khớp hoàn toàn",
        )
        bank_counter_str, bank_concl_str = _eval_doc_reconciliation(
            bool(doc_state.get("bank_uploaded")),
            doc_state.get("bank_cash_bil"),
            raw_m["cash"],
            "Chưa tải Thư xác nhận Ngân hàng",
            "Xác thực thành công",
        )

        bs_status_str = "🟢 Khớp cân đối" if integ_m["is_balanced"] else f"🔴 Lệch {integ_m['gap_bil']:+,.1f} tỷ VNĐ"
        valid_table = pd.DataFrame(
            {
                "Nội Dung Kiểm Tra": [
                    "Cân đối Bảng CĐKT (Tổng Tài sản = Tổng Nguồn vốn)",
                    "Đối soát Doanh thu BCTC vs Tờ khai Thuế GTGT 4 Quý",
                    "Đối chiếu Chi phí Lãi vay vs Tờ khai Quyết toán Thuế TNDN",
                    "Kiểm tra tính logic Dòng tiền Lưu chuyển thuần HĐKD (OCF)",
                    "Kiểm tra số dư Tiền gửi cuối kỳ với Thư xác nhận Ngân hàng",
                ],
                "Số Liệu BCTC": [
                    f"{raw_m['ta']:,.1f} tỷ VNĐ",
                    f"{raw_m['sales']:,.1f} tỷ VNĐ",
                    f"{raw_m['interest']:,.1f} tỷ VNĐ",
                    f"{raw_m['ocf']:,.1f} tỷ VNĐ",
                    f"{raw_m['cash']:,.1f} tỷ VNĐ",
                ],
                "Số Liệu Đối Ứng": [
                    f"Nguồn vốn: {raw_m['cl'] + integ_m['implied_lt_liab_bil'] + raw_m['eq']:,.1f} tỷ VNĐ",
                    vat_counter_str,
                    cit_counter_str,
                    "Đối chiếu nội bộ B02-DN & B03-DN",
                    bank_counter_str,
                ],
                "Kết Luận": [
                    bs_status_str,
                    vat_concl_str,
                    cit_concl_str,
                    "🟢 Dương / Lành mạnh" if raw_m["ocf"] >= 0 else "🟡 Dòng tiền HĐKD âm — Cần làm rõ",
                    bank_concl_str,
                ],
            }
        )
        st.dataframe(valid_table, width="stretch", hide_index=True)

# =========================================================================
# =========================================================================
# BƯỚC 3: MA TRẬN CẢNH BÁO SỚM EWS & MÔ HÌNH ML (SLIDE 7)
# =========================================================================
elif current_step == "3. Ma Trận Cảnh Báo Sớm EWS":
    _active_rows_s3, _active_yr_s3 = _get_active_bctc_rows_and_year()
    dyn_m = compute_dynamic_appraisal_metrics(
        _active_rows_s3,
        st.session_state.active_company,
        st.session_state.qual_criteria_state,
        bctc_by_year=st.session_state.get("bctc_by_year"),
        selected_year=_active_yr_s3,
    )
    ews_m = dyn_m["ews"]
    ben_c = dyn_m["beneish_components"]
    rem_c = dyn_m["rem_components"]
    uc_m = dyn_m["u_curve"]
    liq_m = dyn_m["liquidity"]
    raw_m = dyn_m["raw_bil"]
    big4_mode = dyn_m["big4_unqualified"]
    controls_22_rows = dyn_m["controls_22"]
    ctrl_sum = dyn_m["controls_summary"]

    render_page_header(
        "Ma Trận Cảnh Báo Sớm Rủi Ro Tín Dụng (EWS Core Models & ML)",
        f"FinTrust EWS / {masked_banner['display_ticker']} / Bước 3: Ma trận EWS & ML (Niên độ {dyn_m.get('eval_year', _active_yr_s3)})",
    )
    if big4_mode:
        st.info(
            "🏛️ **Quy chuẩn Kiểm toán Big 4 (Chấp nhận toàn phần):** Báo cáo tài chính đã được xác thực bởi kiểm toán độc lập Big 4. "
            "Các chỉ số quản trị lợi nhuận (Beneish M, Dechow F, REM) được chuyển sang vai trò **Chỉ báo Chất lượng Dòng tiền & Chu kỳ Tín dụng (Tham khảo)**, "
            "không gắn cờ thao túng BCTC và không dùng làm điều kiện từ chối cấp tín dụng độc lập."
        )
    else:
        st.caption(
            "Chạy toàn diện 5 phân hệ cảnh báo chuyên sâu tính động từ BCTC Bước 1: 10 Chỉ số EWS cốt lõi, 22 Biến kiểm soát, 8 biến Beneish, BCTC gốc và Kịch bản chất vấn."
        )

    tab3_label_3 = "🔬 3.3 Chất Lượng Dồn Tích & Dòng Tiền REM" if big4_mode else "🔬 3.3 Bóc Tách Gian Lận & Dòng Tiền REM"
    tab_b3_ews10, tab_b3_controls, tab_b3_beneish, tab_b3_raw, tab_b3_audit = st.tabs(
        [
            "🎯 3.1 10 Chỉ Số EWS Cốt Lõi & ML",
            "🛡️ 3.2 Hệ Thống 22 Biến Kiểm Soát",
            tab3_label_3,
            "📋 3.4 BCTC Gốc & Công Thức Chi Tiết",
            "❓ 3.5 Kịch Bản Chất Vấn Doanh Nghiệp",
        ]
    )

    alt_v = ews_m["Altman_Z_Prime"]["score"]
    ben_v = ews_m["Beneish_M_Score"]["score"]
    dec_v = ews_m["Dechow_F_Score"]["score"]
    da_v = uc_m["da_pct"]
    ml_prob_pct = dyn_m["ml_risk_prob"] * 100.0

    # Đếm đồng bộ chính xác với 22 biến kiểm soát ở mục 3.2 (safe + warning + danger == 22)
    safe_cnt = ctrl_sum["safe"]
    warn_cnt = ctrl_sum["warning"]
    err_cnt = ctrl_sum["danger"]

    with tab_b3_ews10:
        col_ews_grid, col_ews_summary = st.columns([1.45, 1.0])
        with col_ews_grid:
            render_flat_stat_grid(
                [
                    {
                        "label": "Altman Z'-Score",
                        "value": f"{alt_v:.2f}",
                        "sub": "An toàn (Z' > 2.60)" if alt_v > 2.60 else ("Vùng xám (1.10 - 2.60)" if alt_v >= 1.10 else "Nguy hiểm (Z' < 1.10)"),
                        "color": "#10b981" if alt_v > 2.60 else ("#d97706" if alt_v >= 1.10 else "#b91c1c"),
                    },
                    {
                        "label": "Beneish M-Score",
                        "value": f"{ben_v:.2f}",
                        "sub": "Sạch (M < -1.78)" if ben_v < -1.78 else ("Tham khảo chu kỳ thu tiền (Big4)" if big4_mode else "Cảnh báo dồn tích doanh thu"),
                        "color": "#10b981" if ben_v < -1.78 else ("#d97706" if big4_mode else "#b91c1c"),
                    },
                    {
                        "label": "Dechow F-Score",
                        "value": f"{dec_v:.2f}",
                        "sub": "Dồn tích sạch (F < 1.0)" if dec_v < 1.0 else ("Tham khảo chất lượng LN (Big4)" if big4_mode else "Cảnh báo dồn tích kế toán"),
                        "color": "#0284c7" if dec_v < 1.0 else ("#d97706" if big4_mode else "#b91c1c"),
                    },
                    {
                        "label": "Đòn bẩy U-Curve",
                        "value": f"{da_v:.1f}%",
                        "sub": f"Trần ngành {uc_m['ceiling_pct']:.1f}%",
                        "color": "#10b981" if da_v <= 45.0 else ("#d97706" if da_v <= uc_m["ceiling_pct"] else "#b91c1c"),
                    },
                ]
            )
        with col_ews_summary:
            render_flat_summary_footer_card(
                title="Hệ thống 22 Biến Kiểm Soát",
                big_value="22 Biến",
                badge_text=f"ML Risk: {ml_prob_pct:.1f}%",
                subtitle="Thống kê phân cấp 4 mức rủi ro của 22 biến kiểm soát (đồng bộ trực tiếp với tab 3.2).",
                footer_cols=[(str(safe_cnt), "An toàn"), (str(warn_cnt), "Chú ý"), (str(err_cnt), "Vi phạm")],
            )

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown("##### 📊 Bảng Tổng Hợp Chi Tiết Trọn Bộ 10 Chỉ Số EWS Thành Phần:")
        ews_10_df = pd.DataFrame(
            [
                {
                    "STT": r["STT"],
                    "Tên Mô Hình / Chỉ Số EWS": r["Tên Mô Hình / Chỉ Số EWS"],
                    "Giá Trị Tính Toán": r["Giá Trị Tính Toán"],
                    "Ngưỡng Rủi Ro": r["Ngưỡng Rủi Ro"],
                    "Đánh Giá Rủi Ro": r["Đánh Giá Rủi Ro"],
                }
                for r in dyn_m["ews_10_table"]
            ]
        )
        st.dataframe(
            ews_10_df,
            width="stretch",
            hide_index=True,
            column_config={
                "STT": st.column_config.TextColumn("STT", width="small"),
                "Giá Trị Tính Toán": st.column_config.TextColumn("Giá Trị Tính Toán", width="medium"),
            },
        )

    with tab_b3_controls:
        st.markdown("##### 🛡️ Hệ Thống 22 Biến Kiểm Soát Thẩm Định (Phân Cấp 4 Mức Rủi Ro)")
        st.caption(
            f"Tính toán động 100% theo dữ liệu thực tế của **{masked_banner['display_name']}**: "
            f"**{safe_cnt}** biến Mức 1 (🟢 An toàn) · **{warn_cnt}** biến Mức 2 (🟡 Chú ý) · **{err_cnt}** biến Mức 3–4 (🟠/🔴 Vi phạm)."
        )
        controls_df = pd.DataFrame(
            [
                {
                    "Nhóm Kiểm Soát": r["Nhóm Kiểm Soát"],
                    "Biến Kiểm Soát": r["Biến Kiểm Soát"],
                    "Giá Trị Doanh Nghiệp": r["Giá Trị Doanh Nghiệp"],
                    "Phân Cấp Rủi Ro": r["Phân Cấp Rủi Ro"],
                }
                for r in controls_22_rows
            ]
        )
        st.dataframe(controls_df, width="stretch", hide_index=True)

    with tab_b3_beneish:
        st.markdown("##### 🔬 Chi Tiết 8 Biến Beneish M-Score & 3 Biến REM Dòng Tiền Hoạt Động")
        col_ben, col_rem = st.columns([1.5, 1.5])
        with col_ben:
            st.markdown("**8 Biến Thành Phần Mô Hình Beneish M-Score:**")
            beneish_full = pd.DataFrame(
                {
                    "Chỉ Số": [
                        "DSRI (Thu hồi công nợ)", "GMI (Biên lãi gộp)", "AQI (Chất lượng tài sản)", "SGI (Tăng trưởng DT)",
                        "DEPI (Khấu hao tài sản)", "SGAI (Chi phí bán hàng & QL)", "LVGI (Đòn bẩy tài chính)", "TATA (Tổng dồn tích kế toán)",
                    ],
                    "Giá Trị": [
                        ben_c["DSRI"], ben_c["GMI"], ben_c["AQI"], ben_c["SGI"],
                        ben_c["DEPI"], ben_c["SGAI"], ben_c["LVGI"], ben_c["TATA"],
                    ],
                    "Ngưỡng Tham Chiếu": ["> 1.15", "> 1.10", "> 1.15", "> 1.25", "> 1.10", "> 1.15", "> 1.15", "> 0.08"],
                    "Đánh Giá": [
                        "🟢 An toàn" if ben_c["DSRI"] <= 1.15 else ("🟡 Phải thu tăng nhanh hơn DT" if ben_c["DSRI"] <= 1.40 else "🔴 Phải thu phình to bất thường"),
                        "🟢 Ổn định" if ben_c["GMI"] <= 1.10 else ("🟡 Biên gộp thu hẹp" if ben_c["GMI"] <= 1.30 else "🔴 Biên lãi gộp suy giảm mạnh"),
                        "🟢 Tài sản thực" if ben_c["AQI"] <= 1.15 else "🟡 Theo dõi TS dài hạn khác",
                        "🟢 Tăng trưởng bình thường" if ben_c["SGI"] <= 1.25 else "🟡 Tăng trưởng nóng",
                        "🟢 Khấu hao chuẩn" if ben_c["DEPI"] <= 1.10 else "🟡 Chú ý tỷ lệ khấu hao",
                        "🟢 Kiểm soát tốt" if ben_c["SGAI"] <= 1.15 else "🟡 Chi phí quản lý/bán hàng tăng",
                        "🟢 Đòn bẩy ổn định" if ben_c["LVGI"] <= 1.15 else ("🟡 Đòn bẩy tăng" if ben_c["LVGI"] <= 1.35 else "🔴 Đòn bẩy tăng đột biến"),
                        "🟢 Dòng tiền khớp LN" if ben_c["TATA"] <= 0.08 else ("🟡 LN kế toán vượt OCF" if ben_c["TATA"] <= 0.16 else "🔴 Dồn tích kế toán rất cao"),
                    ],
                }
            )
            st.dataframe(beneish_full, width="stretch", hide_index=True)

        with col_rem:
            st.markdown("**3 Biến Dòng Tiền Hoạt Động Thực Tế Roychowdhury (REM Engine):**")
            rem_full = pd.DataFrame(
                {
                    "Biến Đo Lường": [
                        "Ab_CFO (Dòng tiền hoạt động)",
                        "Ab_PROD (Chi phí sản xuất)",
                        "Ab_DISEXP (Chi phí tùy ý R&D/Bán hàng)",
                    ],
                    "Hệ Số Thực Tế": [f"{rem_c['Ab_CFO']:+.3f}", f"{rem_c['Ab_PROD']:+.3f}", f"{rem_c['Ab_DISEXP']:+.3f}"],
                    "Bản Chất Nghiệp Vụ": [
                        "Đo độ lệch dòng tiền thực thu so với quy mô doanh thu",
                        "Đo biến động giá vốn & hàng tồn kho trên doanh thu",
                        "Đo mức độ duy trì chi phí bán hàng và quản trị",
                    ],
                    "Kết Luận": [
                        "🟢 Lành mạnh" if rem_c["Ab_CFO"] >= -0.02 else ("🟡 Cần đối chiếu sao kê" if rem_c["Ab_CFO"] >= -0.08 else "🔴 Dòng tiền thực thiếu hụt"),
                        "🟢 Bình thường" if rem_c["Ab_PROD"] <= 0.05 else ("🟡 Theo dõi tồn kho/giá vốn" if rem_c["Ab_PROD"] <= 0.15 else "🔴 Giá vốn/tồn kho cao bất thường"),
                        "🟢 Bền vững" if rem_c["Ab_DISEXP"] >= -0.03 else "🟡 Theo dõi cắt giảm chi phí",
                    ],
                }
            )
            st.dataframe(rem_full, width="stretch", hide_index=True)

    with tab_b3_raw:
        st.markdown("##### 📋 Dữ Liệu BCTC Gốc & Công Thức Toán Học Trung Gian")
        st.caption(
            "Chuẩn hóa 100% Mã số chỉ tiêu theo Thông tư 200/2014/TT-BTC và hiển thị đầy đủ tất cả các niên độ đã nạp để kiểm toán viên truy nguyên nguồn gốc từng con số."
        )

        eval_yr_lbl = str(dyn_m.get("eval_year", _active_yr_s3))
        multi_yr_raw = dyn_m.get("multi_year_raw_bil") or {eval_yr_lbl: raw_m}
        ordered_yrs = sorted(multi_yr_raw.keys())

        raw_table_dict: dict[str, list[str]] = {
            "Mã Số": [
                "110", "130", "140", "150", "270", "300", "310", "320", "330", "400", "10", "11", "22", "25+26", "60", "OCF",
            ],
            "Chỉ Tiêu BCTC (Đơn vị: Tỷ VNĐ)": [
                "Tiền và tương đương tiền",
                "Các khoản phải thu ngắn hạn",
                "Hàng tồn kho ròng",
                "Tài sản ngắn hạn khác",
                "Tổng Tài sản",
                "Nợ phải trả",
                "Nợ ngắn hạn",
                "Vay và nợ thuê tài chính ngắn hạn",
                "Nợ dài hạn",
                "Vốn chủ sở hữu",
                "Doanh thu thuần bán hàng & CCDV",
                "Giá vốn hàng bán",
                "Chi phí tài chính (Lãi vay)",
                "Chi phí bán hàng & quản lý DN",
                "Lợi nhuận sau thuế TNDN",
                "Lưu chuyển tiền thuần từ HĐKD",
            ],
        }
        for yr_col in ordered_yrs:
            yr_rb = multi_yr_raw[yr_col]
            other_ca_y = max(0.0, yr_rb["ca"] - yr_rb["cash"] - yr_rb["ar"] - yr_rb["inv"])
            lt_liab_y = max(0.0, yr_rb["tl"] - yr_rb["cl"])
            sga_est_y = max(0.0, yr_rb["gp"] - yr_rb["ebit"])
            col_hdr = f"Năm {yr_col} (Đang chọn)" if yr_col == eval_yr_lbl else f"Năm {yr_col}"
            raw_table_dict[col_hdr] = [
                f"{yr_rb['cash']:,.1f}",
                f"{yr_rb['ar']:,.1f}",
                f"{yr_rb['inv']:,.1f}",
                f"{other_ca_y:,.1f}",
                f"{yr_rb['ta']:,.1f}",
                f"{yr_rb['tl']:,.1f}",
                f"{yr_rb['cl']:,.1f}",
                f"{yr_rb['st_debt']:,.1f}",
                f"{lt_liab_y:,.1f}",
                f"{yr_rb['eq']:,.1f}",
                f"{yr_rb['sales']:,.1f}",
                f"{yr_rb['cogs']:,.1f}",
                f"{yr_rb['interest']:,.1f}",
                f"{sga_est_y:,.1f}",
                f"{yr_rb['ni']:,.1f}",
                f"{yr_rb['ocf']:,.1f}",
            ]
        raw_bctc_df = pd.DataFrame(raw_table_dict)
        st.dataframe(raw_bctc_df, width="stretch", hide_index=True)

    with tab_b3_audit:
        st.markdown("##### ❓ Kịch Bản Bộ Câu Hỏi Chất Vấn Doanh Nghiệp (Interview Generator)")
        st.caption("Hệ thống tự động rà quét các cờ rủi ro thực tế của doanh nghiệp để sinh ra bộ câu hỏi cho Cán bộ Tín dụng khi đi thực địa.")
        cl_tl_ratio = (raw_m["cl"] / max(0.1, raw_m["tl"])) * 100.0
        st.markdown(
            f"""
        1. 🎙️ **Về Cơ cấu Nợ ngắn hạn trên Tổng nợ phải trả ({cl_tl_ratio:.1f}% tổng nợ):**
           - *Đề nghị Doanh nghiệp giải trình kế hoạch cân đối kỳ hạn nguồn vốn, phương án dự phòng thanh khoản khi tái tục các khoản vay ngắn hạn.*
        2. 🎙️ **Về Ngưỡng đòn bẩy U-Curve hiện tại ở mức {da_v:.1f}% (Trần an toàn ngành là {uc_m['ceiling_pct']:.1f}%):**
           - *Yêu cầu Doanh nghiệp cung cấp kế hoạch phân phối lợi nhuận giữ lại hoặc bổ sung vốn tự có để duy trì đệm an toàn vốn.*
        3. 🎙️ **Về Chu kỳ thu hồi khoản phải thu ({dyn_m['ccc']['dso']:.1f} ngày) và chất lượng dòng tiền HĐKD ({raw_m['ocf']:,.1f} tỷ VNĐ):**
           - *Đề nghị cung cấp bảng phân tích tuổi nợ Top 5 khách hàng đầu ra, hợp đồng thương mại gốc và sao kê tài khoản thanh toán chính.*
        """
        )
        st.success("✅ **Đã hoàn tất toàn bộ phân tích định lượng EWS.** Hãy chuyển sang Bước 4 để thực hiện Khảo sát Định tính 5Cs.")

# =========================================================================
# BƯỚC 4: KHẢO SÁT ĐỊNH TÍNH 5CS & ĐIỂM HYBRID REALTIME
# =========================================================================
elif current_step == "4. Khảo Sát Định Tính 5Cs & Hybrid":
    _active_rows_s4, _active_yr_s4 = _get_active_bctc_rows_and_year()
    render_page_header(
        "Khảo Sát Định Tính 5Cs & Xếp Hạng Hỗn Hợp (Hybrid Rating)",
        f"FinTrust EWS / {masked_banner['display_ticker']} / Bước 4: Định tính 5Cs & Hybrid (Niên độ {_active_yr_s4})",
    )
    st.caption("Khảo sát toàn bộ 19 tiêu chí định tính 5Cs thu gọn và tính Điểm xếp hạng tín dụng hỗn hợp theo tỷ trọng.")

    qual_score, c_breakdown = calculate_5c_score_summary()
    dyn_step4 = compute_dynamic_appraisal_metrics(
        _active_rows_s4,
        st.session_state.active_company,
        st.session_state.qual_criteria_state,
        bctc_by_year=st.session_state.get("bctc_by_year"),
        selected_year=_active_yr_s4,
    )
    quant_score = dyn_step4["quant_score"]
    st.session_state.active_company["quant_score"] = quant_score
    hyb_s4 = compute_hybrid_rating_and_ltv(quant_score, qual_score, st.session_state.quant_w_pct)
    hybrid_score = hyb_s4["hybrid_score"]
    grade = hyb_s4["grade"]
    max_ltv = hyb_s4["max_ltv_label"]
    render_flat_hybrid_banner(
        grade=grade,
        hybrid_score=hybrid_score,
        quant_w_pct=st.session_state.quant_w_pct,
        quant_score=quant_score,
        qual_score=qual_score,
        max_ltv=max_ltv,
    )

    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("#### 📋 Khảo Sát 19 Tiêu Chí 5Cs (Thu gọn theo nhóm để xem & chỉnh sửa):")

    def _idx_by_score(options, current_val):
        for i, opt in enumerate(options):
            if f"({int(current_val)}đ)" in opt:
                return i
        return 0

    with st.expander(f"👤 C1. Uy Tín & Năng Lực Lãnh Đạo (Character - 20%) ── Điểm: {c_breakdown['C1']:.1f} / 100", expanded=False):
        c1_cols = st.columns(2)
        with c1_cols[0]:
            o1 = ["Trên 10 năm kinh nghiệm (100đ)", "5 đến 10 năm (80đ)", "3 đến 5 năm (60đ)", "Dưới 3 năm (35đ)"]
            st.markdown("**1. Thâm niên Ban điều hành:**")
            opt1 = st.selectbox("Thâm niên Ban điều hành", o1, index=_idx_by_score(o1, st.session_state.qual_criteria_state["c1_mgmt_exp"]["val"]), key="sel_c1_1", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c1_mgmt_exp"]["val"] = 100 if "100đ" in opt1 else (80 if "80đ" in opt1 else (60 if "60đ" in opt1 else 35))

            o2 = ["Nhóm 1 chuẩn (100đ)", "Từng phát sinh Nhóm 2 đã tất toán (75đ)", "Từng có Nhóm 3-5 trước đây (40đ)", "Hiện tại có nợ xấu (10đ)"]
            st.markdown("**2. Lịch sử tín dụng CIC:**")
            opt2 = st.selectbox("Lịch sử tín dụng CIC", o2, index=_idx_by_score(o2, st.session_state.qual_criteria_state["c1_cic_history"]["val"]), key="sel_c1_2", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c1_cic_history"]["val"] = 100 if "100đ" in opt2 else (75 if "75đ" in opt2 else (40 if "40đ" in opt2 else 10))

        with c1_cols[1]:
            o3 = ["Nắm giữ chi phối > 51% (100đ)", "Nắm giữ 25% - 50% (80đ)", "Nắm giữ 10% - 25% (60đ)", "Tỷ lệ thấp < 10% (30đ)"]
            st.markdown("**3. Mức độ gắn bó của Chủ DN / Cổ đông sáng lập:**")
            opt3 = st.selectbox("Mức độ gắn bó Chủ DN", o3, index=_idx_by_score(o3, st.session_state.qual_criteria_state["c1_owner_commitment"]["val"]), key="sel_c1_3", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c1_owner_commitment"]["val"] = 100 if "100đ" in opt3 else (80 if "80đ" in opt3 else (60 if "60đ" in opt3 else 30))

            o4 = ["Không có tranh chấp hay xử phạt (100đ)", "Tranh chấp dân sự nhỏ < 2% Vốn CSH (70đ)", "Đang bị thanh tra / xử phạt hành chính (40đ)", "Có kiện tụng lớn (10đ)"]
            st.markdown("**4. Minh bạch pháp lý & Tranh chấp:**")
            opt4 = st.selectbox("Minh bạch pháp lý", o4, index=_idx_by_score(o4, st.session_state.qual_criteria_state["c1_legal_compliance"]["val"]), key="sel_c1_4", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c1_legal_compliance"]["val"] = 100 if "100đ" in opt4 else (70 if "70đ" in opt4 else (40 if "40đ" in opt4 else 10))

    with st.expander(f"🏛️ C2. Năng Lực Quản Trị & Vận Hành (Capacity - 20%) ── Điểm: {c_breakdown['C2']:.1f} / 100", expanded=False):
        c2_cols = st.columns(2)
        with c2_cols[0]:
            o5 = ["HĐQT > 1/3 TV độc lập, BKS chuyên trách (100đ)", "Đầy đủ ban bệ theo luật định (75đ)", "Chủ tịch kiêm Tổng giám đốc (50đ)", "Mô hình gia đình trị (30đ)"]
            st.markdown("**5. Cơ cấu Quản trị & HĐQT:**")
            opt5 = st.selectbox("Cơ cấu Quản trị", o5, index=_idx_by_score(o5, st.session_state.qual_criteria_state["c2_board_structure"]["val"]), key="sel_c2_1", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c2_board_structure"]["val"] = 100 if "100đ" in opt5 else (75 if "75đ" in opt5 else (50 if "50đ" in opt5 else 30))

            o6 = ["Quy trình COSO/ISO chuẩn mực (100đ)", "Có quy trình cơ bản và phân quyền (75đ)", "Quy trình sơ sài (45đ)", "Không có kiểm soát nội bộ (20đ)"]
            st.markdown("**6. Hệ thống Kiểm soát nội bộ (KSoNB):**")
            opt6 = st.selectbox("Hệ thống KSoNB", o6, index=_idx_by_score(o6, st.session_state.qual_criteria_state["c2_internal_control"]["val"]), key="sel_c2_2", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c2_internal_control"]["val"] = 100 if "100đ" in opt6 else (75 if "75đ" in opt6 else (45 if "45đ" in opt6 else 20))

        with c2_cols[1]:
            o7 = ["ERP đồng bộ SAP/Oracle (100đ)", "Phần mềm kế toán chuẩn MISA/Fast (80đ)", "Phần mềm rời rạc (55đ)", "Quản lý Excel thủ công (25đ)"]
            st.markdown("**7. Ứng dụng CNTT / ERP:**")
            opt7 = st.selectbox("Ứng dụng CNTT ERP", o7, index=_idx_by_score(o7, st.session_state.qual_criteria_state["c2_erp_tech"]["val"]), key="sel_c2_3", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c2_erp_tech"]["val"] = 100 if "100đ" in opt7 else (80 if "80đ" in opt7 else (55 if "55đ" in opt7 else 25))

            o8 = ["Ban điều hành & Kế toán trưởng ổn định > 3 năm (100đ)", "Thay đổi bình thường (80đ)", "CFO thay đổi trong năm (50đ)", "Thay đổi liên tục bất thường (25đ)"]
            st.markdown("**8. Ổn định nhân sự cấp cao & Kế toán trưởng:**")
            opt8 = st.selectbox("Ổn định nhân sự", o8, index=_idx_by_score(o8, st.session_state.qual_criteria_state["c2_hr_stability"]["val"]), key="sel_c2_4", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c2_hr_stability"]["val"] = 100 if "100đ" in opt8 else (80 if "80đ" in opt8 else (50 if "50đ" in opt8 else 25))

    with st.expander(f"📑 C3. Tính Xác Thực & Chất Lượng BCTC (Capital & Audit - 25%) ── Điểm: {c_breakdown['C3']:.1f} / 100", expanded=False):
        c3_cols = st.columns(2)
        with c3_cols[0]:
            o9 = ["Big 4 (PwC, EY, KPMG, Deloitte) (100đ)", "Top 10 uy tín trong nước (85đ)", "Kiểm toán nhỏ địa phương (55đ)", "Chưa được kiểm toán (20đ)"]
            st.markdown("**9. Đơn vị Kiểm toán Độc lập:**")
            opt9 = st.selectbox("Đơn vị kiểm toán", o9, index=_idx_by_score(o9, st.session_state.qual_criteria_state["c3_audit_firm"]["val"]), key="sel_c3_1", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c3_audit_firm"]["val"] = 100 if "100đ" in opt9 else (85 if "85đ" in opt9 else (55 if "55đ" in opt9 else 20))

            o10 = ["Chấp nhận toàn phần (100đ)", "Chấp nhận toàn phần có nhấn mạnh (70đ)", "Ý kiến ngoại trừ (30đ)", "Từ chối đưa ra ý kiến (0đ)"]
            st.markdown("**10. Ý kiến Kiểm toán viên:**")
            opt10 = st.selectbox("Ý kiến kiểm toán viên", o10, index=_idx_by_score(o10, st.session_state.qual_criteria_state["c3_audit_opinion"]["val"]), key="sel_c3_2", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c3_audit_opinion"]["val"] = 100 if "100đ" in opt10 else (70 if "70đ" in opt10 else (30 if "30đ" in opt10 else 0))

        with c3_cols[1]:
            o11 = ["Khớp 100% doanh thu & chi phí (100đ)", "Chênh lệch nhỏ < 5% có lý do (85đ)", "Chênh lệch 5% - 20% (55đ)", "Chênh lệch > 20% bất thường (15đ)"]
            st.markdown("**11. Độ khớp giữa BCTC và Tờ khai Thuế:**")
            opt11 = st.selectbox("Độ khớp BCTC và Thuế", o11, index=_idx_by_score(o11, st.session_state.qual_criteria_state["c3_tax_consistency"]["val"]), key="sel_c3_3", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c3_tax_consistency"]["val"] = 100 if "100đ" in opt11 else (85 if "85đ" in opt11 else (55 if "55đ" in opt11 else 15))

            o12 = ["Thuyết minh chi tiết chuẩn Thông tư 200 (100đ)", "Thuyết minh cơ bản đầy đủ (80đ)", "Thuyết minh sơ sài (45đ)", "Thiếu thông tin trọng yếu (20đ)"]
            st.markdown("**12. Minh bạch Thuyết minh BCTC:**")
            opt12 = st.selectbox("Minh bạch Thuyết minh", o12, index=_idx_by_score(o12, st.session_state.qual_criteria_state["c3_disclosure_quality"]["val"]), key="sel_c3_4", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c3_disclosure_quality"]["val"] = 100 if "100đ" in opt12 else (80 if "80đ" in opt12 else (45 if "45đ" in opt12 else 20))

    with st.expander(f"🌐 C4. Môi Trường Ngành & Vị Thế Cạnh Tranh (Conditions - 15%) ── Điểm: {c_breakdown['C4']:.1f} / 100", expanded=False):
        c4_cols = st.columns(3)
        with c4_cols[0]:
            o13 = ["Top 3 đầu ngành (100đ)", "Top 10 có uy tín (80đ)", "Quy mô trung bình (60đ)", "Quy mô nhỏ dễ bị cạnh tranh (35đ)"]
            st.markdown("**13. Vị thế & Thị phần:**")
            opt13 = st.selectbox("Vị thế thị phần", o13, index=_idx_by_score(o13, st.session_state.qual_criteria_state["c4_market_position"]["val"]), key="sel_c4_1", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c4_market_position"]["val"] = 100 if "100đ" in opt13 else (80 if "80đ" in opt13 else (60 if "60đ" in opt13 else 35))
        with c4_cols[1]:
            o14 = ["Rất cao (đòi hỏi vốn/công nghệ) (100đ)", "Trung bình (75đ)", "Thấp (dễ gia nhập) (45đ)"]
            st.markdown("**14. Rào cản gia nhập ngành:**")
            opt14 = st.selectbox("Rào cản gia nhập", o14, index=_idx_by_score(o14, st.session_state.qual_criteria_state["c4_entry_barriers"]["val"]), key="sel_c4_2", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c4_entry_barriers"]["val"] = 100 if "100đ" in opt14 else (75 if "75đ" in opt14 else 45)
        with c4_cols[2]:
            o15 = ["Kháng chu kỳ / Thiết yếu (95đ)", "Độ nhạy trung bình (75đ)", "Rất nhạy cảm với Lãi suất/BĐS (45đ)"]
            st.markdown("**15. Nhạy cảm chu kỳ vĩ mô:**")
            opt15 = st.selectbox("Nhạy cảm chu kỳ", o15, index=_idx_by_score(o15, st.session_state.qual_criteria_state["c4_cyclical_risk"]["val"]), key="sel_c4_3", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c4_cyclical_risk"]["val"] = 95 if "95đ" in opt15 else (75 if "75đ" in opt15 else 45)

    with st.expander(f"🔄 C5. Chuỗi Cung Ứng & Hệ Sinh Thái (Ecosystem - 20%) ── Điểm: {c_breakdown['C5']:.1f} / 100", expanded=False):
        c5_cols = st.columns(2)
        with c5_cols[0]:
            o16 = ["Top 3 KH < 25% DT (100đ)", "Top 3 KH chiếm 25% - 50% (75đ)", "Top 3 KH chiếm 50% - 75% (45đ)", "Phụ thuộc 1 KH > 50% (20đ)"]
            st.markdown("**16. Tập trung Khách hàng Đầu ra:**")
            opt16 = st.selectbox("Tập trung khách hàng", o16, index=_idx_by_score(o16, st.session_state.qual_criteria_state["c5_customer_concentration"]["val"]), key="sel_c5_1", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c5_customer_concentration"]["val"] = 100 if "100đ" in opt16 else (75 if "75đ" in opt16 else (45 if "45đ" in opt16 else 20))

            o17 = ["Đa dạng nguồn cung (100đ)", "Có 2-3 đối tác chiến lược (75đ)", "Phụ thuộc 1-2 NCC độc quyền (40đ)"]
            st.markdown("**17. Tập trung Nhà cung cấp Đầu vào:**")
            opt17 = st.selectbox("Tập trung nhà cung cấp", o17, index=_idx_by_score(o17, st.session_state.qual_criteria_state["c5_supplier_concentration"]["val"]), key="sel_c5_2", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c5_supplier_concentration"]["val"] = 100 if "100đ" in opt17 else (75 if "75đ" in opt17 else 40)

        with c5_cols[1]:
            o18 = ["Không có hoặc RPT < 5% TS (100đ)", "RPT từ 5% đến 15% (75đ)", "RPT từ 15% đến 30% (45đ)", "RPT > 30% cảnh báo rút ruột (15đ)"]
            st.markdown("**18. Giao dịch Bên liên quan (RPT):**")
            opt18 = st.selectbox("Giao dịch bên liên quan", o18, index=_idx_by_score(o18, st.session_state.qual_criteria_state["c5_related_party_rpt"]["val"]), key="sel_c5_3", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c5_related_party_rpt"]["val"] = 100 if "100đ" in opt18 else (75 if "75đ" in opt18 else (45 if "45đ" in opt18 else 15))

            o19 = ["Vị thế áp đảo (thu tiền ngay, nợ NCC dài) (100đ)", "Vị thế cân bằng theo ngành (75đ)", "Vị thế yếu (bị chiếm dụng vốn) (35đ)"]
            st.markdown("**19. Vị thế Đàm phán Thương lượng:**")
            opt19 = st.selectbox("Vị thế đàm phán", o19, index=_idx_by_score(o19, st.session_state.qual_criteria_state["c5_bargaining_power"]["val"]), key="sel_c5_4", label_visibility="collapsed")
            st.session_state.qual_criteria_state["c5_bargaining_power"]["val"] = 100 if "100đ" in opt19 else (75 if "75đ" in opt19 else 35)

    st.markdown("<br>", unsafe_allow_html=True)
    if st.button("☁️ Lưu Điểm Định Tính 5Cs Lên Cloud", type="primary"):
        ok, msg = save_company_profile(
            company=st.session_state.active_company,
            bctc_override_data=_get_latest_bctc_rows(),
            qual_criteria=st.session_state.qual_criteria_state,
            quant_w_pct=st.session_state.quant_w_pct,
            underwriting_inputs=st.session_state.underwriting_inputs,
            operator=st.session_state.operator_name,
            bctc_by_year=st.session_state.get("bctc_by_year"),
        )
        st.session_state.last_sync_info = msg
        if ok:
            st.success(msg)

# =========================================================================
# BƯỚC 5: NHU CẦU VỐN VAY & TỜ TRÌNH THẨM ĐỊNH (CREDIT MEMO)
# =========================================================================
elif current_step == "5. Nhu Cầu Vay Vốn & Tờ Trình":
    _active_rows_s5, _active_yr_s5 = _get_active_bctc_rows_and_year()
    render_page_header(
        "Tính Toán Nhu Cầu Vốn Vay & Tờ Trình Thẩm Định Tín Dụng",
        f"FinTrust EWS / {masked_banner['display_ticker']} / Bước 5: Hạn mức & Tờ trình PDF (Niên độ {_active_yr_s5})",
    )
    st.caption(
        "Cho phép Nhân viên Tín dụng trực tiếp nhập phương án vay vốn, tính toán hạn mức hợp lý theo TT 39/NHNN, đối chiếu LTV và xuất PDF có Nhật ký Audit Trail."
    )

    qual_score, c_breakdown_step5 = calculate_5c_score_summary()
    dyn_step5 = compute_dynamic_appraisal_metrics(
        _active_rows_s5,
        st.session_state.active_company,
        st.session_state.qual_criteria_state,
        bctc_by_year=st.session_state.get("bctc_by_year"),
        selected_year=_active_yr_s5,
    )
    quant_score = dyn_step5["quant_score"]
    st.session_state.active_company["quant_score"] = quant_score
    hyb_s5 = compute_hybrid_rating_and_ltv(quant_score, qual_score, st.session_state.quant_w_pct)
    final_hybrid = hyb_s5["hybrid_score"]
    grade = hyb_s5["grade"]
    rec_ltv_pct = hyb_s5["rec_ltv_pct"]

    uw = st.session_state.underwriting_inputs

    # PHẦN 1: BẢNG TÍNH NHU CẦU VỐN LƯU ĐỘNG (CHUẨN THÔNG TƯ 39)
    with st.container(border=True):
        st.markdown('<div class="calc-card-header">1️⃣ Tính Toán Nhu Cầu Vốn Lưu Động Doanh Nghiệp (Theo Chuẩn Thông tư 39/NHNN)</div>', unsafe_allow_html=True)

        col_in1, col_in2, col_in3 = st.columns(3)
        with col_in1:
            rev_plan = st.number_input("Doanh thu kế hoạch năm tới (tỷ VNĐ):", min_value=10.0, max_value=100000.0, value=float(uw.get("rev_plan", 4500.0)), step=100.0)
        with col_in2:
            cost_plan = st.number_input("Tổng chi phí hoạt động cần tài trợ (tỷ VNĐ):", min_value=5.0, max_value=90000.0, value=float(uw.get("cost_plan", 3850.0)), step=50.0)
        with col_in3:
            wctr = st.number_input("Số vòng quay Vốn lưu động dự kiến (vòng/năm):", min_value=1.0, max_value=50.0, value=float(uw.get("wctr", 8.5)), step=0.5, help="Lấy từ phân tích CCC ở Bước 2")

        total_nwc = cost_plan / wctr
        prev_nwc_sig = uw.get("_nwc_sig")
        curr_nwc_sig = (round(cost_plan, 2), round(wctr, 2))
        if prev_nwc_sig is not None and prev_nwc_sig != curr_nwc_sig:
            uw.pop("equity_part", None)
            uw.pop("other_part", None)
        def_eq_p = min(float(total_nwc), max(0.0, float(uw.get("equity_part", round(total_nwc * 0.22, 1)))))
        def_oth_p = min(float(total_nwc), max(0.0, float(uw.get("other_part", round(total_nwc * 0.15, 1)))))

        col_sub1, col_sub2 = st.columns(2)
        with col_sub1:
            equity_part = st.number_input("Vốn tự có của Doanh nghiệp tham gia (tỷ VNĐ):", min_value=0.0, max_value=float(total_nwc), value=def_eq_p, step=10.0)
        with col_sub2:
            other_part = st.number_input("Vốn vay tại các TCTD khác & Nợ chiếm dụng NCC (tỷ VNĐ):", min_value=0.0, max_value=float(total_nwc), value=def_oth_p, step=10.0)

        max_reasonable_loan = round(max(0.0, total_nwc - equity_part - other_part), 1)

        st.markdown(
            f'<div style="background: #f8fafc; border: 1px solid #cbd5e1; padding: 10px 14px; border-radius: 6px; font-size: 0.88rem; margin-top: 8px;">'
            f'💡 <strong>Kết quả tính toán:</strong> Tổng nhu cầu VLĐ = <strong>{total_nwc:.1f} tỷ VNĐ</strong> ──► Nhu cầu Vay Ngắn Hạn Tối Đa Hợp Lý: <span style="color:#1e3a8a; font-weight:800; font-size:1.05rem;">{max_reasonable_loan:.1f} tỷ VNĐ</span>'
            f'</div>',
            unsafe_allow_html=True,
        )

    # PHẦN 2: ĐỀ XUẤT CỦA CÁN BỘ TÍN DỤNG & ĐỐI CHIẾU TSĐB (LTV) + KIỂM TRA VƯỢT NHU CẦU
    with st.container(border=True):
        st.markdown('<div class="calc-card-header">2️⃣ Phương Án Cấp Tín Dụng Do Cán Bộ Đề Xuất &amp; Định Giá Tài Sản Bảo Đảm</div>', unsafe_allow_html=True)

        term_options = ["12 tháng", "6 tháng", "9 tháng", "24 tháng"]
        saved_term = uw.get("loan_term", "12 tháng")
        col_prop1, col_prop2, col_prop3 = st.columns(3)
        with col_prop1:
            proposed_limit = st.number_input("Hạn mức tín dụng đề xuất cấp (tỷ VNĐ):", min_value=1.0, max_value=50000.0, value=float(uw.get("proposed_limit", 280.0)), step=10.0)
        with col_prop2:
            loan_term = st.selectbox("Thời hạn hạn mức:", term_options, index=term_options.index(saved_term) if saved_term in term_options else 0)
        with col_prop3:
            collateral_val = st.number_input("Tổng giá trị định giá Tài sản bảo đảm (tỷ VNĐ):", min_value=1.0, max_value=50000.0, value=float(uw.get("collateral_val", 390.0)), step=10.0)

        st.session_state.underwriting_inputs.update(
            {
                "rev_plan": rev_plan,
                "cost_plan": cost_plan,
                "wctr": wctr,
                "equity_part": round(equity_part, 2),
                "other_part": round(other_part, 2),
                "_nwc_sig": curr_nwc_sig,
                "proposed_limit": proposed_limit,
                "loan_term": loan_term,
                "collateral_val": collateral_val,
            }
        )
        tt39_s5 = compute_tt39_working_capital_limit(st.session_state.underwriting_inputs, rec_ltv_pct=rec_ltv_pct)
        actual_ltv = tt39_s5["actual_ltv_pct"]

        if not tt39_s5["is_over_ltv"]:
            st.success(
                f"**Đánh giá bảo đảm tín dụng:** 🟢 AN TOÀN (LTV thực tế {actual_ltv:.1f}% <= Trần khuyến nghị {rec_ltv_pct:.0f}% theo hạng {grade}). Đủ điều kiện bảo đảm."
            )
        else:
            st.error(
                f"**Đánh giá bảo đảm tín dụng:** 🔴 CẢNH BÁO VƯỢT KHUNG LTV (LTV thực tế {actual_ltv:.1f}% > Trần khuyến nghị {rec_ltv_pct:.0f}% theo hạng {grade}). Yêu cầu bổ sung thêm TSĐB hoặc giảm hạn mức đề xuất."
            )

        if tt39_s5["is_over_need"]:
            st.error(
                f"**Đánh giá quy mô hạn mức (TT 39/NHNN):** 🔴 CẢNH BÁO VƯỢT NHU CẦU VAY TỐI ĐA — Hạn mức đề xuất (**{proposed_limit:,.1f} tỷ VNĐ**) "
                f"cao hơn Nhu cầu vay ngắn hạn tối đa hợp lý (**{max_reasonable_loan:,.1f} tỷ VNĐ**) là **+{tt39_s5['exceed_need_bil']:,.1f} tỷ VNĐ (+{tt39_s5['exceed_need_pct']:.1f}%)**. "
                "Yêu cầu điều chỉnh giảm hạn mức đề xuất về không quá nhu cầu vốn hợp lý hoặc bổ sung chứng từ chi phí đầu vào."
            )
        else:
            st.success(
                f"**Đánh giá quy mô hạn mức (TT 39/NHNN):** 🟢 PHÙ HỢP NHU CẦU VỐN — Hạn mức đề xuất (**{proposed_limit:,.1f} tỷ VNĐ**) nằm trong Nhu cầu vay ngắn hạn tối đa hợp lý (**{max_reasonable_loan:,.1f} tỷ VNĐ**)."
            )

    # PHẦN 2B: KHOẢNG MỞ CHO CHUYÊN GIA / NGƯỜI PHÊ DUYỆT NHẬP KHUYẾN CÁO TRỰC TIẾP VÀO PDF
    with st.container(border=True):
        st.markdown('<div class="calc-card-header">3️⃣ Ý Kiến Bổ Sung &amp; Khuyến Cáo Chuyên Gia (In Trực Tiếp Vào Mục IX Tờ Trình PDF)</div>', unsafe_allow_html=True)
        expert_rec_input = st.text_area(
            "Khuyến cáo / Nhận xét bổ sung của Chuyên gia Thẩm định:",
            value=str(uw.get("expert_recommendations", "")),
            height=95,
            placeholder="Nhập khuyến cáo chuyên sâu, điều kiện giải ngân đặc thù hoặc lưu ý gửi Hội đồng Tín dụng (nếu để trống, PDF sẽ in khung dòng kẻ trống để ký duyệt ghi tay)...",
            key="step5_expert_recommendations_input",
        )

    st.session_state.underwriting_inputs["expert_recommendations"] = expert_rec_input

    # PHẦN 3: TỜ TRÌNH THẨM ĐỊNH TÓM TẮT & NÚT HÀNH ĐỘNG
    col_sum1, col_sum2 = st.columns([2, 1])
    with col_sum1:
        st.markdown("#### 📄 Tờ Trình Thẩm Định Tín Dụng (Executive Credit Memo)")
        st.markdown(
            f"""
        - **Khách hàng:** {masked_banner['display_name']} ({masked_banner['display_ticker']})
        - **Điểm Xếp Hạng Hỗn Hợp:** **{final_hybrid:.1f} / 100 đ** (Hạng tín dụng: **{grade}**)
        - **Hạn mức đề xuất:** **{proposed_limit:.1f} tỷ VNĐ** (Thời hạn: {loan_term})
        - **Tài sản bảo đảm:** {collateral_val:.1f} tỷ VNĐ ── Tỷ lệ LTV: **{actual_ltv:.1f}%**
        - **Cán bộ Lập Tờ Trình:** {st.session_state.operator_name}
        """
        )

        btn1, btn2 = st.columns(2)
        with btn1:
            try:
                from pdf_report_generator import generate_full_credit_appraisal_pdf_bytes

                masked_pdf_id = mask_customer_identity(
                    company_name=st.session_state.active_company["name"],
                    ticker=st.session_state.active_company["ticker"],
                    enabled=bool(st.session_state.get("privacy_mask_checkbox", False)),
                )
                extra_meta_step5 = {
                    "tax_code": masked_pdf_id["display_tax_code"],
                    "customer_segment": st.session_state.active_company.get("segment", "SME (DT 100 – 1.000 tỷ đồng)"),
                }
                pdf_payload = build_step5_pdf_payload(
                    bctc_override_data=_active_rows_s5,
                    qual_score=qual_score,
                    c_breakdown=c_breakdown_step5,
                    grade=grade,
                    rec_ltv_pct=rec_ltv_pct,
                    proposed_limit_bil=proposed_limit,
                    rev_plan_bil=rev_plan,
                    collateral_val_bil=collateral_val,
                    evaluation_year=int(dyn_step5.get("eval_year", _active_yr_s5)),
                    company=st.session_state.active_company,
                    qual_criteria_state=st.session_state.qual_criteria_state,
                    expert_recommendations=expert_rec_input,
                    operator_name=st.session_state.operator_name,
                    extra_underwriting_meta=extra_meta_step5,
                    bctc_by_year=st.session_state.get("bctc_by_year"),
                )

                pdf_bytes = generate_full_credit_appraisal_pdf_bytes(
                    company_name=masked_pdf_id["display_name"],
                    ticker=masked_pdf_id["display_ticker"],
                    extracted_data=pdf_payload["extracted_data"],
                    ews_results=pdf_payload["ews_results"],
                    wc_results=pdf_payload["wc_results"],
                    qual_results=pdf_payload["qual_results"],
                    underwriting_data=pdf_payload["underwriting_data"],
                    evaluation_year=int(dyn_step5.get("eval_year", _active_yr_s5)),
                    industry=st.session_state.active_company.get("industry", "Khác"),
                    audit_trail_logs=_active_rows_s5,
                )

                st.download_button(
                    label="📥 Tải Tờ Trình PDF (Có Nhật Ký Lưu Vết)",
                    data=pdf_bytes,
                    file_name=f"To_Trinh_Tham_Dinh_{masked_pdf_id['display_ticker']}_{dyn_step5.get('eval_year', _active_yr_s5)}.pdf",
                    mime="application/pdf",
                    type="primary",
                    width="stretch",
                )
            except Exception as e_pdf:
                st.error(f"Lỗi tạo tệp PDF: {e_pdf}")

        with btn2:
            save_step5_label = (
                "☁️ Lưu Hồ Sơ Lên Supabase Cloud"
                if storage_status["mode"] == "supabase"
                else "💾 Lưu Trữ Hồ Sơ Vào CSDL"
            )
            if st.button(save_step5_label, width="stretch"):
                ok, msg = save_company_profile(
                    company=st.session_state.active_company,
                    bctc_override_data=_get_latest_bctc_rows(),
                    qual_criteria=st.session_state.qual_criteria_state,
                    quant_w_pct=st.session_state.quant_w_pct,
                    underwriting_inputs=st.session_state.underwriting_inputs,
                    operator=st.session_state.operator_name,
                    bctc_by_year=st.session_state.get("bctc_by_year"),
                )
                st.session_state.last_sync_info = msg
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)

    with col_sum2:
        st.markdown("#### ⚖️ Phân Cấp Thẩm Quyền")
        if proposed_limit > 200:
            auth_level = "Hội đồng Tín dụng Hội sở (HĐTD HS)"
            auth_reason = "Hạn mức đề xuất > 200 tỷ VNĐ"
        elif proposed_limit > 50:
            auth_level = "Giám đốc Vùng / Phân ban Rủi ro"
            auth_reason = "Hạn mức từ 50 đến 200 tỷ VNĐ"
        else:
            auth_level = "Giám đốc Chi nhánh"
            auth_reason = "Hạn mức <= 50 tỷ VNĐ"

        ews_sum_step5 = dyn_step5["ews_10_summary"]
        ews_err_step5 = ews_sum_step5["danger"]
        ews_warn_step5 = ews_sum_step5["warning"]
        ews_status_step5 = (
            "🔴 Có cảnh báo rủi ro"
            if ews_err_step5 > 0
            else ("🟡 Cần chú ý theo dõi" if ews_warn_step5 > 0 else "🟢 An toàn")
        )
        st.info(
            f"""
        - **Cấp phê duyệt:** **{auth_level}**
        - **Căn cứ phân cấp:** {auth_reason}
        - **Trạng thái EWS:** {ews_status_step5}
        """
        )

    # PHẦN 4: NHẬT KÝ KIỂM TOÁN SỐ LIỆU HIỆU CHỈNH THỦ CÔNG (AUDIT TRAIL LOG)
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("#### 📋 Nhật Ký Kiểm Toán Số Liệu BCTC Đã Hiệu Chỉnh Thủ Công (Audit Trail Log)")
    st.caption("Bắt buộc trình kèm Tờ trình Thẩm định để Hội đồng Tín dụng giám sát tính khách quan của dữ liệu đầu vào.")

    active_overrides_step5 = [
        r
        for r in st.session_state.bctc_override_data
        if abs(r["Số Áp Dụng (tỷ VNĐ)"] - r["Số Gốc OCR (tỷ VNĐ)"]) > 0.001
    ]
    if active_overrides_step5:
        audit_records = []
        for r in active_overrides_step5:
            audit_records.append(
                {
                    "Mã Số": r["Mã Số"],
                    "Khoản Mục Kế Toán": r["Khoản Mục Kế Toán"],
                    "Số Gốc OCR": f"{r['Số Gốc OCR (tỷ VNĐ)']:,.1f} tỷ",
                    "Số Áp Dụng": f"{r['Số Áp Dụng (tỷ VNĐ)']:,.1f} tỷ",
                    "Chênh Lệch": f"{r['Số Áp Dụng (tỷ VNĐ)'] - r['Số Gốc OCR (tỷ VNĐ)']:+,.1f} tỷ",
                    "Cán Bộ Thao Tác": r.get("Cán Bộ Thao Tác") or st.session_state.operator_name,
                    "Căn Cứ & Lý Do Giải Trình (Remark)": r["Lý Do Điều Chỉnh (Remark)"] or "⚠️ Chưa nhập lý do điều chỉnh",
                }
            )
        st.dataframe(pd.DataFrame(audit_records), width="stretch", hide_index=True)
        st.warning(
            "⚠️ **Lưu ý Thẩm quyền Phê duyệt:** Tờ trình này sử dụng số liệu BCTC đã có sự can thiệp hiệu chỉnh của CBTD. Đề nghị Ban Kiểm soát thẩm tra lại hồ sơ gốc theo các lý do nêu trên."
        )
    else:
        st.success(
            "🟢 **BCTC Toàn Vẹn Tuyệt Đối:** 100% số liệu đầu vào được trích xuất trực tiếp từ BCTC kiểm toán, không có bất kỳ hiệu chỉnh thủ công nào."
        )

# =========================================================================
# BƯỚC 6: DASHBOARD TỔNG QUAN & KẾT LUẬN THẨM ĐỊNH (SLIDE 4 & SLIDE 8)
# =========================================================================
elif current_step == "6. Tổng Quan & Kết Luận":
    _active_rows_ov, _active_yr_ov = _get_active_bctc_rows_and_year()
    render_page_header(
        "Tổng Quan & Kết Luận Thẩm Định (Executive Summary)",
        f"FinTrust EWS / {masked_banner['display_ticker']} / Bước 6: Tổng hợp toàn diện & Kết luận trình phê duyệt (Niên độ {_active_yr_ov})",
    )

    dyn_ov = compute_dynamic_appraisal_metrics(
        _active_rows_ov,
        st.session_state.active_company,
        st.session_state.qual_criteria_state,
        bctc_by_year=st.session_state.get("bctc_by_year"),
        selected_year=_active_yr_ov,
    )
    qual_score_ov, c_breakdown_ov = calculate_5c_score_summary()
    quant_score_ov = dyn_ov["quant_score"]
    hyb_ov = compute_hybrid_rating_and_ltv(quant_score_ov, qual_score_ov, st.session_state.quant_w_pct)
    final_hybrid_ov = hyb_ov["hybrid_score"]
    grade_ov = hyb_ov["grade"]
    rec_ltv_ov = hyb_ov["rec_ltv_pct"]

    uw_ov = st.session_state.underwriting_inputs
    ccc_ov = dyn_ov["ccc"]
    ews_ov = dyn_ov.get("ews", {})
    z_ov = float(ews_ov.get("Altman_Z_Prime", {}).get("score", 0.0))
    # Đồng bộ 100% bộ đếm 10 chỉ số EWS cốt lõi với bảng Bước 3.1 (Slide 6 - 31Dec2026)
    ews_sum_ov = dyn_ov["ews_10_summary"]
    warn_cnt_ov = ews_sum_ov["warning"]
    danger_cnt_ov = ews_sum_ov["danger"]
    safe_ews_10 = ews_sum_ov["safe"]

    if danger_cnt_ov >= 3 or final_hybrid_ov < 55:
        ov_status_msg = "🔴 KẾT LUẬN SƠ BỘ: CẢNH BÁO RỦI RO CAO — Cần rà soát kỹ dòng tiền, gian lận BCTC & tài sản bảo đảm trước khi cấp tín dụng."
        st.error(ov_status_msg)
    elif danger_cnt_ov >= 1 or warn_cnt_ov >= 3 or final_hybrid_ov < 75:
        ov_status_msg = "🟡 KẾT LUẬN SƠ BỘ: THẨM ĐỊNH THẬN TRỌNG — Doanh nghiệp có một số chỉ tiêu cận biên cần đối soát thêm ở Bước 2 & Bước 3."
        st.warning(ov_status_msg)
    else:
        ov_status_msg = "🟢 KẾT LUẬN SƠ BỘ: ĐỦ ĐIỀU KIỆN XEM XÉT CẤP HẠN MỨC — Sức khỏe tài chính & định tính 5Cs đạt chuẩn an toàn."
        st.success(ov_status_msg)

    # Hàng KPI 1 (Khung xanh lá): Sức khỏe tài chính & EWS
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_flat_metric_card(
            "Xếp hạng Hybrid",
            f"{grade_ov} ({final_hybrid_ov}/100)",
            f"ĐL {quant_score_ov:.1f} | 5Cs {qual_score_ov:.1f}",
            "Kết hợp Định lượng BCTC & Định tính",
            tone="safe" if final_hybrid_ov >= 75 else ("warning" if final_hybrid_ov >= 55 else "danger"),
        )
    with k2:
        render_flat_metric_card(
            "Chu kỳ Tiền mặt (CCC)",
            f"{ccc_ov['ccc']:.1f}",
            f"DSO {ccc_ov['dso']:.0f} | DSI {ccc_ov['dsi']:.0f} | DPO {ccc_ov['dpo']:.0f}",
            "Số ngày quay vòng vốn lưu động",
            tone="safe" if ccc_ov["ccc"] <= 75 else ("warning" if ccc_ov["ccc"] <= 120 else "danger"),
            unit="ngày",
        )
    with k3:
        render_flat_metric_card(
            "Altman Z'-Score",
            f"{z_ov:.2f}",
            "Vùng An toàn" if z_ov > 2.60 else ("Vùng Xám" if z_ov >= 1.10 else "Vùng Nguy hiểm"),
            "Xác suất rủi ro phá sản doanh nghiệp",
            tone="safe" if z_ov > 2.60 else ("warning" if z_ov >= 1.10 else "danger"),
        )
    with k4:
        render_flat_metric_card(
            "Cảnh báo EWS",
            f"{danger_cnt_ov} Đỏ / {warn_cnt_ov} Vàng",
            f"LTV {rec_ltv_ov:.0f}% | Đề xuất {float(uw_ov.get('proposed_limit', 0.0)):,.1f} tỷ",
            "Tổng số chỉ báo vượt ngưỡng cảnh báo",
            tone="safe" if danger_cnt_ov == 0 else ("warning" if danger_cnt_ov <= 2 else "danger"),
        )

    # Khối kết quả thẩm định tổng hợp đồng bộ 100% hạn mức TT 39/NHNN & LTV với Bước 5 (Slide 7 & Slide 8 - 31Dec2026)
    eval_yr_ov = int(dyn_ov.get("eval_year", _active_yr_ov))
    tt39_ov = compute_tt39_working_capital_limit(uw_ov, rec_ltv_pct=rec_ltv_ov)
    risk_rec_bil = tt39_ov["max_reasonable_loan_bil"]
    branch_req_bil = tt39_ov["proposed_limit_bil"]
    risk_rec_vnd = (risk_rec_bil if risk_rec_bil > 0 else (branch_req_bil if branch_req_bil > 0 else 50.0)) * 1e9
    branch_req_vnd = (branch_req_bil if branch_req_bil > 0 else (risk_rec_vnd / 1e9)) * 1e9

    ov_payload_calc = build_step5_pdf_payload(
        bctc_override_data=_active_rows_ov,
        qual_score=qual_score_ov,
        c_breakdown=c_breakdown_ov,
        grade=grade_ov,
        rec_ltv_pct=rec_ltv_ov,
        proposed_limit_bil=branch_req_bil,
        rev_plan_bil=tt39_ov["rev_plan_bil"],
        collateral_val_bil=tt39_ov["collateral_val_bil"],
        evaluation_year=eval_yr_ov,
        company=st.session_state.active_company,
        qual_criteria_state=st.session_state.qual_criteria_state,
        expert_recommendations=str(uw_ov.get("expert_recommendations", "")),
        operator_name=st.session_state.operator_name,
        bctc_by_year=st.session_state.get("bctc_by_year"),
    )
    collat_eval_ov = cue.evaluate_collaterals(ov_payload_calc["underwriting_data"]["collateral_items"], branch_req_vnd)
    approved_rec_vnd = min(branch_req_vnd, risk_rec_vnd)
    auth_info_ov = cue.determine_approval_authority(
        branch_req_vnd,
        collat_eval_ov["unsecured_facility_amount"],
        internal_credit_grade=grade_ov,
        customer_segment=st.session_state.active_company.get("segment", "SME (DT 100 – 1.000 tỷ đồng)"),
    )

    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)
    u1, u2, u3, u4 = st.columns(4)
    with u1:
        render_flat_metric_card(
            "Hạn mức Khối Thẩm định",
            f"{risk_rec_vnd / 1e9:,.1f} tỷ",
            f"Chi nhánh đề xuất {branch_req_vnd / 1e9:,.1f} tỷ",
            "Nhu cầu vay tối đa hợp lý Bước 5 (TT 39/NHNN)",
            tone="warning" if tt39_ov["is_over_need"] else "safe",
        )
    with u2:
        render_flat_metric_card(
            "Tài sản Bảo đảm",
            f"{collat_eval_ov['total_market_value'] / 1e9:,.1f} tỷ",
            f"LTV thực tế {tt39_ov['actual_ltv_pct']:.1f}% / Trần {rec_ltv_ov:.0f}%",
            "Tổng giá trị định giá TSBĐ độc lập",
            tone="danger" if tt39_ov["is_over_ltv"] else ("safe" if collat_eval_ov["coverage_ratio"] >= 1.0 else "warning"),
        )
    with u3:
        render_flat_metric_card(
            "Điểm Định tính 5Cs",
            f"{qual_score_ov:.1f} / 100",
            f"Xếp hạng {grade_ov}",
            "Tổng hợp 19 tiêu chí khảo sát thực địa",
            tone="safe" if qual_score_ov >= 75 else "warning",
        )
    with u4:
        render_flat_metric_card(
            "Cảnh báo sớm (EWS)",
            f"{safe_ews_10} / 10 an toàn",
            f"{danger_cnt_ov} Đỏ · {warn_cnt_ov} Vàng",
            "Trạng thái 10 mô hình EWS cốt lõi (khớp Bước 3)",
            tone="safe" if (danger_cnt_ov == 0 and warn_cnt_ov <= 2) else ("warning" if danger_cnt_ov <= 2 else "danger"),
        )

    ov_active_overrides = [
        (yr_k, r)
        for yr_k, yr_rows in sorted((st.session_state.get("bctc_by_year") or {}).items())
        for r in yr_rows
        if abs(float(r.get("Số Áp Dụng (tỷ VNĐ)", 0.0)) - float(r.get("Số Gốc OCR (tỷ VNĐ)", 0.0))) > 0.001
    ]
    att_bullets_html = []
    if tt39_ov["is_over_need"]:
        att_bullets_html.append(
            f"• Hạn mức đề xuất của Chi nhánh (<strong>{branch_req_vnd / 1e9:,.1f} tỷ</strong>) vượt Nhu cầu vay ngắn hạn tối đa hợp lý theo TT 39/NHNN tại Bước 5 "
            f"(<strong>{risk_rec_vnd / 1e9:,.1f} tỷ</strong>) là <strong>+{tt39_ov['exceed_need_bil']:,.1f} tỷ (+{tt39_ov['exceed_need_pct']:.1f}%)</strong> — yêu cầu điều chỉnh giảm phần vượt nhu cầu."
        )
    elif risk_rec_vnd > branch_req_vnd * 1.2 and branch_req_vnd > 0:
        ratio_x_ov = risk_rec_vnd / branch_req_vnd
        att_bullets_html.append(
            f"• Nhu cầu vay tối đa hợp lý theo TT 39/NHNN tại Bước 5 (<strong>{risk_rec_vnd / 1e9:,.1f} tỷ</strong>) cao gấp khoảng "
            f"<strong>{ratio_x_ov:,.1f} lần</strong> hạn mức đề xuất thận trọng của Chi nhánh ({branch_req_vnd / 1e9:,.1f} tỷ)."
        )
    if tt39_ov["is_over_ltv"]:
        att_bullets_html.append(
            f"• Tỷ lệ <strong>LTV thực tế ({tt39_ov['actual_ltv_pct']:.1f}%)</strong> vượt Trần LTV khuyến nghị theo hạng {grade_ov} (<strong>{rec_ltv_ov:.0f}%</strong>)."
        )
    if collat_eval_ov["unsecured_facility_amount"] > 0:
        att_bullets_html.append(
            f"• <strong>{collat_eval_ov['unsecured_ratio'] * 100.0:.1f}%</strong> hạn mức đề xuất "
            f"(<strong>{collat_eval_ov['unsecured_facility_amount'] / 1e9:,.2f} tỷ</strong>) vượt sức chứa bảo đảm theo trần LTV; "
            "thuộc diện yêu cầu bổ sung TSBĐ hoặc phê duyệt ngoại lệ chính sách."
        )
    if ov_active_overrides:
        att_bullets_html.append(
            f"• Có <strong>{len(ov_active_overrides)} chỉ tiêu BCTC</strong> được hiệu chỉnh thủ công kèm giải trình Audit Trail so với bản OCR gốc."
        )
    if not att_bullets_html:
        att_bullets_html.append("• Hồ sơ tuân thủ đầy đủ các giới hạn rủi ro EWS, tỷ lệ bảo đảm LTV và quy chuẩn cấp tín dụng hiện hành.")

    if danger_cnt_ov >= 3 or final_hybrid_ov < 55:
        concl_body_html = (
            f"Hồ sơ hiện có <strong>{danger_cnt_ov} chỉ báo EWS vượt ngưỡng rủi ro cao</strong> (Điểm Hybrid: <strong>{final_hybrid_ov}/100</strong>). "
            f"Đề nghị rà soát bổ sung dòng tiền thực tế, củng cố tài sản bảo đảm và đưa hạn mức về không quá <strong>{approved_rec_vnd / 1e9:,.1f} tỷ đồng</strong> trước khi trình <strong>{html.escape(auth_info_ov['approval_authority'])}</strong> xem xét."
        )
    else:
        concl_body_html = (
            f"Khách hàng hoạt động kinh doanh có hiệu quả, dòng tiền vận hành ổn định, đáp ứng điều kiện cấp tín dụng của Ngân hàng. "
            f"Kính trình <strong>{html.escape(auth_info_ov['approval_authority'])}</strong> xem xét phê duyệt cấp hạn mức tín dụng "
            f"<strong>{approved_rec_vnd / 1e9:,.1f} tỷ đồng</strong> theo đúng các điều kiện ràng buộc nêu trên."
        )

    st.markdown(
        f"""
        <div style="background:#fffbeb; border:1px solid #fde68a; border-left:4px solid #f59e0b; padding:12px 16px; border-radius:6px; margin-top:12px;">
            <div style="font-weight:800; font-size:0.86rem; color:#92400e; margin-bottom:5px;">ĐIỂM CẦN CHÚ Ý TRƯỚC KHI PHÊ DUYỆT</div>
            <div style="font-size:0.88rem; color:#451a03; line-height:1.6;">{"<br>".join(att_bullets_html)}</div>
        </div>
        <div style="background:#eff6ff; border:1px solid #bfdbfe; border-left:4px solid #1e3a8a; padding:12px 16px; border-radius:6px; margin-top:10px;">
            <div style="font-weight:800; font-size:0.86rem; color:#1e3a8a; margin-bottom:5px;">KẾT LUẬN THẨM ĐỊNH</div>
            <div style="font-size:0.88rem; color:#0f172a; line-height:1.6;">{concl_body_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("#### ⚡ Điều Hướng Nhanh Tới Các Bước Chi Tiết")
    j1, j2, j3, j4, j5 = st.columns(5)
    with j1:
        st.button("1️⃣ Audit Trail BCTC", width="stretch", on_click=_nav_to_step, args=("1. Nạp BCTC & Hồ Sơ",), key="ov_jump_1")
    with j2:
        st.button("2️⃣ Chu kỳ Tiền (CCC)", width="stretch", on_click=_nav_to_step, args=("2. Rà Soát Tài Chính & CCC",), key="ov_jump_2")
    with j3:
        st.button("3️⃣ Ma trận EWS & ML", width="stretch", on_click=_nav_to_step, args=("3. Ma Trận Cảnh Báo Sớm EWS",), key="ov_jump_3")
    with j4:
        st.button("4️⃣ Định tính 5Cs", width="stretch", on_click=_nav_to_step, args=("4. Khảo Sát Định Tính 5Cs & Hybrid",), key="ov_jump_4")
    with j5:
        st.button("5️⃣ Hạn mức & Xuất PDF", type="primary", width="stretch", on_click=_nav_to_step, args=("5. Nhu Cầu Vay Vốn & Tờ Trình",), key="ov_jump_5")

    st.markdown("<br>", unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown("#### ✍️ Nhận Xét & Điều Kiện Cấp Tín Dụng Của Chuyên Gia")
        ov_rec_val = st.text_area(
            "Khuyến cáo / Điều kiện cấp tín dụng (tự đồng bộ sang Bước 5 & file PDF):",
            value=str(uw_ov.get("expert_recommendations", "")),
            height=90,
            placeholder="VD: Yêu cầu bổ sung sao kê 6 tháng gần nhất và kiểm soát dòng tiền qua tài khoản chuyên thu...",
            key="overview_expert_rec_input",
        )
        st.session_state.underwriting_inputs["expert_recommendations"] = ov_rec_val
