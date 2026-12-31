"""
FinTrust EWS v2.1 - Lớp Lưu Trữ Cloud Đa Quốc Gia (Supabase PostgreSQL + Auto-Fallback SQLite)
- Tự động kết nối Supabase PostgreSQL khi có cấu hình st.secrets["supabase"] hoặc biến môi trường SUPABASE_URL / SUPABASE_KEY.
- Tự động lùi về SQLite cục bộ khi chạy offline trên máy cá nhân không cấu hình Cloud.
- Hỗ trợ lưu vết đầy đủ Audit Trail (Số gốc OCR, Số áp dụng, Lý do Remark, Cán bộ thao tác, Thời gian UTC).
- Hỗ trợ Xuất / Nhập Gói Hồ Sơ (.json) để chia sẻ nhanh hoặc sao lưu độc lập.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import streamlit as st

from src.core.bctc_extractor import normalize_bctc_rows_schema, normalize_fintrust_bctc_code

try:
    from supabase import Client, create_client
    HAS_SUPABASE_SDK = True
except ImportError:
    Client = Any  # type: ignore
    create_client = None
    HAS_SUPABASE_SDK = False


# ---------------------------------------------------------------------------
# CẤU HÌNH ĐƯỜNG DẪN & BÍ MẬT (KHÔNG HARDCODE CREDENTIALS)
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_SQLITE_PATH = os.path.join(BASE_DIR, "fintrust_cloud_cache.db")


def _read_supabase_credentials() -> Tuple[Optional[str], Optional[str]]:
    """Đọc Supabase URL và Key từ st.secrets hoặc biến môi trường."""
    url: Optional[str] = None
    key: Optional[str] = None

    try:
        if "supabase" in st.secrets:
            sec = st.secrets["supabase"]
            url = str(sec.get("url", "")).strip() or None
            key = str(sec.get("key", "")).strip() or None
    except Exception:
        pass

    if not url:
        url = os.environ.get("SUPABASE_URL", "").strip() or None
    if not key:
        key = os.environ.get("SUPABASE_KEY", "").strip() or None

    # Bỏ qua giá trị placeholder mẫu chưa được thay thế
    if url and "YOUR_PROJECT" in url.upper():
        return None, None
    if key and "YOUR_ANON_KEY" in key.upper():
        return None, None

    return url, key


def get_team_passcode() -> Optional[str]:
    """Đọc mật khẩu truy cập chung của nhóm từ st.secrets['auth']['team_passcode'] hoặc env."""
    try:
        if "auth" in st.secrets:
            code = str(st.secrets["auth"].get("team_passcode", "")).strip()
            if code and code.upper() != "YOUR_TEAM_PASSCODE":
                return code
    except Exception:
        pass

    env_code = os.environ.get("FINTRUST_TEAM_PASSCODE", "").strip()
    return env_code or None


@st.cache_resource(show_spinner=False)
def _build_supabase_client(url: str, key: str) -> Optional[Client]:
    """Khởi tạo và cache kết nối Supabase Client dùng chung cho ứng dụng."""
    if not HAS_SUPABASE_SDK or create_client is None:
        return None
    return create_client(url, key)


def get_supabase_client() -> Optional[Client]:
    """Trả về Supabase Client nếu đã cấu hình đầy đủ, ngược lại trả None."""
    url, key = _read_supabase_credentials()
    if not url or not key or not HAS_SUPABASE_SDK:
        return None
    try:
        return _build_supabase_client(url, key)
    except Exception:
        return None


def get_storage_status() -> Dict[str, Any]:
    """Kiểm tra trạng thái kết nối kho lưu trữ hiện tại (Supabase Cloud hay SQLite Local)."""
    url, key = _read_supabase_credentials()
    if url and key:
        if not HAS_SUPABASE_SDK:
            return {
                "mode": "sqlite",
                "connected": False,
                "label": "SQLite Cục Bộ (thiếu thư viện supabase)",
                "detail": "Cần cài đặt `supabase>=2.0.0` để kích hoạt Cloud Database.",
            }
        client = get_supabase_client()
        if client is not None:
            try:
                client.table("companies").select("ticker").limit(1).execute()
                return {
                    "mode": "supabase",
                    "connected": True,
                    "label": "Supabase Cloud (PostgreSQL)",
                    "detail": "Đồng bộ thời gian thực đa quốc gia.",
                }
            except Exception as exc:
                return {
                    "mode": "sqlite",
                    "connected": False,
                    "label": "SQLite Dự Phòng (Supabase chưa sẵn sàng)",
                    "detail": f"Chưa truy vấn được bảng trên Supabase (hãy chạy file supabase_schema.sql): {exc}",
                }
    return {
        "mode": "sqlite",
        "connected": True,
        "label": "SQLite Cục Bộ (Chế độ Offline / Demo)",
        "detail": "Chưa cấu hình st.secrets['supabase']. Dữ liệu lưu tạm tại máy chủ cục bộ.",
    }


# ---------------------------------------------------------------------------
# LỚP SQLITE DỰ PHÒNG (OFFLINE / LOCAL FALLBACK)
# ---------------------------------------------------------------------------
def _get_sqlite_conn() -> sqlite3.Connection:
    """Mở kết nối SQLite cục bộ, tự fallback sang /tmp nếu thư mục gốc chỉ đọc (Cloud readonly)."""
    db_path = DEFAULT_SQLITE_PATH
    try:
        conn = sqlite3.connect(db_path, timeout=15.0)
        conn.execute("CREATE TABLE IF NOT EXISTS _healthcheck (id INTEGER PRIMARY KEY)")
    except sqlite3.OperationalError:
        db_path = os.path.join(tempfile.gettempdir(), "fintrust_cloud_cache.db")
        conn = sqlite3.connect(db_path, timeout=15.0)

    conn.row_factory = sqlite3.Row
    _ensure_sqlite_tables(conn)
    return conn


def _ensure_sqlite_tables(conn: sqlite3.Connection) -> None:
    """Khởi tạo 4 bảng tương đương schema Supabase trong SQLite cục bộ."""
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS companies (
            ticker TEXT PRIMARY KEY,
            company_name TEXT NOT NULL,
            industry TEXT DEFAULT 'Khác',
            firm_age INTEGER DEFAULT 10,
            quant_score REAL DEFAULT 85.0,
            updated_by TEXT DEFAULT 'Cán bộ Thẩm định',
            updated_at TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS financial_data (
            ticker TEXT NOT NULL,
            year INTEGER NOT NULL,
            variable TEXT NOT NULL,
            value REAL,
            updated_at TEXT,
            PRIMARY KEY (ticker, year, variable)
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS manual_overrides (
            ticker TEXT NOT NULL,
            year INTEGER NOT NULL,
            item_code TEXT NOT NULL,
            item_name TEXT NOT NULL,
            ocr_value REAL NOT NULL,
            applied_value REAL NOT NULL,
            remark TEXT DEFAULT '',
            operator TEXT DEFAULT 'Cán bộ Thẩm định',
            updated_at TEXT,
            PRIMARY KEY (ticker, year, item_code)
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS appraisal_profiles (
            ticker TEXT PRIMARY KEY,
            qual_criteria TEXT DEFAULT '{}',
            quant_weight_pct INTEGER DEFAULT 60,
            underwriting_inputs TEXT DEFAULT '{}',
            updated_by TEXT DEFAULT 'Cán bộ Thẩm định',
            updated_at TEXT
        )
        """
    )
    conn.commit()


# ---------------------------------------------------------------------------
# API ĐỌC / GHI HỒ SƠ THẨM ĐỊNH & NHẬT KÝ AUDIT TRAIL
# ---------------------------------------------------------------------------
def list_saved_companies() -> List[Dict[str, Any]]:
    """Lấy danh sách tất cả hồ sơ doanh nghiệp đã lưu (ưu tiên Supabase Cloud)."""
    client = get_supabase_client()
    if client is not None:
        try:
            resp = (
                client.table("companies")
                .select("ticker, company_name, industry, firm_age, quant_score, updated_by, updated_at")
                .order("updated_at", desc=True)
                .execute()
            )
            rows = resp.data or []
            return [
                {
                    "ticker": r["ticker"],
                    "name": r["company_name"],
                    "industry": r.get("industry") or "Khác",
                    "age": int(r.get("firm_age") or 10),
                    "quant_score": float(r.get("quant_score") or 85.0),
                    "updated_by": r.get("updated_by") or "N/A",
                    "updated_at": r.get("updated_at") or "",
                    "source": "Supabase Cloud",
                }
                for r in rows
            ]
        except Exception:
            pass

    conn = _get_sqlite_conn()
    try:
        rows = conn.execute(
            """
            SELECT ticker, company_name, industry, firm_age, quant_score, updated_by, updated_at
            FROM companies
            ORDER BY updated_at DESC
            """
        ).fetchall()
        return [
            {
                "ticker": r["ticker"],
                "name": r["company_name"],
                "industry": r["industry"] or "Khác",
                "age": int(r["firm_age"] or 10),
                "quant_score": float(r["quant_score"] or 85.0),
                "updated_by": r["updated_by"] or "N/A",
                "updated_at": r["updated_at"] or "",
                "source": "SQLite Cục Bộ",
            }
            for r in rows
        ]
    finally:
        conn.close()


def save_company_profile(
    company: Dict[str, Any],
    bctc_override_data: List[Dict[str, Any]],
    qual_criteria: Dict[str, Any],
    quant_w_pct: int,
    underwriting_inputs: Optional[Dict[str, Any]] = None,
    operator: str = "Cán bộ Thẩm định",
    year: int = 2024,
    bctc_by_year: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Tuple[bool, str]:
    """Lưu toàn bộ hồ sơ doanh nghiệp, nhật ký Audit Trail hiệu chỉnh tay (đa năm) và điểm 5Cs lên Cloud/SQLite."""
    ticker = str(company.get("ticker", "")).strip().upper()
    if not ticker:
        return False, "Thiếu mã doanh nghiệp (ticker)."

    now_iso = datetime.now(timezone.utc).isoformat()
    company_payload = {
        "ticker": ticker,
        "company_name": str(company.get("name", ticker)),
        "industry": str(company.get("industry", "Khác")),
        "firm_age": int(company.get("age", 10)),
        "quant_score": float(company.get("quant_score", 85.0)),
        "updated_by": operator,
        "updated_at": now_iso,
    }

    year_rows_map: Dict[int, List[Dict[str, Any]]] = {}
    if isinstance(bctc_by_year, dict) and bctc_by_year:
        for yr_k, rows_v in bctc_by_year.items():
            try:
                yr_int = int(str(yr_k).strip())
            except (TypeError, ValueError):
                continue
            if isinstance(rows_v, list) and rows_v:
                year_rows_map[yr_int] = rows_v
    if not year_rows_map and bctc_override_data:
        year_rows_map[int(year)] = bctc_override_data

    override_rows: List[Dict[str, Any]] = []
    fin_rows: List[Dict[str, Any]] = []
    for yr_int, rows_for_yr in sorted(year_rows_map.items()):
        norm_rows_for_yr = normalize_bctc_rows_schema(rows_for_yr)
        for row in norm_rows_for_yr:
            name = str(row.get("Khoản Mục Kế Toán", "")).strip()
            code = normalize_fintrust_bctc_code(row.get("Mã Số", ""), name)
            ocr_val = float(row.get("Số Gốc OCR (tỷ VNĐ)", 0.0))
            app_val = float(row.get("Số Áp Dụng (tỷ VNĐ)", 0.0))
            remark = str(row.get("Lý Do Điều Chỉnh (Remark)", "") or "").strip()
            row_op = str(row.get("Cán Bộ Thao Tác", "") or "").strip() or operator
            override_rows.append(
                {
                    "ticker": ticker,
                    "year": yr_int,
                    "item_code": code,
                    "item_name": name,
                    "ocr_value": ocr_val,
                    "applied_value": app_val,
                    "remark": remark,
                    "operator": row_op,
                    "updated_at": now_iso,
                }
            )
            fin_rows.append(
                {
                    "ticker": ticker,
                    "year": yr_int,
                    "variable": f"{code}_{name}",
                    "value": app_val,
                    "updated_at": now_iso,
                }
            )

    profile_payload = {
        "ticker": ticker,
        "qual_criteria": qual_criteria,
        "quant_weight_pct": int(quant_w_pct),
        "underwriting_inputs": underwriting_inputs or {},
        "updated_by": operator,
        "updated_at": now_iso,
    }

    # 1. Thử lưu lên Supabase Cloud trước
    client = get_supabase_client()
    if client is not None:
        try:
            client.table("companies").upsert(company_payload, on_conflict="ticker").execute()
            if override_rows:
                # Xóa các mã kế toán cũ (200/311/511/632/635) để không bị trùng dòng với mã chuẩn TT200
                try:
                    client.table("manual_overrides").delete().eq("ticker", ticker).in_(
                        "item_code", ["200", "311", "511", "632", "635"]
                    ).execute()
                except Exception:
                    pass
                client.table("manual_overrides").upsert(
                    override_rows, on_conflict="ticker,year,item_code"
                ).execute()
            if fin_rows:
                client.table("financial_data").upsert(
                    fin_rows, on_conflict="ticker,year,variable"
                ).execute()
            client.table("appraisal_profiles").upsert(
                profile_payload, on_conflict="ticker"
            ).execute()
            return True, f"☁️ Đã đồng bộ hồ sơ **{ticker}** và vết Audit Trail lên **Supabase Cloud** (Cán bộ: {operator})."
        except Exception as exc:
            # Dự phòng lưu cục bộ để không mất dữ liệu của cán bộ thẩm định
            _save_to_sqlite(company_payload, override_rows, fin_rows, profile_payload)
            return (
                True,
                f"⚠️ Supabase tạm lỗi ({exc}). Hệ thống đã lưu an toàn vào **SQLite dự phòng**.",
            )

    # 2. Chế độ Local SQLite
    _save_to_sqlite(company_payload, override_rows, fin_rows, profile_payload)
    return True, f"💾 Đã lưu hồ sơ **{ticker}** và vết Audit Trail vào **SQLite cục bộ** (Cán bộ: {operator})."


def _save_to_sqlite(
    company_payload: Dict[str, Any],
    override_rows: List[Dict[str, Any]],
    fin_rows: List[Dict[str, Any]],
    profile_payload: Dict[str, Any],
) -> None:
    """Ghi đồng bộ 4 bảng vào SQLite cục bộ."""
    conn = _get_sqlite_conn()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT OR REPLACE INTO companies
            (ticker, company_name, industry, firm_age, quant_score, updated_by, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                company_payload["ticker"],
                company_payload["company_name"],
                company_payload["industry"],
                company_payload["firm_age"],
                company_payload["quant_score"],
                company_payload["updated_by"],
                company_payload["updated_at"],
            ),
        )
        cur.execute(
            "DELETE FROM manual_overrides WHERE ticker = ? AND item_code IN ('200','311','511','632','635')",
            (company_payload["ticker"],),
        )
        for r in override_rows:
            cur.execute(
                """
                INSERT OR REPLACE INTO manual_overrides
                (ticker, year, item_code, item_name, ocr_value, applied_value, remark, operator, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    r["ticker"],
                    r["year"],
                    r["item_code"],
                    r["item_name"],
                    r["ocr_value"],
                    r["applied_value"],
                    r["remark"],
                    r["operator"],
                    r["updated_at"],
                ),
            )
        for f in fin_rows:
            cur.execute(
                """
                INSERT OR REPLACE INTO financial_data
                (ticker, year, variable, value, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (f["ticker"], f["year"], f["variable"], f["value"], f["updated_at"]),
            )
        cur.execute(
            """
            INSERT OR REPLACE INTO appraisal_profiles
            (ticker, qual_criteria, quant_weight_pct, underwriting_inputs, updated_by, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                profile_payload["ticker"],
                json.dumps(profile_payload["qual_criteria"], ensure_ascii=False),
                profile_payload["quant_weight_pct"],
                json.dumps(profile_payload["underwriting_inputs"], ensure_ascii=False),
                profile_payload["updated_by"],
                profile_payload["updated_at"],
            ),
        )
        conn.commit()
    finally:
        conn.close()


def load_company_profile(ticker: str, year: int = 2024) -> Optional[Dict[str, Any]]:
    """Tải đầy đủ hồ sơ doanh nghiệp + dữ liệu hiệu chỉnh tay đa năm + 5Cs từ Supabase Cloud (hoặc SQLite)."""
    ticker = str(ticker).strip().upper()
    if not ticker:
        return None

    client = get_supabase_client()
    if client is not None:
        try:
            comp_resp = client.table("companies").select("*").eq("ticker", ticker).limit(1).execute()
            if comp_resp.data:
                comp = comp_resp.data[0]
                ov_resp = (
                    client.table("manual_overrides")
                    .select("*")
                    .eq("ticker", ticker)
                    .execute()
                )
                prof_resp = (
                    client.table("appraisal_profiles")
                    .select("*")
                    .eq("ticker", ticker)
                    .limit(1)
                    .execute()
                )
                prof = prof_resp.data[0] if prof_resp.data else {}
                by_year_cloud: Dict[str, List[Dict[str, Any]]] = {}
                for r in (ov_resp.data or []):
                    yr_s = str(int(r.get("year") or year))
                    by_year_cloud.setdefault(yr_s, []).append(
                        {
                            "Mã Số": r["item_code"],
                            "Khoản Mục Kế Toán": r["item_name"],
                            "Số Gốc OCR (tỷ VNĐ)": float(r["ocr_value"]),
                            "Số Áp Dụng (tỷ VNĐ)": float(r["applied_value"]),
                            "Lý Do Điều Chỉnh (Remark)": r.get("remark") or "",
                            "Cán Bộ Thao Tác": r.get("operator") or comp.get("updated_by") or "Cán bộ Thẩm định",
                            "Cập Nhật Lúc (UTC)": r.get("updated_at") or "",
                        }
                    )
                for yr_key in list(by_year_cloud.keys()):
                    by_year_cloud[yr_key] = normalize_bctc_rows_schema(by_year_cloud[yr_key])
                avail_cloud_yrs = sorted(by_year_cloud.keys())
                sel_yr_cloud = str(int(year)) if str(int(year)) in by_year_cloud else (avail_cloud_yrs[-1] if avail_cloud_yrs else str(int(year)))
                overrides = by_year_cloud.get(sel_yr_cloud, [])
                return {
                    "company": {
                        "ticker": comp["ticker"],
                        "name": comp["company_name"],
                        "industry": comp.get("industry") or "Khác",
                        "age": int(comp.get("firm_age") or 10),
                        "quant_score": float(comp.get("quant_score") or 85.0),
                    },
                    "bctc_override_data": overrides,
                    "bctc_by_year": by_year_cloud,
                    "selected_bctc_year": sel_yr_cloud,
                    "qual_criteria_state": prof.get("qual_criteria") or {},
                    "quant_w_pct": int(prof.get("quant_weight_pct") or 60),
                    "underwriting_inputs": prof.get("underwriting_inputs") or {},
                    "updated_by": comp.get("updated_by") or "N/A",
                    "updated_at": comp.get("updated_at") or "",
                    "source": "Supabase Cloud",
                }
        except Exception:
            pass

    # Fallback SQLite cục bộ
    conn = _get_sqlite_conn()
    try:
        comp = conn.execute("SELECT * FROM companies WHERE ticker = ?", (ticker,)).fetchone()
        if not comp:
            return None
        ov_rows = conn.execute(
            "SELECT * FROM manual_overrides WHERE ticker = ? ORDER BY year ASC",
            (ticker,),
        ).fetchall()
        prof = conn.execute(
            "SELECT * FROM appraisal_profiles WHERE ticker = ?", (ticker,)
        ).fetchone()

        by_year_local: Dict[str, List[Dict[str, Any]]] = {}
        for r in ov_rows:
            yr_s = str(int(r["year"] if r["year"] is not None else year))
            by_year_local.setdefault(yr_s, []).append(
                {
                    "Mã Số": r["item_code"],
                    "Khoản Mục Kế Toán": r["item_name"],
                    "Số Gốc OCR (tỷ VNĐ)": float(r["ocr_value"]),
                    "Số Áp Dụng (tỷ VNĐ)": float(r["applied_value"]),
                    "Lý Do Điều Chỉnh (Remark)": r["remark"] or "",
                    "Cán Bộ Thao Tác": r["operator"] or comp["updated_by"] or "Cán bộ Thẩm định",
                    "Cập Nhật Lúc (UTC)": r["updated_at"] or "",
                }
            )
        for yr_key in list(by_year_local.keys()):
            by_year_local[yr_key] = normalize_bctc_rows_schema(by_year_local[yr_key])
        avail_local_yrs = sorted(by_year_local.keys())
        sel_yr_local = str(int(year)) if str(int(year)) in by_year_local else (avail_local_yrs[-1] if avail_local_yrs else str(int(year)))
        overrides = by_year_local.get(sel_yr_local, [])
        return {
            "company": {
                "ticker": comp["ticker"],
                "name": comp["company_name"],
                "industry": comp["industry"] or "Khác",
                "age": int(comp["firm_age"] or 10),
                "quant_score": float(comp["quant_score"] or 85.0),
            },
            "bctc_override_data": overrides,
            "bctc_by_year": by_year_local,
            "selected_bctc_year": sel_yr_local,
            "qual_criteria_state": json.loads(prof["qual_criteria"]) if prof and prof["qual_criteria"] else {},
            "quant_w_pct": int(prof["quant_weight_pct"]) if prof and prof["quant_weight_pct"] else 60,
            "underwriting_inputs": (
                json.loads(prof["underwriting_inputs"]) if prof and prof["underwriting_inputs"] else {}
            ),
            "updated_by": comp["updated_by"] or "N/A",
            "updated_at": comp["updated_at"] or "",
            "source": "SQLite Cục Bộ",
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# XÁC THỰC TÀI KHOẢN CÁ NHÂN (SUPABASE AUTH + BẢNG PHÂN QUYỀN TEAM_USERS)
# ---------------------------------------------------------------------------
def _create_fresh_auth_client() -> Optional[Client]:
    """Tạo Supabase Client độc lập cho mỗi thao tác Auth để không chia sẻ JWT giữa các người dùng."""
    url, key = _read_supabase_credentials()
    if not url or not key or not HAS_SUPABASE_SDK or create_client is None:
        return None
    return create_client(url, key)


def is_supabase_auth_active() -> bool:
    """Trả về True khi Supabase đang kết nối và bảng danh sách nhân sự team_users đã sẵn sàng."""
    client = get_supabase_client()
    if client is None:
        return False
    try:
        resp = client.table("team_users").select("email").limit(1).execute()
        return resp.data is not None and len(resp.data) > 0
    except Exception:
        return False


def list_team_users() -> List[Dict[str, Any]]:
    """Lấy danh sách tài khoản nhân sự đã đăng ký từ bảng public.team_users."""
    client = get_supabase_client()
    if client is None:
        return []
    try:
        resp = (
            client.table("team_users")
            .select("email, full_name, role, is_active")
            .order("role", desc=False)
            .order("full_name", desc=False)
            .execute()
        )
        return resp.data or []
    except Exception:
        return []


def _get_app_redirect_url() -> Optional[str]:
    """Lấy URL ứng dụng để gắn vào link kích hoạt email (ưu tiên st.secrets['auth']['app_url'] hoặc env)."""
    try:
        if "auth" in st.secrets:
            app_url = str(st.secrets["auth"].get("app_url", "")).strip()
            if app_url and app_url.startswith(("http://", "https://")):
                return app_url
    except Exception:
        pass
    env_url = os.environ.get("FINTRUST_APP_URL", "").strip()
    if env_url and env_url.startswith(("http://", "https://")):
        return env_url
    return None


def _sync_team_user_record(auth_client: Client, email_clean: str, full_name: str, role: str = "member") -> None:
    """Đảm bảo tài khoản đã xác thực có mặt trong public.team_users để hiển thị và khóa Audit Trail."""
    try:
        auth_client.table("team_users").upsert(
            {
                "email": email_clean,
                "full_name": full_name,
                "role": role,
                "is_active": True,
            },
            on_conflict="email",
        ).execute()
    except Exception:
        pass


def register_supabase_user(
    email: str,
    password: str,
    full_name: str,
    redirect_url: Optional[str] = None,
) -> Tuple[bool, str]:
    """Đăng ký tài khoản mới bằng Email & Mật khẩu qua Supabase Auth và gửi link kích hoạt về email."""
    email_clean = str(email or "").strip().lower()
    name_clean = str(full_name or "").strip()

    if not name_clean or len(name_clean) < 2:
        return False, "Vui lòng nhập Họ tên Cán bộ Thẩm định (tối thiểu 2 ký tự)."
    if not email_clean or "@" not in email_clean or "." not in email_clean.split("@")[-1]:
        return False, "Vui lòng nhập địa chỉ Email hợp lệ."
    if not password or len(password) < 8:
        return False, "Mật khẩu phải có ít nhất 8 ký tự."

    auth_client = _create_fresh_auth_client()
    if auth_client is None:
        return False, "Hệ thống chưa kết nối được máy chủ xác thực Supabase Cloud."

    try:
        options: Dict[str, Any] = {"data": {"full_name": name_clean}}
        resolved_redirect = (redirect_url or "").strip() or _get_app_redirect_url()
        if resolved_redirect:
            options["email_redirect_to"] = resolved_redirect

        res = auth_client.auth.sign_up(
            {
                "email": email_clean,
                "password": password,
                "options": options,
            }
        )
        user = getattr(res, "user", None)
        session = getattr(res, "session", None)
        if user is None:
            return False, "Không thể tạo tài khoản. Vui lòng thử lại."

        # Khi Email Confirmation đang bật, Supabase trả về identities=[] nếu email đã tồn tại và đã xác thực
        identities = getattr(user, "identities", None)
        if identities is not None and len(identities) == 0:
            return (
                False,
                f"Email **{email_clean}** đã được đăng ký trước đó. Vui lòng chuyển sang tab **Đăng nhập** hoặc dùng **Quên mật khẩu**.",
            )

        if session is not None:
            _sync_team_user_record(auth_client, email_clean, name_clean, role="member")
            return True, f"✅ Tài khoản **{email_clean}** đã được tạo và kích hoạt! Bạn có thể đăng nhập ngay."

        return (
            True,
            f"📧 Đã gửi **link kích hoạt tài khoản** tới **{email_clean}**! Vui lòng mở email (kiểm tra cả mục Spam/Quảng cáo) và bấm vào link kích hoạt trước khi đăng nhập.",
        )
    except Exception as exc:
        err_lower = str(exc).lower()
        if "already registered" in err_lower or "already exists" in err_lower:
            return False, f"Email **{email_clean}** đã được đăng ký. Vui lòng đăng nhập hoặc đặt lại mật khẩu."
        if "rate limit" in err_lower or "too many" in err_lower or "429" in err_lower:
            return (
                False,
                "Hệ thống gửi email đang tạm giới hạn tần suất (gói Supabase Free giới hạn số email/giờ). Vui lòng thử lại sau ít phút.",
            )
        return False, f"Không thể đăng ký tài khoản: {exc}"


def resend_supabase_activation_email(
    email: str,
    redirect_url: Optional[str] = None,
) -> Tuple[bool, str]:
    """Gửi lại email chứa link kích hoạt tài khoản cho người dùng mới đăng ký."""
    email_clean = str(email or "").strip().lower()
    if not email_clean or "@" not in email_clean or "." not in email_clean.split("@")[-1]:
        return False, "Vui lòng nhập địa chỉ Email hợp lệ."

    auth_client = _create_fresh_auth_client()
    if auth_client is None:
        return False, "Hệ thống chưa kết nối được máy chủ xác thực Supabase Cloud."

    try:
        payload: Dict[str, Any] = {"type": "signup", "email": email_clean}
        resolved_redirect = (redirect_url or "").strip() or _get_app_redirect_url()
        if resolved_redirect:
            payload["options"] = {"email_redirect_to": resolved_redirect}
        auth_client.auth.resend(payload)
        return (
            True,
            f"📩 Đã gửi lại link kích hoạt tới **{email_clean}**. Vui lòng kiểm tra hộp thư (kể cả Spam).",
        )
    except Exception as exc:
        return False, f"Chưa gửi lại được email kích hoạt: {exc}"


def handle_supabase_activation_callback(query_params: Dict[str, Any]) -> Tuple[Optional[bool], str]:
    """Xử lý tham số callback trên URL khi người dùng bấm vào link kích hoạt từ email."""
    if not query_params:
        return None, ""

    err_desc = str(query_params.get("error_description") or query_params.get("error") or "").strip()
    if err_desc:
        return False, f"Link kích hoạt không hợp lệ hoặc đã hết hạn ({err_desc}). Bạn có thể bấm **Gửi lại link kích hoạt** bên dưới."

    code = str(query_params.get("code") or "").strip()
    token_hash = str(query_params.get("token_hash") or "").strip()
    otp_type = str(query_params.get("type") or "signup").strip()

    if not code and not token_hash:
        return None, ""

    auth_client = _create_fresh_auth_client()
    if auth_client is None:
        return True, "✅ Tài khoản đã được xác thực qua email. Vui lòng đăng nhập bằng Email và Mật khẩu vừa đăng ký."

    try:
        if token_hash:
            res = auth_client.auth.verify_otp({"token_hash": token_hash, "type": otp_type})
        else:
            res = auth_client.auth.exchange_code_for_session({"auth_code": code})

        user = getattr(res, "user", None)
        if user is not None:
            email_clean = str(getattr(user, "email", "") or "").strip().lower()
            meta = getattr(user, "user_metadata", None) or {}
            full_name = str(meta.get("full_name") or email_clean.split("@")[0]).strip()
            if email_clean:
                _sync_team_user_record(auth_client, email_clean, full_name, role="member")
    except Exception:
        # Khi mở link ở trình duyệt/thiết bị khác, Supabase đã xác thực email ở bước /auth/v1/verify trước khi redirect
        pass

    return True, "✅ Tài khoản của bạn đã được kích hoạt thành công! Vui lòng đăng nhập bằng Email và Mật khẩu vừa đăng ký."


def authenticate_supabase_user(email: str, password: str) -> Tuple[bool, Dict[str, Any], str]:
    """Đăng nhập bằng Email & Mật khẩu qua Supabase Auth, đồng thời khóa đúng họ tên & vai trò từ team_users."""
    email_clean = str(email or "").strip().lower()
    if not email_clean or not password:
        return False, {}, "Vui lòng nhập đầy đủ Email và Mật khẩu."

    auth_client = _create_fresh_auth_client()
    if auth_client is None:
        return False, {}, "Hệ thống chưa kết nối được máy chủ xác thực Supabase Cloud."

    try:
        res = auth_client.auth.sign_in_with_password({"email": email_clean, "password": password})
        user = getattr(res, "user", None)
        session = getattr(res, "session", None)
        if user is None:
            return False, {}, "Email hoặc mật khẩu chưa chính xác."

        # Tra cứu thông tin chính thức (Họ tên cố định & Vai trò Admin/Member) từ public.team_users
        full_name = ""
        role = "member"
        is_active = True
        found_in_roster = False
        try:
            lookup = (
                auth_client.table("team_users")
                .select("email, full_name, role, is_active")
                .ilike("email", email_clean)
                .limit(1)
                .execute()
            )
            if lookup.data:
                found_in_roster = True
                rec = lookup.data[0]
                full_name = str(rec.get("full_name") or "").strip()
                role = str(rec.get("role") or "member").strip().lower()
                is_active = bool(rec.get("is_active", True))
        except Exception:
            pass

        if not is_active:
            return False, {}, "Tài khoản này đang tạm khóa. Vui lòng liên hệ Quản trị viên (Vu Quynh Giao)."

        if not full_name:
            meta = getattr(user, "user_metadata", None) or {}
            full_name = str(meta.get("full_name") or email_clean.split("@")[0]).strip()

        if not found_in_roster:
            _sync_team_user_record(auth_client, email_clean, full_name, role=role)

        user_info = {
            "email": email_clean,
            "full_name": full_name,
            "role": role,
            "access_token": getattr(session, "access_token", "") if session else "",
            "refresh_token": getattr(session, "refresh_token", "") if session else "",
        }
        return True, user_info, f"Chào mừng **{full_name}** đăng nhập hệ thống FinTrust EWS!"
    except Exception as exc:
        err_lower = str(exc).lower()
        if "email not confirmed" in err_lower or "not confirmed" in err_lower:
            return (
                False,
                {},
                "Tài khoản chưa được kích hoạt. Vui lòng kiểm tra email và bấm vào link kích hoạt trước khi đăng nhập.",
            )
        return False, {}, "Email hoặc mật khẩu chưa chính xác. Vui lòng kiểm tra lại."


def change_supabase_password(access_token: str, refresh_token: str, new_password: str) -> Tuple[bool, str]:
    """Cho phép từng cán bộ tự đổi mật khẩu cá nhân ngay trên giao diện."""
    if not new_password or len(new_password) < 8:
        return False, "Mật khẩu mới phải có ít nhất 8 ký tự."
    if not access_token or not refresh_token:
        return False, "Phiên đăng nhập chưa đủ quyền đổi mật khẩu. Vui lòng đăng xuất và đăng nhập lại."

    auth_client = _create_fresh_auth_client()
    if auth_client is None:
        return False, "Không kết nối được máy chủ Supabase Auth."

    try:
        auth_client.auth.set_session(access_token, refresh_token)
        auth_client.auth.update_user({"password": new_password})
        return True, "✅ Đã cập nhật mật khẩu mới thành công! Vui lòng dùng mật khẩu mới cho lần đăng nhập sau."
    except Exception as exc:
        return False, f"Không thể đổi mật khẩu: {exc}"


def send_supabase_password_reset(email: str) -> Tuple[bool, str]:
    """Gửi email đặt lại mật khẩu qua Supabase Auth."""
    email_clean = str(email or "").strip().lower()
    if not email_clean or "@" not in email_clean:
        return False, "Vui lòng nhập địa chỉ email hợp lệ."

    auth_client = _create_fresh_auth_client()
    if auth_client is None:
        return False, "Không kết nối được máy chủ Supabase Auth."

    try:
        auth_client.auth.reset_password_email(email_clean)
        return True, f"📧 Đã gửi hướng dẫn đặt lại mật khẩu tới **{email_clean}** (vui lòng kiểm tra cả hộp thư Spam)."
    except Exception as exc:
        return False, f"Chưa gửi được email đặt lại mật khẩu (lưu ý giới hạn 2 email/giờ ở gói Free): {exc}"


# ---------------------------------------------------------------------------
# XUẤT / NHẬP GÓI HỒ SƠ JSON (BACKUP & CHIA SẺ QUA EMAIL/CHAT)
# ---------------------------------------------------------------------------
def export_profile_package_json(
    company: Dict[str, Any],
    bctc_override_data: List[Dict[str, Any]],
    qual_criteria: Dict[str, Any],
    quant_w_pct: int,
    operator: str,
    underwriting_inputs: Optional[Dict[str, Any]] = None,
    bctc_by_year: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> str:
    """Đóng gói toàn bộ hồ sơ thẩm định + vết Audit Trail (đa năm) thành chuỗi JSON chuẩn UTF-8."""
    package = {
        "schema_version": "fintrust_ews_v2.1",
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "exported_by": operator,
        "company": company,
        "bctc_override_data": bctc_override_data,
        "bctc_by_year": bctc_by_year or {},
        "qual_criteria_state": qual_criteria,
        "quant_w_pct": int(quant_w_pct),
        "underwriting_inputs": underwriting_inputs or {},
    }
    return json.dumps(package, ensure_ascii=False, indent=2)


def parse_profile_package_json(raw_bytes: bytes) -> Dict[str, Any]:
    """Đọc và kiểm tra tính hợp lệ của file Gói Hồ Sơ (.json) khi đồng nghiệp nhập vào."""
    data = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(data, dict) or "company" not in data:
        raise ValueError("Tệp JSON không đúng định dạng Gói Hồ Sơ FinTrust EWS.")
    if isinstance(data.get("bctc_override_data"), list):
        data["bctc_override_data"] = normalize_bctc_rows_schema(data["bctc_override_data"])
    if isinstance(data.get("bctc_by_year"), dict):
        data["bctc_by_year"] = {
            str(k): normalize_bctc_rows_schema(v)
            for k, v in data["bctc_by_year"].items()
            if isinstance(v, list)
        }
    return data
