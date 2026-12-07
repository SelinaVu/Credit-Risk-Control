"""Design Tokens & Theme System cho FinTrust EWS (Phương án B: Banking Navy + Flat Able).
Định nghĩa hệ màu ngân hàng, Flat Card viền nhấn trên 3px, Dark Sidebar và phân cấp thị giác chuẩn SaaS.
"""

FINTRUST_THEME = {
    # Bảng màu chủ đạo (Banking Navy + Flat Able)
    "primary": "#1e3a8a",          # Navy Blue - Chuẩn mực ngân hàng
    "primary_dark": "#0f172a",     # Deep Slate Navy - Topbar & tiêu đề đậm
    "primary_light": "#3b82f6",    # Blue accent
    "sidebar_bg": "#1e293b",       # Dark Slate Sidebar (kiểu Flat Able)
    "sidebar_user_bg": "#293548",  # Khối hồ sơ người dùng trên sidebar
    "canvas_bg": "#f1f5f9",        # Nền tổng thể xám nhạt
    "card_bg": "#ffffff",          # Nền thẻ trắng tinh
    "secondary": "#0f172a",
    "bg_subtle": "#f8fafc",
    "border": "#e2e8f0",

    # Hệ màu cảnh báo rủi ro (Semantic Matrix)
    "risk_safe": "#10b981",
    "risk_safe_bg": "#dcfce7",
    "risk_warning": "#f59e0b",
    "risk_warning_bg": "#fef3c7",
    "risk_danger": "#ef4444",
    "risk_danger_bg": "#fee2e2",
    "risk_info": "#0284c7",
    "risk_info_bg": "#dbeafe",
    "risk_neutral": "#64748b",
}

CUSTOM_CSS = """
<style>
    /* 1. Global Font & Tabular Numbers */
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=IBM+Plex+Mono:wght@400;500;600&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }

    .stApp {
        background-color: #f1f5f9;
    }

    .tabular-nums, .mono-val {
        font-family: 'IBM Plex Mono', monospace;
        font-variant-numeric: tabular-nums;
    }

    /* 2. Dark Sidebar (Flat Able Banking Navy Style) */
    [data-testid="stSidebar"] {
        background-color: #1e293b !important;
        border-right: 1px solid #0f172a;
    }
    [data-testid="stSidebar"] * {
        color: #e2e8f0;
    }
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3,
    [data-testid="stSidebar"] strong {
        color: #ffffff !important;
    }
    [data-testid="stSidebar"] .stCaption,
    [data-testid="stSidebar"] small {
        color: #94a3b8 !important;
    }
    [data-testid="stSidebar"] hr {
        border-color: rgba(255, 255, 255, 0.12) !important;
    }
    [data-testid="stSidebar"] input {
        background-color: #0f172a !important;
        color: #f8fafc !important;
        border: 1px solid #334155 !important;
    }
    [data-testid="stSidebar"] button {
        background-color: #293548 !important;
        color: #f8fafc !important;
        border: 1px solid #334155 !important;
    }
    [data-testid="stSidebar"] button:hover {
        background-color: #1e3a8a !important;
        border-color: #3b82f6 !important;
    }
    /* Đảm bảo độ tương phản cao cho hộp thông báo (st.info / st.success / st.warning) trong Dark Sidebar */
    [data-testid="stSidebar"] [data-testid="stAlertContainer"],
    [data-testid="stSidebar"] [data-baseweb="notification"] {
        background-color: #0f172a !important;
        border: 1px solid #334155 !important;
        border-left: 3px solid #38bdf8 !important;
        border-radius: 6px !important;
    }
    [data-testid="stSidebar"] [data-testid="stAlertContainer"] *,
    [data-testid="stSidebar"] [data-baseweb="notification"] * {
        color: #f1f5f9 !important;
    }
    .sidebar-weight-pill {
        font-size: 0.8rem;
        background: #0f172a;
        border: 1px solid #334155;
        color: #e2e8f0 !important;
        padding: 7px 10px;
        border-radius: 6px;
    }
    .sidebar-status-active {
        background: #0f172a;
        border: 1px solid #1e3a8a;
        border-left: 3px solid #10b981;
        border-radius: 6px;
        padding: 9px 11px;
        font-size: 0.82rem;
        color: #f8fafc !important;
        margin-bottom: 8px;
        line-height: 1.4;
    }
    .sidebar-status-empty {
        background: #0f172a;
        border: 1px solid #334155;
        border-left: 3px solid #38bdf8;
        border-radius: 6px;
        padding: 9px 11px;
        font-size: 0.8rem;
        color: #cbd5e1 !important;
        margin-bottom: 8px;
        line-height: 1.4;
    }

    .sidebar-user-block {
        background: #293548;
        border-left: 3px solid #38bdf8;
        border-radius: 6px;
        padding: 10px 12px;
        margin-bottom: 12px;
    }
    .sidebar-section-label {
        font-size: 0.7rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #60a5fa !important;
        margin: 10px 0 4px 0;
    }

    /* 3. Topbar Header (Deep Slate Navy) */
    .fintrust-topbar {
        background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
        padding: 0.95rem 1.4rem;
        border-radius: 6px;
        color: white;
        margin-bottom: 1rem;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.8rem;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.16);
    }
    .fintrust-brand {
        font-size: 1.2rem;
        font-weight: 800;
        letter-spacing: -0.01em;
        display: flex;
        align-items: center;
        gap: 0.55rem;
        color: #ffffff;
    }
    .fintrust-subbrand {
        font-size: 0.8rem;
        color: #93c5fd;
        margin-top: 0.15rem;
    }

    /* 4. Page Header & Breadcrumb (Flat Able) */
    .flat-page-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.6rem;
        margin-bottom: 0.9rem;
    }
    .flat-page-title {
        font-size: 1.15rem;
        font-weight: 700;
        color: #0f172a;
        margin: 0;
    }
    .flat-breadcrumb {
        font-size: 0.78rem;
        color: #64748b;
        margin-top: 2px;
    }

    /* 5. Company Strip Banner */
    .company-strip {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-left: 4px solid #1e3a8a;
        border-radius: 4px;
        padding: 0.75rem 1.15rem;
        margin-bottom: 1rem;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.8rem;
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.04);
    }
    .company-strip-empty {
        background: #ffffff;
        border: 1px dashed #94a3b8;
        border-left: 4px solid #64748b;
        border-radius: 4px;
        padding: 0.75rem 1.15rem;
        margin-bottom: 1rem;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.6rem;
        color: #475569;
    }

    /* 6. Flat Able Card System (3px Top Accent Border) */
    .flat-card, .metric-box, .calc-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-top: 3px solid #1e3a8a;
        border-radius: 4px;
        padding: 1rem 1.2rem;
        margin-bottom: 1rem;
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.04);
    }
    .flat-card-safe { border-top-color: #10b981 !important; }
    .flat-card-warning { border-top-color: #f59e0b !important; }
    .flat-card-danger { border-top-color: #ef4444 !important; }
    .flat-card-info { border-top-color: #3b82f6 !important; }

    .flat-card-header, .calc-card-header {
        font-size: 0.92rem;
        font-weight: 700;
        color: #0f172a;
        margin-bottom: 0.8rem;
        border-bottom: 1px solid #e2e8f0;
        padding-bottom: 0.45rem;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }

    /* Native st.container(border=True) polish */
    [data-testid="stVerticalBlockBorderWrapper"] {
        background-color: #ffffff;
        border-top: 3px solid #1e3a8a !important;
        border-radius: 4px !important;
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.04);
    }

    /* 7. Metric Typography & Badges */
    .metric-title {
        font-size: 0.74rem;
        font-weight: 700;
        text-transform: uppercase;
        color: #64748b;
        letter-spacing: 0.04em;
        margin-bottom: 0.3rem;
    }
    .metric-val {
        font-size: 1.55rem;
        font-weight: 700;
        color: #0f172a;
        line-height: 1.2;
        font-family: 'IBM Plex Mono', monospace;
        font-variant-numeric: tabular-nums;
    }
    .metric-desc {
        font-size: 0.76rem;
        color: #64748b;
        margin-top: 0.35rem;
    }

    .badge-pill {
        display: inline-block;
        padding: 0.18rem 0.55rem;
        border-radius: 4px;
        font-size: 0.74rem;
        font-weight: 700;
        margin-top: 0.35rem;
    }
    .badge-safe { background: #dcfce7; color: #15803d; border: 1px solid #bbf7d0; }
    .badge-warning { background: #fef3c7; color: #b45309; border: 1px solid #fde68a; }
    .badge-danger { background: #fee2e2; color: #b91c1c; border: 1px solid #fecaca; }
    .badge-cloud { background: #dbeafe; color: #1d4ed8; border: 1px solid #bfdbfe; }
    .badge-navy { background: #e0e7ff; color: #1e3a8a; border: 1px solid #c7d2fe; }

    /* 8. Flat Able 2x2 Stat Grid Card */
    .flat-stat-2x2 {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-top: 3px solid #1e3a8a;
        border-radius: 4px;
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.04);
        display: grid;
        grid-template-columns: 1fr 1fr;
        overflow: hidden;
    }
    .flat-stat-cell {
        padding: 0.85rem 1rem;
        border-right: 1px solid #e2e8f0;
        border-bottom: 1px solid #e2e8f0;
    }
    .flat-stat-cell:nth-child(2n) { border-right: none; }
    .flat-stat-cell:nth-child(n+3) { border-bottom: none; }
    .flat-stat-label {
        font-size: 0.72rem;
        font-weight: 700;
        text-transform: uppercase;
        color: #64748b;
        letter-spacing: 0.04em;
    }
    .flat-stat-num {
        font-size: 1.35rem;
        font-weight: 700;
        margin: 0.15rem 0;
        font-family: 'IBM Plex Mono', monospace;
        font-variant-numeric: tabular-nums;
    }
    .flat-stat-sub {
        font-size: 0.74rem;
        color: #64748b;
    }

    /* 9. Flat Able Summary Card with 3-Column Navy Footer */
    .flat-summary-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-top: 3px solid #1e3a8a;
        border-radius: 4px;
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.04);
        overflow: hidden;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        height: 100%;
    }
    .flat-summary-body {
        padding: 0.9rem 1.1rem;
    }
    .flat-footer-3col {
        background: #1e3a8a;
        color: #ffffff;
        display: grid;
        grid-template-columns: repeat(3, 1fr);
        text-align: center;
        padding: 0.55rem 0.5rem;
    }
    .flat-footer-val {
        font-size: 1rem;
        font-weight: 700;
        font-family: 'IBM Plex Mono', monospace;
    }
    .flat-footer-lbl {
        font-size: 0.72rem;
        color: #bfdbfe;
    }

    /* 10. Flat Able Horizontal Hybrid Banner */
    .flat-hybrid-banner {
        background: linear-gradient(135deg, #1e3a8a 0%, #0f172a 100%);
        color: #ffffff;
        border-radius: 4px;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.14);
        display: flex;
        align-items: stretch;
        overflow: hidden;
        margin-bottom: 1rem;
    }
    .flat-hybrid-grade-rail {
        background: #172554;
        padding: 1rem 1.35rem;
        display: flex;
        flex-direction: column;
        justify-content: center;
        align-items: center;
        min-width: 96px;
    }
    .flat-hybrid-content {
        padding: 0.9rem 1.25rem;
        flex: 1;
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: center;
        gap: 0.8rem;
    }

    /* 11. Login Split Hero Card */
    .login-hero-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-top: 4px solid #1e3a8a;
        border-radius: 6px;
        padding: 1.6rem 1.75rem;
        box-shadow: 0 4px 12px rgba(15, 23, 42, 0.06);
    }

    /* 12. Layout Container Spacing & Stepper Compact Fit */
    .block-container {
        padding-top: 3.8rem !important;
        padding-bottom: 3rem;
        max-width: 1380px;
    }
    [data-testid="stSegmentedControl"] button {
        font-size: 0.84rem !important;
        padding: 0.35rem 0.72rem !important;
    }

    /* 13. Bold Table Headers (stDataFrame / stDataEditor / stTable) */
    [data-testid="stDataFrame"] [role="columnheader"],
    [data-testid="stDataFrame"] [role="columnheader"] *,
    [data-testid="stTable"] th {
        font-weight: 700 !important;
        color: #0f172a !important;
    }
</style>
"""
