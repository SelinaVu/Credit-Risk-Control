# -*- coding: utf-8 -*-
"""
bctc_extractor.py
-----------------
Module độc lập nhận diện Metadata (Mã DN, Tên Doanh nghiệp, Ngành nghề) và bóc tách
12 chỉ tiêu Báo cáo tài chính trọng yếu chuẩn Thông tư 200/2014/TT-BTC từ tệp PDF / Excel.

Thiết kế thuần Python (không phụ thuộc trực tiếp vào Streamlit UI) để dễ dàng kiểm thử
đơn vị và tự động điền thông tin ngay khi người dùng tải tệp lên ở Bước 1.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import io
import os
import re
import unicodedata
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SECTOR_MAP_CSV = os.path.join(ROOT_DIR, "data", "vnstock_sector_map.csv")

KNOWN_COMPANY_NAMES: Dict[str, str] = {
    "FPT": "CTCP FPT",
    "VNM": "CTCP Sữa Việt Nam (Vinamilk)",
    "HPG": "CTCP Tập đoàn Hòa Phát",
    "VHM": "CTCP Vinhomes",
    "VIC": "Tập đoàn Vingroup - CTCP",
    "MWG": "CTCP Đầu tư Thế Giới Di Động",
    "MSN": "CTCP Tập đoàn Masan",
    "HSG": "CTCP Tập đoàn Hoa Sen",
    "DGW": "CTCP Thế Giới Số (Digiworld)",
    "ANV": "CTCP Nam Việt (Navico)",
    "AGX": "CTCP Thực phẩm Nông sản Xuất khẩu Sài Gòn (Agrex Saigon)",
    "ALV": "CTCP Đầu tư Phát triển Hạ tầng ALVICO",
    "BCV": "CTCP Du lịch và Thương mại Bằng Giang Cao Bằng",
    "BBH": "CTCP Bao bì Hoàng Thạch",
    "BIO": "CTCP Vắc xin và Sinh phẩm Nha Trang",
    "FCS": "CTCP Lương thực Thành phố Hồ Chí Minh (Foodcosa)",
    "PLX": "Tập đoàn Xăng dầu Việt Nam (Petrolimex)",
    "POW": "Tổng Công ty Điện lực Dầu khí Việt Nam - CTCP",
    "VJC": "CTCP Hàng không Vietjet",
    "MCH": "CTCP Hàng tiêu dùng Masan",
    "PAN": "CTCP Tập đoàn PAN",
    "ABT": "CTCP Xuất nhập khẩu Thủy sản Bến Tre",
    "CMF": "CTCP Thực phẩm Cholimex",
    "CAT": "CTCP Thủy sản Cà Mau",
    "TCO": "CTCP Vận tải Đa phương thức Duyên Hải",
    "CLC": "CTCP Cát Lợi",
    "APF": "CTCP Nông sản Thực phẩm Quảng Ngãi",
}

IGNORED_FILE_TOKENS = {
    "BCTC",
    "BAOCAOTAICHINH",
    "BAOCAO",
    "TAICHINH",
    "KIEMTOAN",
    "HOPNHAT",
    "RIENG",
    "COMPRESSED",
    "QUY",
    "NAM",
    "PDF",
    "XLS",
    "XLSX",
    "CSV",
    "SCAN",
    "FINAL",
    "SIGNED",
    "CONSOLIDATED",
    "AUDITED",
    "REPORT",
    "TEMPLATE",
    "FINTECH",
    "EWS",
    "GROUNDTRUTH",
}

FINTRUST_12_SCHEMA: List[Tuple[str, str]] = [
    ("110", "Tiền và tương đương tiền"),
    ("130", "Các khoản phải thu ngắn hạn"),
    ("140", "Hàng tồn kho ròng"),
    ("270", "Tổng Tài sản"),
    ("310", "Nợ ngắn hạn"),
    ("320", "Vay và nợ thuê tài chính ngắn hạn"),
    ("400", "Vốn chủ sở hữu"),
    ("10", "Doanh thu thuần bán hàng & CCDV"),
    ("11", "Giá vốn hàng bán"),
    ("22", "Chi phí tài chính (Lãi vay)"),
    ("60", "Lợi nhuận sau thuế TNDN"),
    ("OCF", "Lưu chuyển tiền thuần từ HĐKD"),
]

LEGACY_TO_TT200_CODE_MAP: Dict[str, str] = {
    "200": "270",
    "311": "320",
    "511": "10",
    "632": "11",
    "635": "22",
    "23": "22",
}

_CANONICAL_LABEL_BY_CODE: Dict[str, str] = dict(FINTRUST_12_SCHEMA)


def normalize_fintrust_bctc_code(code: Any, label: str = "") -> str:
    """Chuẩn hóa mã chỉ tiêu BCTC cũ (200/311/511/632/635) về đúng mã chuẩn Thông tư 200 (270/320/10/11/22)."""
    c = str(code or "").strip().upper()
    if not c:
        return ""
    if c == "200":
        lbl_clean = _strip_accents(label or "").lower()
        if "dai han" in lbl_clean:
            return "200"
        return "270"
    if c == "20" and "luu chuyen" in _strip_accents(label or "").lower():
        return "OCF"
    return LEGACY_TO_TT200_CODE_MAP.get(c, c)


def normalize_bctc_rows_schema(rows: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Chuẩn hóa danh sách 12 dòng BCTC (từ CSDL cũ, JSON hoặc bộ mẫu) sang mã chuẩn Thông tư 200."""
    if not rows:
        return []
    by_code: Dict[str, Dict[str, Any]] = {}
    extra_rows: List[Dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        item = copy.deepcopy(r)
        norm_c = normalize_fintrust_bctc_code(item.get("Mã Số", ""), str(item.get("Khoản Mục Kế Toán", "")))
        item["Mã Số"] = norm_c
        if norm_c in _CANONICAL_LABEL_BY_CODE:
            if not str(item.get("Khoản Mục Kế Toán", "")).strip():
                item["Khoản Mục Kế Toán"] = _CANONICAL_LABEL_BY_CODE[norm_c]
            # Ưu tiên giữ dòng đã có hiệu chỉnh hoặc mã chuẩn mới nếu trùng cả mã cũ & mã mới trong CSDL
            prev = by_code.get(norm_c)
            if prev is None:
                by_code[norm_c] = item
            else:
                prev_diff = abs(float(prev.get("Số Áp Dụng (tỷ VNĐ)", 0.0)) - float(prev.get("Số Gốc OCR (tỷ VNĐ)", 0.0)))
                curr_diff = abs(float(item.get("Số Áp Dụng (tỷ VNĐ)", 0.0)) - float(item.get("Số Gốc OCR (tỷ VNĐ)", 0.0)))
                if curr_diff > prev_diff or str(r.get("Mã Số", "")).strip().upper() == norm_c:
                    by_code[norm_c] = item
        else:
            extra_rows.append(item)

    ordered: List[Dict[str, Any]] = []
    for std_code, std_label in FINTRUST_12_SCHEMA:
        if std_code in by_code:
            ordered.append(by_code[std_code])
        elif len(by_code) >= 6:
            ordered.append(
                {
                    "Mã Số": std_code,
                    "Khoản Mục Kế Toán": std_label,
                    "Số Gốc OCR (tỷ VNĐ)": 0.0,
                    "Số Áp Dụng (tỷ VNĐ)": 0.0,
                    "Lý Do Điều Chỉnh (Remark)": "",
                }
            )
    ordered.extend(extra_rows)
    return ordered


def parse_accounting_billion_input(raw_val: Any, default: float = 0.0) -> Tuple[float, bool]:
    """
    Chuyển đổi giá trị người dùng nhập trên bảng đối soát BCTC (đơn vị: tỷ VNĐ) sang float.
    Hỗ trợ đầy đủ cả số âm kế toán trong ngoặc đơn `(6.9)`, `(6,9)`, `(1,234.5)` lẫn dấu trừ `-6.9`.
    Trả về `(parsed_float, is_valid)`.
    """
    if raw_val is None:
        return float(default), True
    if isinstance(raw_val, (int, float)):
        if pd.isna(raw_val):
            return float(default), True
        return float(raw_val), True

    s = str(raw_val).strip()
    if not s or s.lower() in ("nan", "none", "null"):
        return float(default), True
    if s in ("-", "–", "—", "−", "(0)", "(0.0)", "(0,0)"):
        return 0.0, True

    is_neg = False
    if s.startswith("(") and s.endswith(")"):
        is_neg = True
        s = s[1:-1].strip()
    if s.startswith(("-", "−", "–")):
        is_neg = True
        s = s[1:].strip()
    elif s.startswith("+"):
        s = s[1:].strip()

    # Loại bỏ khoảng trắng & hậu tố đơn vị nếu người dùng lỡ gõ kèm
    s = re.sub(r"(?i)\b(ty|tỷ|vnd|vnđ)\b", "", s).strip().replace(" ", "")
    if not s or not re.fullmatch(r"[\d.,]+", s):
        return float(default), False

    if "." in s and "," in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif s.count(".") >= 2:
        s = s.replace(".", "")
    elif s.count(",") >= 2:
        s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")

    try:
        val = float(s)
        return (-abs(val) if is_neg else val), True
    except ValueError:
        return float(default), False

_STATE_MOTTO_RE = re.compile(
    r"cong\s*hoa\s*xa\s*hoi|xa\s*hoi\s*chu\s*nghia|doc\s*lap\s*[-–\s]*t[uw]\s*do|hanh\s*phuc",
    re.IGNORECASE,
)


def _strip_accents(text: str) -> str:
    if not text:
        return ""
    norm = unicodedata.normalize("NFD", str(text))
    no_marks = "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")
    return no_marks.replace("đ", "d").replace("Đ", "D")


@lru_cache(maxsize=1)
def load_sector_map() -> Dict[str, str]:
    """Đọc bảng ánh xạ Mã CK -> Ngành nghề từ data/vnstock_sector_map.csv."""
    mapping: Dict[str, str] = {}
    if os.path.exists(SECTOR_MAP_CSV):
        try:
            with open(SECTOR_MAP_CSV, mode="r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    sym = str(row.get("symbol", "")).strip().upper()
                    ind = str(row.get("industry_name", "")).strip()
                    if sym and ind:
                        mapping[sym] = ind
        except Exception:
            pass
    return mapping


def infer_industry_from_name_or_ticker(ticker: str, company_name: str) -> str:
    """Suy luận ngành nghề kinh doanh từ mã CK (vnstock_sector_map) hoặc từ khóa tên doanh nghiệp."""
    tk = (ticker or "").strip().upper()
    sector_map = load_sector_map()
    if tk in sector_map:
        return sector_map[tk]

    clean_name = _strip_accents(company_name or "").lower()
    keyword_rules = [
        (["co khi", "khuon mau", "che tao may", "kim khi"], "Sản xuất Cơ khí & Chế tạo"),
        (["thep", "gang", "kim loai", "ton ma"], "Sản xuất Thép & Kim loại"),
        (["sua", "thuc pham", "luong thuc", "thuy san", "nong san", "do uong", "banh keo"], "Sản xuất & Chế biến Thực phẩm"),
        (["go", "noi that", "lam san"], "Chế biến Gỗ & Nội thất"),
        (["det", "may mac", "soi", "da giay"], "Dệt may & Da giày"),
        (["duoc", "y te", "vac xin", "sinh pham", "benh vien"], "Dược phẩm & Thiết bị Y tế"),
        (["bat dong san", "dia oc", "nha o", "do thi"], "Kinh doanh Bất động sản"),
        (["xay dung", "ha tang", "cau duong", "be tong", "vat lieu"], "Xây dựng & Vật liệu Xây dựng"),
        (["cong nghe", "phan mem", "vien thong", "so hoa", "tin hoc"], "Công nghệ thông tin & Viễn thông"),
        (["van tai", "logistics", "cang", "hang hai", "hang khong", "tiep van"], "Vận tải & Kho bãi Logistics"),
        (["xang dau", "dien luc", "nang luong", "khi dot", "than"], "Năng lượng & Tiện ích"),
        (["bao bi", "nhua", "giay", "hoa chat", "phan bon"], "Nhựa, Bao bì & Hóa chất"),
        (["thuong mai", "phan phoi", "xuat nhap khau", "ban le", "sieu thi"], "Thương mại & Phân phối"),
    ]
    for kws, industry_label in keyword_rules:
        if any(kw in clean_name for kw in kws):
            return industry_label
    return "Sản xuất & Thương mại Tổng hợp"


def _extract_ticker_from_filename(filename: str) -> str:
    base = os.path.splitext(os.path.basename(filename or ""))[0]
    clean = re.sub(r"[^a-zA-Z0-9\s_-]", " ", _strip_accents(base))
    tokens = [t.strip() for t in re.split(r"[\s_.-]+", clean) if t.strip()]
    sector_map = load_sector_map()

    for tok in tokens:
        tu = tok.upper()
        if tu in KNOWN_COMPANY_NAMES or tu in sector_map:
            return tu

    for tok in tokens:
        tu = tok.upper()
        if tu in IGNORED_FILE_TOKENS or re.match(r"^20\d{2}$", tu):
            continue
        if 3 <= len(tu) <= 5 and tu.isalpha() and tok == tok.upper():
            return tu

    # Fallback: lấy viết tắt chữ cái đầu hoặc token đầu tiên không phải năm
    meaningful = [t.upper() for t in tokens if t.upper() not in IGNORED_FILE_TOKENS and not re.match(r"^\d+$", t)]
    if len(meaningful) >= 2:
        acronym = "".join(w[0] for w in meaningful[:5])
        if 3 <= len(acronym) <= 6:
            return acronym
    if meaningful:
        return meaningful[0][:10]
    return "DN_MOI"


def _extract_company_name_from_text(text: str) -> Tuple[str, str]:
    """Trích xuất Tên công ty và Mã CK (nếu có) từ văn bản trang đầu BCTC."""
    if not text or not text.strip():
        return "", ""

    found_name = ""
    found_ticker = ""

    # 1. Ưu tiên chữ ký số pháp lý trên BCTC kiểm toán
    sig_match = re.search(
        r"(?:Ký\s*bởi|Ky\s*boi|Digitally\s*signed\s*by|CN=)\s*:?\s*"
        r"((?:CÔNG\s+TY|CONG\s+TY|TẬP\s+ĐOÀN|TAP\s+DOAN|TỔNG\s+CÔNG\s+TY|TONG\s+CONG\s+TY)[^\n\r,;]+)",
        text,
        re.IGNORECASE,
    )
    if sig_match:
        cand = sig_match.group(1).strip()
        cand = re.split(r"(?:DN:|OID|\bReason\b|\bDate\b|\bSignature\b)", cand, flags=re.IGNORECASE)[0].strip()
        if len(cand) >= 10:
            found_name = cand

    # 2. Quét dòng tiêu đề đơn vị báo cáo
    if not found_name:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        for idx, line in enumerate(lines[:60]):
            line_no_acc = _strip_accents(line)
            m = re.search(
                r"\b((?:CONG\s+TY|TONG\s+CONG\s+TY|TAP\s+DOAN)\s+"
                r"(?:CO\s+PHAN|TNHH|TRACH\s+NHIEM\s+HUU\s+HAN|MTV)?[^\n\r]*)",
                line_no_acc,
                re.IGNORECASE,
            )
            if m:
                raw_cand = line[m.start() :].strip()
                raw_cand = re.split(r"(?:Mẫu\s*số|Mau\s*so|\bB\s*0\d\b)", raw_cand, flags=re.IGNORECASE)[0].strip()
                m_motto = _STATE_MOTTO_RE.search(_strip_accents(raw_cand))
                if m_motto:
                    raw_cand = raw_cand[: m_motto.start()].strip()
                raw_cand = raw_cand.strip(" -:|/,;.")
                core_words = re.sub(
                    r"^(?:cong\s+ty|tong\s+cong\s+ty|tap\s+doan|co\s+phan|co|cp|tnhh|trach\s+nhiem\s+huu\s+han|mtv|\s)+",
                    "",
                    _strip_accents(raw_cand).lower(),
                ).strip()
                if len(core_words) < 3 or len(raw_cand) < 12:
                    continue
                # Ghép dòng kế tiếp nếu tên công ty dài bị ngắt dòng
                if len(core_words.split()) <= 2 and idx + 1 < len(lines):
                    nxt = lines[idx + 1].strip()
                    nxt_no_acc = _strip_accents(nxt).lower()
                    if (
                        len(nxt) >= 3
                        and not _STATE_MOTTO_RE.search(nxt_no_acc)
                        and not any(
                            k in nxt_no_acc
                            for k in ["bao cao", "dia chi", "ma so thue", "mau so", "bang can doi", "nam tai chinh"]
                        )
                    ):
                        raw_cand = f"{raw_cand} {nxt}".strip()
                found_name = re.sub(r"\s+", " ", raw_cand).strip()
                break

    # 3. Tìm mã chứng khoán nêu trong thuyết minh nếu có
    text_no_acc = _strip_accents(text)
    m_tk = re.search(
        r"(?:ma\s+chung\s+khoan|ma\s+co\s+phieu|ma\s+giao\s+dich)\s*(?:la|:|-)\s*[\"'\u201c]?([A-Z]{3,4})[\"'\u201d]?",
        text_no_acc,
        re.IGNORECASE,
    )
    if m_tk:
        cand_tk = m_tk.group(1).upper()
        if cand_tk not in IGNORED_FILE_TOKENS:
            found_ticker = cand_tk

    return found_name, found_ticker


def _read_pdf_pages_text(file_bytes: bytes, max_pages: Optional[int] = None) -> List[str]:
    """Đọc văn bản từng trang PDF bằng PyMuPDF (nhanh) kết hợp pdfplumber dự phòng."""
    pages_out: List[str] = []
    if not file_bytes or len(file_bytes) < 16:
        return pages_out

    try:
        import fitz

        doc = fitz.open(stream=file_bytes, filetype="pdf")
        limit = len(doc) if max_pages is None else min(len(doc), max_pages)
        for i in range(limit):
            pages_out.append(doc[i].get_text("text") or "")
        doc.close()
        if any(p.strip() for p in pages_out):
            return pages_out
    except Exception:
        pass

    try:
        import pdfplumber

        pages_out = []
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            limit = len(pdf.pages) if max_pages is None else min(len(pdf.pages), max_pages)
            for i in range(limit):
                pages_out.append(pdf.pages[i].extract_text() or "")
    except Exception:
        pass
    return pages_out


def _read_excel_sheets(file_bytes: bytes) -> Dict[str, pd.DataFrame]:
    sheets: Dict[str, pd.DataFrame] = {}
    if not file_bytes:
        return sheets
    try:
        xls = pd.ExcelFile(io.BytesIO(file_bytes))
        for sname in xls.sheet_names:
            sheets[sname] = pd.read_excel(xls, sheet_name=sname)
        return sheets
    except Exception:
        pass
    try:
        import xlrd  # noqa: F401

        xls_old = pd.ExcelFile(io.BytesIO(file_bytes), engine="xlrd")
        for sname in xls_old.sheet_names:
            sheets[sname] = pd.read_excel(xls_old, sheet_name=sname)
        return sheets
    except Exception:
        pass
    try:
        tables = pd.read_html(io.BytesIO(file_bytes))
        for idx, tbl in enumerate(tables):
            sheets[f"Sheet_{idx+1}"] = tbl
    except Exception:
        pass
    return sheets


def _extract_panel_excel_metadata_and_items(sheets: Dict[str, pd.DataFrame]) -> Tuple[Dict[str, Any], Dict[str, float]]:
    """
    Hỗ trợ mẫu Excel dạng bảng ngang (như Fintech_EWS_GroundTruth_Template.xlsx):
    mỗi cột là 1 biến tài chính / thông tin chung (Mã chứng khoán, Tên doanh nghiệp, Ngành, Cash_Equivalents [110]...).
    """
    meta_out: Dict[str, Any] = {}
    items_out: Dict[str, float] = {}
    wide_col_map = [
        (["cash_equivalents", "[110]"], "110"),
        (["current_receivables", "[130]"], "130"),
        (["inventories", "[140]"], "140"),
        (["total_assets", "[270]"], "270"),
        (["current_liabilities", "[310]"], "310"),
        (["short_term_borrowings", "[320]", "[311]"], "320"),
        (["equity", "[400]"], "400"),
        (["net_sales", "[10]"], "10"),
        (["cogs", "[11]"], "11"),
        (["interest_expense", "[23]", "[22]"], "22"),
        (["net_income", "[60]"], "60"),
        (["ocf", "[20 lctt]", "luu chuyen tien"], "OCF"),
    ]

    for _, df in sheets.items():
        if df is None or df.empty or len(df.columns) < 6:
            continue
        work_df = df.copy()
        # Nâng dòng header nếu dòng tiêu đề nằm bên dưới các dòng ghi chú
        for r_idx in range(min(10, len(work_df))):
            row_cells = [_strip_accents(str(x)).lower().strip() for x in work_df.iloc[r_idx].tolist() if pd.notna(x)]
            if any("ten doanh nghiep" in c or "total_assets" in c or "[270]" in c for c in row_cells):
                col_join = " ".join(_strip_accents(str(c)).lower() for c in work_df.columns)
                if "ten doanh nghiep" not in col_join and "total_assets" not in col_join:
                    work_df.columns = work_df.iloc[r_idx]
                    work_df = work_df.iloc[r_idx + 1 :].reset_index(drop=True)
                break

        col_norm = {col: _strip_accents(str(col)).lower().replace("\n", " ").strip() for col in work_df.columns}
        matched_fin_cols: Dict[str, Any] = {}
        for col, cn in col_norm.items():
            for patterns, f_code in wide_col_map:
                if any(p in cn for p in patterns) and f_code not in matched_fin_cols:
                    matched_fin_cols[f_code] = col

        if len(matched_fin_cols) < 4 or work_df.empty:
            continue

        # Chọn dòng của năm tài chính mới nhất của doanh nghiệp đầu tiên trong file
        tk_col = next((c for c, cn in col_norm.items() if "ma chung khoan" in cn or "ticker" in cn or cn == "ma dn"), None)
        name_col = next((c for c, cn in col_norm.items() if "ten doanh nghiep" in cn or "company" in cn), None)
        ind_col = next((c for c, cn in col_norm.items() if cn == "nganh" or "nganh nghe" in cn), None)
        yr_col = next((c for c, cn in col_norm.items() if "nam tai chinh" in cn or cn == "nam" or "year" in cn), None)

        valid_rows = work_df.dropna(how="all")
        if tk_col is not None and not valid_rows.empty:
            first_tk = str(valid_rows.iloc[0][tk_col]).strip()
            if first_tk and first_tk.lower() != "nan":
                valid_rows = valid_rows[valid_rows[tk_col].astype(str).str.strip() == first_tk]

        if yr_col is not None and len(valid_rows) > 1:
            valid_rows = valid_rows.assign(_yr_num=pd.to_numeric(valid_rows[yr_col], errors="coerce")).sort_values(
                "_yr_num", ascending=False
            )

        target_row = valid_rows.iloc[0]
        if tk_col is not None and pd.notna(target_row[tk_col]):
            meta_out["ticker"] = str(target_row[tk_col]).strip().upper()
        if name_col is not None and pd.notna(target_row[name_col]):
            meta_out["name"] = str(target_row[name_col]).strip()
        if ind_col is not None and pd.notna(target_row[ind_col]):
            meta_out["industry"] = str(target_row[ind_col]).strip()
        if yr_col is not None and pd.notna(target_row[yr_col]):
            try:
                meta_out["year"] = int(float(target_row[yr_col]))
            except (TypeError, ValueError):
                pass

        by_year_panel: Dict[int, Dict[str, float]] = {}
        for _, vrow in valid_rows.iterrows():
            row_items: Dict[str, float] = {}
            for f_code, col in matched_fin_cols.items():
                rv = vrow[col]
                if pd.notna(rv):
                    pv = float(rv) if isinstance(rv, (int, float)) else _parse_vn_number(str(rv))
                    if pv is not None:
                        row_items[f_code] = pv
            if not row_items:
                continue
            row_yr = meta_out.get("year", 2024)
            if yr_col is not None and pd.notna(vrow[yr_col]):
                try:
                    row_yr = int(float(vrow[yr_col]))
                except (TypeError, ValueError):
                    pass
            if row_yr and row_yr not in by_year_panel:
                by_year_panel[int(row_yr)] = row_items
            if not items_out:
                items_out.update(row_items)

        if by_year_panel:
            meta_out["by_year_items"] = by_year_panel
            meta_out["years"] = sorted(by_year_panel.keys())
        break

    return meta_out, items_out


def extract_bctc_metadata(files: List[Tuple[str, bytes]]) -> Dict[str, Any]:
    """
    Đọc nhanh danh sách tệp tải lên [(filename, raw_bytes), ...] để tự động gợi ý:
    - ticker (Mã DN / Mã CK)
    - name (Tên Doanh nghiệp)
    - industry (Ngành nghề kinh doanh)
    - detected_years (Danh sách năm phát hiện)
    """
    if not files:
        return {"ticker": "", "name": "", "industry": "", "detected_years": [], "source_file": ""}

    ticker = ""
    company_name = ""
    explicit_industry = ""
    detected_years: set[int] = set()

    for fname, raw_bytes in files:
        ext = os.path.splitext(fname or "")[1].lower()
        cand_file_tk = _extract_ticker_from_filename(fname)
        if not ticker and cand_file_tk and cand_file_tk != "DN_MOI":
            ticker = cand_file_tk

        # Phát hiện năm trong tên file (không dùng \b vì dấu _ là ký tự \w khiến _2024_ không khớp)
        for ym in re.findall(r"(?<!\d)(20[12]\d)(?!\d)", fname or ""):
            detected_years.add(int(ym))

        sample_text = ""
        if ext == ".pdf":
            first_pages = _read_pdf_pages_text(raw_bytes, max_pages=4)
            sample_text = "\n".join(first_pages)
        elif ext in (".xlsx", ".xls"):
            sheets = _read_excel_sheets(raw_bytes)
            panel_meta, _ = _extract_panel_excel_metadata_and_items(sheets)
            if panel_meta:
                if panel_meta.get("ticker") and not ticker:
                    ticker = panel_meta["ticker"]
                if panel_meta.get("name") and not company_name:
                    company_name = panel_meta["name"]
                if panel_meta.get("industry") and not explicit_industry:
                    explicit_industry = panel_meta["industry"]
                if panel_meta.get("year"):
                    detected_years.add(int(panel_meta["year"]))
            else:
                # Chỉ quét từng ô độc lập (mỗi ô 1 dòng) để không ghép nhầm cả hàng số liệu vào tên công ty
                cell_lines = []
                for df in list(sheets.values())[:2]:
                    if df is not None and not df.empty:
                        head_df = df.head(20)
                        for c in head_df.columns:
                            if pd.notna(c) and isinstance(c, str) and len(c.strip()) >= 6:
                                cell_lines.append(c.strip())
                        for _, r in head_df.iterrows():
                            for cell in r.tolist():
                                if pd.notna(cell) and isinstance(cell, str) and len(cell.strip()) >= 6:
                                    cell_lines.append(cell.strip())
                sample_text = "\n".join(cell_lines)

        if sample_text:
            for ym in re.findall(r"\b(20[12]\d)\b", sample_text):
                yr = int(ym)
                if 2018 <= yr <= 2030:
                    detected_years.add(yr)
            txt_name, txt_tk = _extract_company_name_from_text(sample_text)
            if txt_tk and (not ticker or ticker == "DN_MOI"):
                ticker = txt_tk
            if txt_name and not company_name:
                company_name = txt_name

    if not ticker:
        ticker = _extract_ticker_from_filename(files[0][0])

    # Ưu tiên tên chuẩn trong danh bạ nếu ticker đã xác định rõ (tránh mảnh OCR cụt như "CÔNG TY CỔ")
    if ticker in KNOWN_COMPANY_NAMES and (not company_name or len(company_name) < 16):
        company_name = KNOWN_COMPANY_NAMES[ticker]

    if not company_name:
        if ticker in KNOWN_COMPANY_NAMES:
            company_name = KNOWN_COMPANY_NAMES[ticker]
        else:
            raw_stem = os.path.splitext(os.path.basename(files[0][0]))[0]
            cleaned_tokens = [
                t
                for t in re.split(r"[\s_.-]+", raw_stem)
                if t and _strip_accents(t).upper() not in IGNORED_FILE_TOKENS and not re.match(r"^20\d{2}$", t)
            ]
            if cleaned_tokens and not (len(cleaned_tokens) == 1 and cleaned_tokens[0].upper() == ticker):
                company_name = "Doanh nghiệp " + " ".join(cleaned_tokens)
            else:
                company_name = f"Công ty Cổ phần {ticker}"

    industry = explicit_industry or infer_industry_from_name_or_ticker(ticker, company_name)
    years_sorted = sorted(detected_years)

    return {
        "ticker": ticker,
        "name": company_name,
        "industry": industry,
        "detected_years": years_sorted,
        "source_file": files[0][0],
    }


def _parse_vn_number(token: str) -> Optional[float]:
    """Chuyển chuỗi số kế toán Việt Nam / Quốc tế (hỗ trợ ngoặc âm `(1.234.567)`) sang float."""
    if token is None:
        return None
    s = str(token).strip()
    if not s or s in ("-", "–", "—", "N/A", "nan", "None"):
        return None

    is_neg = False
    if s.startswith("(") and s.endswith(")"):
        is_neg = True
        s = s[1:-1].strip()
    elif s.startswith("-"):
        is_neg = True
        s = s[1:].strip()

    s = re.sub(r"[^\d.,]", "", s)
    if not s:
        return None

    # Phân biệt dấu phân cách hàng nghìn (`.` hoặc `,`) vs dấu thập phân
    if "." in s and "," in s:
        if s.rfind(",") > s.rfind("."):
            # Kiểu VN: 1.234.567,89
            s = s.replace(".", "").replace(",", ".")
        else:
            # Kiểu US: 1,234,567.89
            s = s.replace(",", "")
    elif s.count(".") >= 2:
        s = s.replace(".", "")
    elif s.count(",") >= 2:
        s = s.replace(",", "")
    elif "." in s:
        parts = s.split(".")
        if len(parts[1]) == 3 and len(parts[0]) >= 1:
            # VD: 18.200.000 -> đã xử lý ở trên; còn 125.400 trong BCTC VNĐ thường là hàng nghìn nếu >= 100.000
            # Nhưng nếu là số tỷ thập phân kiểu 18.5 hoặc 142.0 thì giữ nguyên dấu chấm!
            if len(parts[0]) >= 2 and int(parts[0]) >= 100:
                s = s.replace(".", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts[1]) == 3:
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")

    try:
        val = float(s)
        return -val if is_neg else val
    except ValueError:
        return None


_OCR_CODE_FIXES: Dict[str, str] = {
    "i10": "110",
    "1io": "110",
    "11o": "110",
    "i30": "130",
    "13o": "130",
    "i40": "140",
    "14o": "140",
    "27o": "270",
    "2oo": "200",
    "3io": "310",
    "31o": "310",
    "s10": "310",
    "32o": "320",
    "s20": "320",
    "3oo": "300",
    "s00": "300",
    "4oo": "400",
    "40o": "400",
    "41o": "410",
    "44o": "440",
}

_ALL_STD_TT200_CODES = {
    "01", "02", "10", "11", "20", "21", "22", "23", "24", "25", "26", "30", "31", "32", "40", "50", "51", "52", "60", "61", "62", "70",
    "100", "110", "111", "112", "120", "121", "122", "123", "130", "131", "132", "135", "136", "137", "139",
    "140", "141", "149", "150", "151", "152", "153", "155",
    "200", "210", "211", "215", "216", "219", "220", "221", "222", "223", "224", "227", "228", "229", "230", "240", "241", "242",
    "250", "251", "252", "253", "254", "255", "260", "261", "262", "268", "269", "270",
    "300", "310", "311", "312", "313", "314", "315", "318", "319", "320", "321", "322", "323", "324",
    "330", "331", "332", "333", "336", "337", "338", "341", "342", "343",
    "400", "410", "411", "411A", "411B", "412", "414", "415", "417", "418", "420", "421", "421A", "421B", "422", "429", "430", "440",
    "511", "632", "635", "OCF",
}


def _normalize_code_token(tok: str) -> str:
    raw = str(tok or "").strip().strip("|[](){}.:;,")
    if not raw:
        return ""
    low = raw.lower()
    if low in _OCR_CODE_FIXES:
        return _OCR_CODE_FIXES[low]
    # Xử lý mã chỉ tiêu bị dính 1 chữ số cột Thuyết minh (VD: "1105" -> mã 110, thuyết minh 5)
    if re.fullmatch(r"(110|130|140|270|300|310|320|330|400|410|440)\d", low):
        return low[:3].upper()
    if re.fullmatch(r"\d{2,3}[ab]?|ocf", low):
        return low.upper()
    return ""


def _detect_statement_type(page_txt: str) -> str:
    """Phân loại trang BCTC thành CDKT / KQKD / LCTT hoặc rỗng (bỏ qua Thuyết minh B09 & Báo cáo kiểm toán)."""
    if not page_txt or not page_txt.strip():
        return ""
    clean_norm = re.sub(r"[^a-z0-9\s]", " ", _strip_accents(page_txt).lower())
    clean_norm = re.sub(r"\s+", " ", clean_norm).strip()
    top_text = clean_norm[:800]

    # Bỏ qua trang Thuyết minh BCTC (Mẫu B 09 - DN)
    if any(k in top_text for k in ["mau b 09", "mau so b 09", "b 09 dn", "b09 dn", "thuyet minh bao cao tai chinh", "ban thuyet minh"]):
        return "B09"

    # Bỏ qua trang Báo cáo kiểm toán độc lập / Báo cáo Ban Giám đốc thuần văn bản
    if any(k in top_text for k in ["kiem toan doc lap", "y kien cua kiem toan", "bao cao cua ban tong giam doc", "bao cao cua ban giam doc"]):
        if not any(m in top_text for m in ["b 01", "b01", "b 02", "b02", "b 03", "b03", "bang can doi ke toan", "ket qua hoat dong kinh doanh", "luu chuyen tien te"]):
            return ""

    if any(k in top_text for k in ["b 03", "b03", "luu chuyen tien te", "luu chuyen tien"]):
        return "LCTT"
    if any(k in top_text for k in ["b 02", "b02", "ket qua hoat dong kinh doanh", "ket qua kinh doanh"]):
        return "KQKD"
    if any(
        k in top_text
        for k in [
            "b 01",
            "b01",
            "can doi ke toan",
            "bang can doi",
            "tai san ngan han",
            "tai san dai han",
            "no phai tra",
            "nguon von",
            "von chu so huu",
        ]
    ):
        return "CDKT"
    if "tong cong tai san" in clean_norm or "tong tai san" in clean_norm or "tong cong nguon von" in clean_norm:
        return "CDKT"
    if "doanh thu thuan" in clean_norm and "gia von hang ban" in clean_norm:
        return "KQKD"
    if "luu chuyen tien thuan" in clean_norm:
        return "LCTT"
    return ""


def _detect_inline_statement_header(line_clean: str) -> str:
    """Phát hiện tiêu đề chuyển bảng ngay giữa trang (hỗ trợ PDF gộp nhiều bảng trên cùng 1 trang)."""
    s = re.sub(r"[^a-z0-9\s]", " ", line_clean)
    s = re.sub(r"\s+", " ", s).strip()
    if "bao cao luu chuyen tien te" in s or "mau b 03" in s or "b 03 dn" in s:
        return "LCTT"
    if "ket qua hoat dong kinh doanh" in s or "bao cao ket qua kinh doanh" in s or "mau b 02" in s or "b 02 dn" in s:
        return "KQKD"
    if "bang can doi ke toan" in s or "mau b 01" in s or "b 01 dn" in s:
        return "CDKT"
    return ""


def _clean_ocr_bctc_line(line: str) -> str:
    """Làm sạch nhiễu OCR trên 1 dòng BCTC nhưng bảo toàn tuyệt đối các chữ số đầu của số tiền."""
    if not line:
        return ""
    s = line.replace("|", " ").replace("\t", " ")
    # Loại bỏ công thức chỉ dẫn kế toán trong ngoặc: (270 = 100 + 200), (60 = 50 - 51 - 52), {30 = 20 + ...}
    s = re.sub(r"[\(\{]\s*\d{1,3}\s*=\s*[\d\s\+\-\*\/\(\)]+[\)\}]", " ", s)
    # Loại bỏ mã thuyết minh dạng 22(a), 8(b), 24.1 nằm giữa mã số và số tiền để không dính vào số tiền
    s = re.sub(r"\b\d{1,2}\([a-zA-Z]\)", " ", s)
    # Chuẩn hóa số âm trong ngoặc bị cách khoảng trắng: ( 1.234.567 ) -> (1.234.567)
    s = re.sub(r"\(\s*([0-9][0-9\.,\s]*[0-9])\s*\)", lambda m: "(" + re.sub(r"\s+", "", m.group(1)) + ")", s)
    # Sửa ký tự nhiễu OCR nằm kẹt giữa các chữ số của cùng 1 số tiền:
    # VD: "9.066.645.462.13]1" -> "9.066.645.462.131", "15:529.385.723.970" -> "15.529.385.723.970"
    s = re.sub(r"(?<=\d)[\]\[\}\{](?=\d)", "", s)
    s = re.sub(r"(?<=\d):(?=\d{3}\b)", ".", s)
    # VD: "31.J155.474.118.994" -> ký tự nhiễu đơn [JIl!] ngay sau dấu chấm trước cụm 3 chữ số
    s = re.sub(r"(?<=\d\.)[JIl!¡](?=\d{3}(?:[.,]\d{3})+)", "", s)
    # VD: "16.087598.046,958" -> thiếu dấu chấm giữa 2 nhóm 3 chữ số
    s = re.sub(r"\b(\d{1,3}\.\d{3})(\d{3}(?:[.,]\d{3})+)\b", r"\1.\2", s)
    # Nối cụm số hàng nghìn bị đứt khoảng trắng do font PDF: "5.065 330.964" -> "5.065.330.964"
    s = re.sub(r"\b(\d{1,3}(?:\.\d{3})+)\s+(\d{3}(?:\.\d{3})*)\b", r"\1.\2", s)
    s = re.sub(r"\b(\d{1,3})\.\s+(\d{3}(?:\.\d{3})+)\b", r"\1.\2", s)
    # Tách 2 cột số tiền bị OCR nối dính nhau bằng dấu chấm:
    # VD: "5.677.335.607.288.5.789.870.873.591" -> "5.677.335.607.288 5.789.870.873.591"
    s = re.sub(r"(\(?-?\d{1,3}(?:[.,]\d{3}){2,}\)?)[.,](\(?-?\d{1,2}(?:[.,]\d{3}){2,}\)?)", r"\1 \2", s)
    return re.sub(r"\s+", " ", s).strip()


def _match_row_to_fintrust_code(code_str: str, label_str: str, statement_hint: str = "") -> Optional[str]:
    """
    Ánh xạ 1 dòng BCTC (theo Mã số TT200 + Nhãn tiếng Việt + Ngữ cảnh bảng CDKT/KQKD/LCTT)
    về 1 trong 12 mã chuẩn FinTrust (hoặc mã phụ trợ `_300`, `_330`, `_20_GP`, `_22_FIN` để đối chiếu).
    """
    c = _normalize_code_token(code_str)
    lbl = _strip_accents(label_str or "").lower()
    lbl_compact = re.sub(r"[^a-z0-9]", "", lbl)
    stmt = (statement_hint or "").upper()

    is_cdkt = stmt in ("", "CDKT")
    is_kqkd = stmt in ("", "KQKD")
    is_lctt = stmt in ("", "LCTT")

    # 1. Khớp trực tiếp theo Mã số Thông tư 200 có kiểm soát chéo loại báo cáo
    if is_cdkt:
        if c == "110" and ("tien" in lbl_compact or not lbl_compact):
            return "110"
        if c == "130" and ("phaithu" in lbl_compact or not lbl_compact):
            return "130"
        if c == "140" and ("tonkho" in lbl_compact or not lbl_compact):
            return "140"
        if c in ("270", "440") and (
            any(k in lbl_compact for k in ["tongcongtaisan", "tongtaisan", "tongcongnguonvon", "tongnguonvon"])
            or not lbl_compact
        ):
            return "270"
        if c == "200" and ("daihan" not in lbl_compact) and (
            "tongtaisan" in lbl_compact or "tongcongtaisan" in lbl_compact or not lbl_compact
        ):
            return "270"
        if c == "300" and ("nophaitra" in lbl_compact or not lbl_compact):
            return "_300"
        if c == "310" and ("nonganhan" in lbl_compact or "nonhan" in lbl_compact or not lbl_compact):
            return "310"
        if c == "330" and ("nodaihan" in lbl_compact or not lbl_compact):
            return "_330"
        if c == "320" and ("vay" in lbl_compact or not lbl_compact):
            return "320"
        if c == "311" and ("vay" in lbl_compact or (not lbl_compact and stmt == "")):
            return "320"
        if c in ("400", "410") and (
            "vonchusohuu" in lbl_compact or "vonchasohuu" in lbl_compact or "vonchusohiru" in lbl_compact or (c == "400" and not lbl_compact)
        ):
            return "400"

    if is_kqkd and stmt != "LCTT":
        if c in ("10", "511") and ("doanhthuthuan" in lbl_compact or "dichvu" in lbl_compact or not lbl_compact):
            if "giamtru" not in lbl_compact:
                return "10"
        if c in ("11", "632") and ("giavon" in lbl_compact or "giaven" in lbl_compact or not lbl_compact):
            return "11"
        if c == "20" and stmt == "KQKD" and ("loinhuangop" in lbl_compact or not lbl_compact):
            return "_20_GP"
        if c in ("23", "635") and (
            any(k in lbl_compact for k in ["laivay", "chiphitaichinh"]) or (c == "635" and not lbl_compact)
        ):
            if "doanhthu" not in lbl_compact and "thunhap" not in lbl_compact:
                return "22"
        if c == "22" and ("chiphitaichinh" in lbl_compact or "laivay" in lbl_compact) and "doanhthu" not in lbl_compact:
            return "_22_FIN"
        if c == "60" and (
            "loinhuansauthue" in lbl_compact
            or (stmt == "KQKD" and "tiendau" not in lbl_compact and "tuongduongtien" not in lbl_compact)
        ):
            if "chuaphanphoi" not in lbl_compact and "congtyme" not in lbl_compact and "khongkiemsoat" not in lbl_compact:
                return "60"

    if is_lctt:
        if c == "OCF" or (c == "20" and (stmt == "LCTT" or "luuchuyentienthuan" in lbl_compact)):
            if "dautu" not in lbl_compact and "taichinh" not in lbl_compact and "loinhuangop" not in lbl_compact:
                return "OCF"

    # 2. Khớp theo nhãn tiếng Việt (khi cột Mã số bị lệch hoặc mờ trên bản scan)
    if not lbl_compact:
        return None

    if is_cdkt:
        if (
            "tienvacackhoantuongduongtien" in lbl_compact
            or "tienvatuongduongtien" in lbl_compact
            or lbl_compact.startswith("iatien")
            or lbl_compact == "tien"
        ) and "daunam" not in lbl_compact and "cuoinam" not in lbl_compact and "luuchuyen" not in lbl_compact:
            return "110"
        if ("cackhoanphaithunganhan" in lbl_compact or "phaithunganhan" in lbl_compact) and not any(
            neg in lbl_compact for neg in ["khachhang", "chovay", "khac", "duphong", "khodoi"]
        ):
            return "130"
        if "hangtonkho" in lbl_compact and not any(
            neg in lbl_compact for neg in ["duphong", "batdongsan", "1hangtonkho"]
        ):
            if c not in ("141", "149"):
                return "140"
        if any(k in lbl_compact for k in ["tongcongtaisan", "tongtaisan", "tongcongnguonvon", "tongnguonvon"]):
            return "270"
        if ("nonganhan" in lbl_compact or "1nonganhan" in lbl_compact) and not any(
            neg in lbl_compact for neg in ["vay", "phaithu", "phaitra", "thue", "noibo"]
        ):
            return "310"
        if ("vayvanothuetaichinhnganhan" in lbl_compact or "vaynganhan" in lbl_compact) and "daihan" not in lbl_compact and "chovay" not in lbl_compact:
            return "320"
        if ("vonchusohuu" in lbl_compact or "dvonchusohuu" in lbl_compact) and not any(
            neg in lbl_compact for neg in ["tong", "nophaitra", "khac"]
        ):
            return "400"

    if is_kqkd and stmt != "LCTT":
        if "doanhthuthuan" in lbl_compact and "giamtru" not in lbl_compact:
            return "10"
        if "giavonhangban" in lbl_compact:
            return "11"
        if "chiphilaivay" in lbl_compact and "dathu" not in lbl_compact and "datra" not in lbl_compact:
            return "22"
        if "chiphitaichinh" in lbl_compact and "doanhthu" not in lbl_compact and "thu" not in lbl_compact:
            return "_22_FIN"
        if "loinhuansauthue" in lbl_compact and not any(
            neg in lbl_compact for neg in ["chuaphanphoi", "congtyme", "codong", "khongkiemsoat"]
        ):
            return "60"

    if is_lctt:
        if "luuchuyentienthuantuhoatdongkinhdoanh" in lbl_compact or (
            "luuchuyentienthuan" in lbl_compact and "kinhdoanh" in lbl_compact
        ):
            return "OCF"

    return None


def _finalize_aux_items(item_map: Dict[str, float]) -> Dict[str, float]:
    """Áp dụng hằng đẳng thức kế toán từ các mã phụ trợ (_22_FIN, _300, _330, _20_GP) và dọn khóa tạm."""
    out = dict(item_map)
    if ("22" not in out or out["22"] == 0.0) and out.get("_22_FIN", 0.0) != 0.0:
        out["22"] = out["_22_FIN"]
    if ("310" not in out or out["310"] == 0.0) and out.get("_300", 0.0) > 0 and out.get("_330", 0.0) >= 0:
        inferred_cl = out["_300"] - out["_330"]
        if inferred_cl > 0:
            out["310"] = inferred_cl
    if ("400" not in out or out["400"] == 0.0) and out.get("270", 0.0) > 0 and out.get("_300", 0.0) > 0:
        inferred_eq = out["270"] - out["_300"]
        if inferred_eq > 0:
            out["400"] = inferred_eq
    if ("11" not in out or out["11"] == 0.0) and out.get("10", 0.0) > 0 and out.get("_20_GP", 0.0) != 0.0:
        inferred_cogs = out["10"] - out["_20_GP"]
        if inferred_cogs > 0:
            out["11"] = inferred_cogs
    for k in list(out.keys()):
        if k.startswith("_"):
            del out[k]
    return out


def _extract_raw_items_by_year_from_excel(raw_bytes: bytes, default_year: int = 2024) -> Dict[int, Dict[str, float]]:
    """Trích xuất dữ liệu BCTC theo từng năm từ tệp Excel (hỗ trợ cả bảng ngang đa dòng & bảng dọc TT200 đa cột)."""
    sheets = _read_excel_sheets(raw_bytes)
    panel_meta, panel_items = _extract_panel_excel_metadata_and_items(sheets)
    if len(panel_items) >= 4:
        by_yr = panel_meta.get("by_year_items")
        if isinstance(by_yr, dict) and by_yr:
            return {int(y): _finalize_aux_items(d) for y, d in by_yr.items() if d}
        yr = int(panel_meta.get("year") or default_year)
        return {yr: _finalize_aux_items(panel_items)}

    by_year: Dict[int, Dict[str, float]] = {}

    for sname, df in sheets.items():
        if df is None or df.empty:
            continue
        sname_clean = _strip_accents(sname).lower()
        if any(k in sname_clean for k in ["lctt", "luu chuyen", "cash"]):
            stmt_hint = "LCTT"
        elif any(k in sname_clean for k in ["kqkd", "ket qua", "income", "pnl"]):
            stmt_hint = "KQKD"
        elif any(k in sname_clean for k in ["cdkt", "can doi", "balance"]):
            stmt_hint = "CDKT"
        else:
            stmt_hint = ""

        # Tìm năm báo cáo trong các dòng tiêu đề phía trên bảng (VD: "Tại ngày 31/12/2024")
        sheet_base_year = default_year
        for r_idx in range(min(8, len(df))):
            r_txt = " ".join(str(x) for x in df.iloc[r_idx].dropna().tolist())
            yrs_in_hdr = [int(y) for y in re.findall(r"(?<!\d)(20[12]\d)(?!\d)", r_txt)]
            if yrs_in_hdr:
                sheet_base_year = max(yrs_in_hdr)
                break

        work_df = df.copy()
        for r_idx in range(min(12, len(work_df))):
            row_txt = " ".join(_strip_accents(str(x)).lower() for x in work_df.iloc[r_idx].dropna().tolist())
            if any(k in row_txt for k in ["ma so", "chi tieu", "khoan muc", "so goc", "so ap dung"]):
                if not any(
                    k in " ".join(_strip_accents(str(c)).lower() for c in work_df.columns)
                    for k in ["ma so", "khoan muc", "chi tieu"]
                ):
                    new_cols = []
                    seen_cols: Dict[str, int] = {}
                    for idx_c, raw_c in enumerate(work_df.iloc[r_idx].tolist()):
                        c_name = str(raw_c).strip() if pd.notna(raw_c) and str(raw_c).strip() else f"Col_{idx_c}"
                        if c_name in seen_cols:
                            seen_cols[c_name] += 1
                            c_name = f"{c_name}_{seen_cols[c_name]}"
                        else:
                            seen_cols[c_name] = 0
                        new_cols.append(c_name)
                    work_df.columns = new_cols
                    work_df = work_df.iloc[r_idx + 1 :].reset_index(drop=True)
                break

        cols = list(work_df.columns)
        code_col = None
        label_col = None
        num_cols = []
        for col in cols:
            cs = _strip_accents(str(col)).lower().strip()
            if code_col is None and (any(k in cs for k in ["ma so", "maso", "code"]) or cs == "ma"):
                code_col = col
            elif label_col is None and any(k in cs for k in ["khoan muc", "chi tieu", "noi dung", "item"]):
                label_col = col
            elif not any(k in cs for k in ["thuyet minh", "note", "so goc", "chenh lech", "nguon", "remark", "ly do"]):
                num_cols.append(col)

        # Ánh xạ từng cột số sang năm tài chính tương ứng
        col_year_pairs: List[Tuple[Any, int]] = []
        for ncol in num_cols:
            cs = _strip_accents(str(ncol)).lower()
            m_yr = re.search(r"(?<!\d)(20[12]\d)(?!\d)", str(ncol))
            if m_yr:
                col_year_pairs.append((ncol, int(m_yr.group(1))))
            elif any(k in cs for k in ["so ap dung", "cuoi nam", "cuoi ky", "nam nay"]):
                col_year_pairs.append((ncol, sheet_base_year))
            elif any(k in cs for k in ["dau nam", "dau ky", "nam truoc"]):
                col_year_pairs.append((ncol, sheet_base_year - 1))

        if not col_year_pairs and num_cols:
            col_year_pairs.append((num_cols[0], sheet_base_year))
            if len(num_cols) >= 2:
                col_year_pairs.append((num_cols[1], sheet_base_year - 1))

        for _, row in work_df.iterrows():
            raw_c_val = row[code_col] if code_col is not None else None
            if isinstance(raw_c_val, pd.Series):
                raw_c_val = raw_c_val.iloc[0] if not raw_c_val.empty else None
            raw_l_val = row[label_col] if label_col is not None else None
            if isinstance(raw_l_val, pd.Series):
                raw_l_val = raw_l_val.iloc[0] if not raw_l_val.empty else None
            c_val = str(raw_c_val).strip() if raw_c_val is not None and pd.notna(raw_c_val) else ""
            l_val = str(raw_l_val).strip() if raw_l_val is not None and pd.notna(raw_l_val) else ""
            if not c_val and not l_val and len(cols) >= 2:
                l_val = str(row.iloc[0] or "")
                c_val = str(row.iloc[1] or "")

            inline_stmt = _detect_inline_statement_header(_strip_accents(l_val).lower())
            if inline_stmt:
                stmt_hint = inline_stmt
                continue

            target = _match_row_to_fintrust_code(c_val, l_val, stmt_hint)
            if not target:
                continue

            is_explicit_interest = target == "22" and (
                _normalize_code_token(c_val) in ("23", "635")
                or "laivay" in _strip_accents(l_val).lower().replace(" ", "")
            )

            for ncol, yr in col_year_pairs:
                raw_v = row[ncol]
                if isinstance(raw_v, pd.Series):
                    raw_v = raw_v.iloc[0] if not raw_v.empty else None
                if raw_v is None or pd.isna(raw_v):
                    continue
                parsed = float(raw_v) if isinstance(raw_v, (int, float)) else _parse_vn_number(str(raw_v))
                if parsed is None:
                    continue
                by_year.setdefault(yr, {})
                if target not in by_year[yr] or by_year[yr][target] == 0.0:
                    by_year[yr][target] = parsed
                elif is_explicit_interest:
                    by_year[yr][target] = parsed

    return {yr: _finalize_aux_items(items) for yr, items in by_year.items() if items}


def _extract_raw_items_from_excel(raw_bytes: bytes) -> Dict[str, float]:
    by_year = _extract_raw_items_by_year_from_excel(raw_bytes)
    if not by_year:
        return {}
    latest_yr = max(by_year.keys())
    return by_year[latest_yr]


def _infer_pdf_base_year(pages: List[str], filename: str = "") -> int:
    fn_years = [int(y) for y in re.findall(r"(?<!\d)(20[12]\d)(?!\d)", filename or "")]
    if fn_years:
        return max(fn_years)
    joined_head = "\n".join(pages[:15])
    head_clean = _strip_accents(joined_head)
    period_years = [
        int(y)
        for y in re.findall(
            r"(?:ket\s*thuc\s*ngay|tai\s*ngay|31[\/\.-]12[\/\.-]|30[\/\.-]09[\/\.-])\s*(?:31[\/\.-]12[\/\.-]|30[\/\.-]09[\/\.-])?(20[12]\d)",
            head_clean,
            re.IGNORECASE,
        )
    ]
    if period_years:
        return max(period_years)
    col_years = [int(y) for y in re.findall(r"\b(20[12]\d)\b", head_clean) if 2018 <= int(y) <= 2030]
    if col_years:
        return max(col_years)
    return 2024


def _parse_bctc_pages_to_years(pages: List[str], base_year: int) -> Dict[int, Dict[str, float]]:
    """
    Phân tích danh sách văn bản từng trang PDF (từ lớp text hoặc từ OCR) thành dữ liệu 2 cột năm `[base_year, base_year - 1]`.
    Hỗ trợ cả bố cục Mã số đứng đầu dòng (EY/PwC) và Mã số đứng trước cột số (KPMG/Deloitte),
    kèm cơ chế ghép dòng bị ngắt và bảo toàn tuyệt đối các chữ số đầu của số tiền.
    """
    by_year: Dict[int, Dict[str, float]] = {base_year: {}, base_year - 1: {}}
    num_tok_re = re.compile(r"^\(?-?\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?\)?$|^\(?-?\d+(?:[.,]\d+)?\)?$")
    zero_dash_set = {"-", "–", "—", "−"}

    last_stmt = ""
    for page_txt in pages:
        if not page_txt or not page_txt.strip():
            continue
        detected_stmt = _detect_statement_type(page_txt)
        if detected_stmt == "B09":
            continue
        if detected_stmt:
            last_stmt = detected_stmt
        stmt_hint = detected_stmt or last_stmt
        if not stmt_hint:
            continue

        raw_lines = page_txt.splitlines()
        pending_code = ""
        pending_label = ""

        for raw_line in raw_lines:
            cleaned = _clean_ocr_bctc_line(raw_line)
            if len(cleaned) < 2:
                continue

            line_no_acc = _strip_accents(cleaned).lower()
            inline_stmt = _detect_inline_statement_header(line_no_acc)
            if inline_stmt:
                stmt_hint = inline_stmt
                last_stmt = inline_stmt
                pending_code = ""
                pending_label = ""
                continue

            tokens = cleaned.split()
            if not tokens:
                continue

            # 1. Tách các con số ở cuối dòng (bỏ qua ký tự nhiễu 1-2 chữ cái cuối dòng của OCR như 'GI', 'N', 'à')
            end_ptr = len(tokens)
            while end_ptr > 0 and re.fullmatch(r"[^0-9]{1,2}", tokens[end_ptr - 1]):
                # Không cắt nếu dòng không có số nào phía trước
                if any(any(ch.isdigit() for ch in t) for t in tokens[: end_ptr - 1]):
                    end_ptr -= 1
                else:
                    break

            nums_tail: List[float] = []
            raw_num_tokens: List[str] = []
            text_end_idx = end_ptr
            for idx in range(end_ptr - 1, -1, -1):
                tok = tokens[idx].strip(".,;:_~*")
                if not tok:
                    # Bỏ qua dấu chấm lửng OCR ('.', '..') nằm xen giữa 2 cột số tiền
                    continue
                if tok in zero_dash_set and (nums_tail or idx == end_ptr - 1):
                    nums_tail.insert(0, 0.0)
                    raw_num_tokens.insert(0, tok)
                    text_end_idx = idx
                    continue
                if num_tok_re.fullmatch(tok):
                    # Xử lý tách token có 8-10 nhóm hàng nghìn bị nối dính (2 số VNĐ dính nhau không khoảng trắng)
                    dot_parts = tok.strip("()-").split(".")
                    if len(dot_parts) in (8, 10) and all(p.isdigit() for p in dot_parts):
                        half = len(dot_parts) // 2
                        v1 = _parse_vn_number(".".join(dot_parts[:half]))
                        v2 = _parse_vn_number(".".join(dot_parts[half:]))
                        if v1 is not None and v2 is not None:
                            nums_tail = [v1, v2] + nums_tail
                            raw_num_tokens = [".".join(dot_parts[:half]), ".".join(dot_parts[half:])] + raw_num_tokens
                            text_end_idx = idx
                            continue
                    val = _parse_vn_number(tok)
                    if val is not None:
                        nums_tail.insert(0, val)
                        raw_num_tokens.insert(0, tok)
                        text_end_idx = idx
                        continue
                break

            head_tokens = tokens[:text_end_idx]

            # 2. Nhận diện Mã số TT200 ở đầu dòng (bố cục EY/PwC: "110 1. Tiền và...") hoặc ngay trước cụm số (KPMG: "... 110 5 ...")
            lead_code = ""
            if head_tokens:
                c0 = _normalize_code_token(head_tokens[0])
                if c0 in _ALL_STD_TT200_CODES:
                    lead_code = c0
                    head_tokens = head_tokens[1:]

            tail_code = ""
            if head_tokens:
                c_last = _normalize_code_token(head_tokens[-1])
                if c_last in _ALL_STD_TT200_CODES:
                    tail_code = c_last
                    head_tokens = head_tokens[:-1]
                elif len(head_tokens) >= 2:
                    # Trường hợp cột Thuyết minh (VD: "V.01", "VI.05", "24.1", "27") đứng sau Mã số
                    note_tok = head_tokens[-1]
                    c_prev = _normalize_code_token(head_tokens[-2])
                    if c_prev in _ALL_STD_TT200_CODES and re.fullmatch(r"[IVX0-9]+[.,]?[0-9a-zA-Z]*", note_tok):
                        tail_code = c_prev
                        head_tokens = head_tokens[:-2]

            code_cand = tail_code or lead_code
            label_part = " ".join(head_tokens).strip()

            # 3. Nếu dòng này chỉ có nhãn/mã mà chưa có số tiền ở cuối -> lưu chờ ghép với dòng kế tiếp
            has_real_fin_numbers = any(abs(x) >= 1_000 or x == 0.0 for x in nums_tail) and len(nums_tail) >= 1
            if not nums_tail or not has_real_fin_numbers:
                # Nếu số duy nhất ở cuối thực chất là Mã số TT200 của dòng bị ngắt
                if len(nums_tail) == 1 and not code_cand:
                    c_from_num = _normalize_code_token(raw_num_tokens[0])
                    if c_from_num in _ALL_STD_TT200_CODES:
                        code_cand = c_from_num
                if code_cand or len(re.findall(r"[a-zA-Z\u00C0-\u1EF9]", label_part)) >= 4:
                    if code_cand and code_cand != pending_code:
                        pending_code = code_cand
                        pending_label = label_part
                    else:
                        pending_label = f"{pending_label} {label_part}".strip()
                continue

            # 4. Lọc số cột Thuyết minh / Mã số / Số rác trang bị lọt vào nums_tail
            usable_nums = list(nums_tail)
            usable_raw = list(raw_num_tokens)

            # Loại bỏ số rác nhỏ ở cuối dòng (VD: số thứ tự / rác OCR '1' sau 2 cột tiền tỷ)
            while (
                len(usable_nums) >= 3
                and 0 < abs(usable_nums[-1]) < 100
                and any(abs(v) >= 1_000_000 for v in usable_nums[:-1])
            ):
                usable_nums.pop()
                usable_raw.pop()

            # Nếu chưa bắt được code_cand ở phần chữ, kiểm tra phần tử đầu của usable_nums có phải Mã số TT200 nguyên không
            if not code_cand and len(usable_nums) >= 2:
                first_raw = usable_raw[0].strip("()")
                c_num = _normalize_code_token(first_raw)
                if (
                    "." not in first_raw
                    and "," not in first_raw
                    and c_num in _ALL_STD_TT200_CODES
                    and any(abs(v) >= 10_000 or v == 0.0 for v in usable_nums[1:])
                ):
                    code_cand = c_num
                    usable_nums = usable_nums[1:]
                    usable_raw = usable_raw[1:]

            # Loại bỏ số cột Thuyết minh nhỏ (< 100, không có dấu chấm phân cách nghìn) đứng trước các cột số tiền
            while (
                len(usable_nums) >= 2
                and 0 < abs(usable_nums[0]) < 100
                and "." not in usable_raw[0]
                and (any(abs(v) >= 100_000 for v in usable_nums[1:]) or len(usable_nums) >= 3)
            ):
                usable_nums = usable_nums[1:]
                usable_raw = usable_raw[1:]

            # Xử lý AN TOÀN trường hợp hãn hữu Mã số dính liền bằng dấu chấm vào đầu số tiền cột 1
            # Chỉ tách khi: CHƯA có code_cand, có cột năm trước để đối chiếu độ lớn, và số cột 1 lớn gấp > 80 lần cột 2
            if not code_cand and len(usable_nums) >= 2 and abs(usable_nums[1]) >= 1_000_000:
                m_glued = re.match(r"^([1-4]\d{2}|[1-6]\d)[.,](\d{1,3}(?:[.,]\d{3}){2,})$", usable_raw[0])
                if m_glued and m_glued.group(1) in _ALL_STD_TT200_CODES:
                    stripped_val = _parse_vn_number(m_glued.group(2))
                    if stripped_val is not None and abs(usable_nums[0]) > abs(usable_nums[1]) * 80:
                        code_cand = m_glued.group(1)
                        usable_nums[0] = stripped_val

            if not usable_nums:
                continue

            # Ghép với nhãn/mã đang chờ từ dòng trên nếu dòng hiện tại là dòng tiếp nối
            eff_code = code_cand or pending_code
            if pending_label and (not code_cand or code_cand == pending_code or len(label_part) < 8):
                eff_label = f"{pending_label} {label_part}".strip()
            else:
                eff_label = label_part

            pending_code = ""
            pending_label = ""

            target = _match_row_to_fintrust_code(eff_code, eff_label, stmt_hint)
            if not target:
                continue

            # Lấy tối đa 2 cột số tiền cuối cùng tương ứng [Năm báo cáo, Năm trước]
            if len(usable_nums) > 2:
                usable_nums = usable_nums[-2:]

            is_explicit_interest = target == "22" and (
                eff_code in ("23", "635") or "laivay" in _strip_accents(eff_label).lower().replace(" ", "")
            )
            eff_lbl_clean = _strip_accents(eff_label).lower()
            ocf_force_neg = target == "OCF" and any(
                k in eff_lbl_clean for k in ["su dung vao", "chi cho", "su dung cho"]
            )

            for col_idx, val in enumerate(usable_nums[:2]):
                yr = base_year - col_idx
                v_clean = -abs(val) if ocf_force_neg else val
                curr_map = by_year.setdefault(yr, {})
                if target not in curr_map or curr_map[target] == 0.0:
                    curr_map[target] = v_clean
                elif is_explicit_interest:
                    curr_map[target] = v_clean

    return {yr: _finalize_aux_items(items) for yr, items in by_year.items() if items}


def _ocr_pdf_pages_for_bctc(raw_bytes: bytes, max_scan_pages: int = 30) -> List[str]:
    """
    Chạy OCR tự động (PyMuPDF + Tesseract tiếng Việt) cho các PDF bản quét ảnh.
    Tối ưu tốc độ bằng cơ chế dừng sớm ngay khi đã quét qua CDKT + KQKD + LCTT và chạm trang Thuyết minh (B09).
    """
    import shutil

    try:
        import fitz
        import pytesseract
        from PIL import Image
    except Exception:
        return []

    tess_bin = shutil.which("tesseract")
    if not tess_bin:
        for cand_bin in (
            "/opt/anaconda3/bin/tesseract",
            "/opt/homebrew/bin/tesseract",
            "/usr/local/bin/tesseract",
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        ):
            if os.path.exists(cand_bin):
                tess_bin = cand_bin
                break
    if not tess_bin:
        return []
    pytesseract.pytesseract.tesseract_cmd = tess_bin

    try:
        doc = fitz.open(stream=raw_bytes, filetype="pdf")
    except Exception:
        return []

    ocr_pages: List[str] = []
    seen_stmts: set[str] = set()
    limit = min(len(doc), max_scan_pages)

    try:
        mat = fitz.Matrix(200 / 72, 200 / 72)
        for pno in range(limit):
            pix = doc[pno].get_pixmap(matrix=mat, colorspace=fitz.csGRAY)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            try:
                txt = pytesseract.image_to_string(
                    img,
                    lang="vie+eng",
                    config="--psm 6 -c preserve_interword_spaces=1",
                )
            except Exception:
                txt = pytesseract.image_to_string(img, config="--psm 6")
            ocr_pages.append(txt or "")

            st_type = _detect_statement_type(txt or "")
            if st_type in ("CDKT", "KQKD", "LCTT"):
                seen_stmts.add(st_type)
            elif st_type == "B09" and {"CDKT", "KQKD", "LCTT"}.issubset(seen_stmts):
                # Đã đi qua đủ 3 bảng báo cáo tài chính chính và bắt đầu sang Thuyết minh -> dừng sớm!
                break
    finally:
        doc.close()

    return ocr_pages


def _extract_raw_items_by_year_from_pdf(
    raw_bytes: bytes,
    filename: str = "",
) -> Tuple[Dict[int, Dict[str, float]], int, bool]:
    """
    Trích xuất dữ liệu BCTC đa năm từ tệp PDF.
    Tự động kích hoạt OCR nếu PDF là bản scan ảnh (chỉ có chữ ký số ở trang bìa hoặc thiếu chỉ tiêu cốt lõi).
    Trả về `(by_year_raw, page_count, used_ocr)`.
    """
    pages = _read_pdf_pages_text(raw_bytes, max_pages=35)
    page_count = len(pages)
    base_year = _infer_pdf_base_year(pages, filename=filename)
    by_year = _parse_bctc_pages_to_years(pages, base_year=base_year)

    latest_items = by_year.get(base_year, {})
    core_matched = sum(1 for c, _ in FINTRUST_12_SCHEMA if latest_items.get(c, 0.0) != 0.0)
    has_anchor = latest_items.get("270", 0.0) > 0 and latest_items.get("10", 0.0) > 0

    used_ocr = False
    if core_matched < 6 or not has_anchor:
        ocr_pages = _ocr_pdf_pages_for_bctc(raw_bytes, max_scan_pages=30)
        if ocr_pages:
            page_count = max(page_count, len(ocr_pages))
            ocr_base_year = _infer_pdf_base_year(ocr_pages, filename=filename)
            ocr_by_year = _parse_bctc_pages_to_years(ocr_pages, base_year=ocr_base_year)
            ocr_latest = ocr_by_year.get(ocr_base_year, {})
            ocr_matched = sum(1 for c, _ in FINTRUST_12_SCHEMA if ocr_latest.get(c, 0.0) != 0.0)
            if ocr_matched > core_matched:
                used_ocr = True
                for yr, yr_map in ocr_by_year.items():
                    target_map = by_year.setdefault(yr, {})
                    for k, v in yr_map.items():
                        if k not in target_map or target_map[k] == 0.0:
                            target_map[k] = v

    return by_year, page_count, used_ocr


def _extract_raw_items_from_pdf(raw_bytes: bytes, filename: str = "") -> Tuple[Dict[str, float], int]:
    by_year, page_count, _ = _extract_raw_items_by_year_from_pdf(raw_bytes, filename=filename)
    if not by_year:
        return {}, page_count
    latest_yr = max(by_year.keys())
    return by_year[latest_yr], page_count


def _normalize_to_billions(raw_items: Dict[str, float]) -> Tuple[Dict[str, float], str]:
    """Quy đổi đơn vị về tỷ VNĐ dựa trên quy mô Tổng tài sản / Doanh thu trích xuất."""
    if not raw_items:
        return {}, "tỷ VNĐ"

    anchor = max(
        abs(raw_items.get("270", raw_items.get("200", 0.0))),
        abs(raw_items.get("10", raw_items.get("511", 0.0))),
        max((abs(v) for v in raw_items.values()), default=0.0),
    )
    if anchor >= 1e8:
        scale = 1e9
        detected_unit = "VNĐ ➔ quy đổi sang tỷ VNĐ"
    elif anchor >= 2e5:
        scale = 1e3
        detected_unit = "Triệu VNĐ ➔ quy đổi sang tỷ VNĐ"
    else:
        scale = 1.0
        detected_unit = "tỷ VNĐ"

    scaled: Dict[str, float] = {}
    for code, val in raw_items.items():
        v_bil = val / scale
        # Giá vốn (11/632), Chi phí tài chính/lãi vay (22/635) và các khoản mục Tài sản/Nợ để trong ngoặc âm -> lấy trị tuyệt đối
        if code in ("11", "22", "632", "635", "110", "130", "140", "270", "200", "310", "320", "311"):
            v_bil = abs(v_bil)
        scaled[code] = round(v_bil, 2)
    return scaled, detected_unit


def _build_12_schema_rows(scaled_items: Dict[str, float]) -> List[Dict[str, Any]]:
    """Tạo bảng 12 khoản mục chuẩn FinTrust từ dict số liệu đã quy đổi tỷ VNĐ (không bịa số giả)."""
    rows_out: List[Dict[str, Any]] = []
    for code, label in FINTRUST_12_SCHEMA:
        val = float(scaled_items.get(code, 0.0))
        rows_out.append(
            {
                "Mã Số": code,
                "Khoản Mục Kế Toán": label,
                "Số Gốc OCR (tỷ VNĐ)": val,
                "Số Áp Dụng (tỷ VNĐ)": val,
                "Lý Do Điều Chỉnh (Remark)": "",
            }
        )
    return rows_out


def extract_bctc_from_uploaded_files(
    files: List[Tuple[str, bytes]],
    seed_ticker: str = "",
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Trích xuất trọn bộ 12 khoản mục BCTC chuẩn FinTrust theo TỪNG NĂM từ danh sách tệp PDF/Excel tải lên.
    Trả về `(latest_year_bctc_rows, extraction_info)` trong đó `extraction_info["bctc_by_year"]`
    lưu đầy đủ các năm (VD: `"2022"`, `"2023"`, `"2024"`) để người dùng chọn năm đối soát và tính CCC đa năm.
    """
    # Lưu dữ liệu theo năm; ưu tiên số liệu từ cột năm chính của file năm đó hơn cột so sánh năm trước
    primary_by_year: Dict[int, Dict[str, float]] = {}
    secondary_by_year: Dict[int, Dict[str, float]] = {}
    total_pages = 0
    any_ocr_used = False

    for fname, raw_bytes in files or []:
        ext = os.path.splitext(fname or "")[1].lower()
        fn_years = [int(y) for y in re.findall(r"(?<!\d)(20[12]\d)(?!\d)", fname or "")]
        hint_yr = max(fn_years) if fn_years else 2024

        if ext in (".xlsx", ".xls"):
            file_by_year = _extract_raw_items_by_year_from_excel(raw_bytes, default_year=hint_yr)
        elif ext == ".pdf":
            file_by_year, p_cnt, used_ocr = _extract_raw_items_by_year_from_pdf(raw_bytes, filename=fname)
            total_pages += p_cnt
            any_ocr_used = any_ocr_used or used_ocr
        else:
            file_by_year = {}

        if not file_by_year:
            continue

        file_main_yr = max(file_by_year.keys())
        for yr, item_map in file_by_year.items():
            dest = primary_by_year if yr == file_main_yr else secondary_by_year
            yr_bucket = dest.setdefault(yr, {})
            for k, v in item_map.items():
                if k not in yr_bucket or yr_bucket[k] == 0.0:
                    yr_bucket[k] = v

    all_years = sorted(set(primary_by_year.keys()) | set(secondary_by_year.keys()))
    merged_by_year: Dict[int, Dict[str, float]] = {}
    for yr in all_years:
        combined: Dict[str, float] = dict(secondary_by_year.get(yr, {}))
        for k, v in primary_by_year.get(yr, {}).items():
            if v != 0.0 or k not in combined:
                combined[k] = v
        merged_by_year[yr] = combined

    valid_bctc_by_year: Dict[str, List[Dict[str, Any]]] = {}
    unit_notes: List[str] = []
    matched_per_year: Dict[str, int] = {}

    for yr in all_years:
        scaled_yr, u_note = _normalize_to_billions(merged_by_year[yr])
        m_codes = [c for c, _ in FINTRUST_12_SCHEMA if scaled_yr.get(c, 0.0) != 0.0]
        if len(m_codes) >= 3 and (scaled_yr.get("270", 0.0) > 0 or scaled_yr.get("10", 0.0) > 0):
            valid_bctc_by_year[str(yr)] = _build_12_schema_rows(scaled_yr)
            matched_per_year[str(yr)] = len(m_codes)
            if u_note not in unit_notes:
                unit_notes.append(u_note)

    if valid_bctc_by_year:
        avail_years = sorted(valid_bctc_by_year.keys())
        latest_yr_str = avail_years[-1]
        latest_rows = copy.deepcopy(valid_bctc_by_year[latest_yr_str])
        years_str = f"{avail_years[0]} - {avail_years[-1]}" if len(avail_years) >= 2 else latest_yr_str
        return latest_rows, {
            "mode": "parsed",
            "used_ocr": any_ocr_used,
            "matched_count": matched_per_year[latest_yr_str],
            "matched_per_year": matched_per_year,
            "unit_note": unit_notes[0] if unit_notes else "tỷ VNĐ",
            "years_label": years_str,
            "available_years": avail_years,
            "selected_year": latest_yr_str,
            "bctc_by_year": valid_bctc_by_year,
            "page_count": total_pages,
        }

    # Không trích xuất được BCTC hợp lệ: trả về bảng 0.0 minh bạch (KHÔNG sinh số giả SME gây nhầm lẫn)
    empty_rows = _build_12_schema_rows({})
    fallback_yr = "2024"
    return empty_rows, {
        "mode": "ocr_fallback",
        "failed": True,
        "used_ocr": any_ocr_used,
        "matched_count": 0,
        "unit_note": "Không nhận diện được bảng số liệu BCTC tự động — vui lòng kiểm tra tệp hoặc nhập trực tiếp trên bảng đối soát",
        "years_label": fallback_yr,
        "available_years": [fallback_yr],
        "selected_year": fallback_yr,
        "bctc_by_year": {fallback_yr: copy.deepcopy(empty_rows)},
        "page_count": total_pages,
    }
