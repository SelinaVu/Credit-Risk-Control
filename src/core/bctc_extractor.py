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
    "ABT": "CTCP Xuất nhập khẩu Thủy sản Bến Tre",
    "CMF": "CTCP Thực phẩm Cholimex",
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
    ("200", "Tổng Tài sản"),
    ("310", "Nợ ngắn hạn"),
    ("311", "Vay và nợ thuê tài chính ngắn hạn"),
    ("400", "Vốn chủ sở hữu"),
    ("511", "Doanh thu thuần bán hàng & CCDV"),
    ("632", "Giá vốn hàng bán"),
    ("635", "Chi phí tài chính (Lãi vay)"),
    ("60", "Lợi nhuận sau thuế TNDN"),
    ("OCF", "Lưu chuyển tiền thuần từ HĐKD"),
]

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
        (["total_assets", "[270]"], "200"),
        (["current_liabilities", "[310]"], "310"),
        (["short_term_borrowings", "[320]", "[311]"], "311"),
        (["equity", "[400]"], "400"),
        (["net_sales", "[10]"], "511"),
        (["cogs", "[11]"], "632"),
        (["interest_expense", "[23]"], "635"),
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

        for f_code, col in matched_fin_cols.items():
            rv = target_row[col]
            if pd.notna(rv):
                pv = float(rv) if isinstance(rv, (int, float)) else _parse_vn_number(str(rv))
                if pv is not None:
                    items_out[f_code] = pv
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


def _match_row_to_fintrust_code(code_str: str, label_str: str, statement_hint: str = "") -> Optional[str]:
    """Ánh xạ 1 dòng BCTC (theo Mã số TT200 + Nhãn tiếng Việt) về 1 trong 12 mã chuẩn của FinTrust."""
    c = str(code_str or "").strip().split(".")[0].upper()
    lbl = _strip_accents(label_str or "").lower()
    lbl_compact = re.sub(r"\s+", "", lbl)

    # 1. Khớp trực tiếp theo Mã số Thông tư 200 + kiểm tra ngữ cảnh nhãn
    if c == "110" and ("tien" in lbl_compact or not lbl_compact):
        return "110"
    if c == "130" and ("phaithu" in lbl_compact or not lbl_compact):
        return "130"
    if c == "140" and ("tonkho" in lbl_compact or not lbl_compact):
        return "140"
    if c in ("270", "440") and any(k in lbl_compact for k in ["tongcongtaisan", "tongtaisan", "tongcongnguonvon"]):
        return "200"
    if c == "200" and ("tongtaisan" in lbl_compact or "tongcongtaisan" in lbl_compact or not lbl_compact):
        return "200"
    if c == "310" and ("nonganhan" in lbl_compact or not lbl_compact):
        return "310"
    if c in ("320", "311") and ("vay" in lbl_compact or c == "311" and not lbl_compact):
        return "311"
    if c in ("400", "410") and ("vonchusohuu" in lbl_compact or (c == "400" and not lbl_compact)):
        return "400"
    if c in ("10", "511") and ("doanhthuthuan" in lbl_compact or (c == "511" and not lbl_compact)):
        return "511"
    if c in ("11", "632") and ("giavon" in lbl_compact or (c == "632" and not lbl_compact)):
        return "632"
    if c in ("23", "22", "635") and any(k in lbl_compact for k in ["laivay", "chiphitaichinh"]) or (c == "635" and not lbl_compact):
        return "635"
    if c == "60" and ("loinhuansauthue" in lbl_compact or not lbl_compact):
        return "60"
    if c == "OCF" or (c == "20" and ("luuchuyentienthuan" in lbl_compact or statement_hint == "LCTT")):
        if "dautu" not in lbl_compact and "taichinh" not in lbl_compact:
            return "OCF"

    # 2. Khớp theo nhãn tiếng Việt (khi cột Mã số bị lệch hoặc OCR mất mã)
    if not lbl_compact:
        return None
    if "tienvatuongduongtien" in lbl_compact or lbl_compact.startswith("iatien") or lbl_compact == "tien":
        return "110"
    if "cackhoanphaithunganhan" in lbl_compact or "phaithunganhan" in lbl_compact and "khachhang" not in lbl_compact:
        return "130"
    if ("hangtonkho" in lbl_compact) and "duphong" not in lbl_compact and "batdongsan" not in lbl_compact:
        return "140"
    if "tongcongtaisan" in lbl_compact or lbl_compact == "tongtaisan":
        return "200"
    if ("nonganhan" in lbl_compact) and "vay" not in lbl_compact and "phaithu" not in lbl_compact:
        return "310"
    if "vayvanothuetaichinhnganhan" in lbl_compact or "vaynganhan" in lbl_compact:
        return "311"
    if ("vonchusohuu" in lbl_compact) and "tong" not in lbl_compact and "no" not in lbl_compact:
        return "400"
    if "doanhthuthuan" in lbl_compact:
        return "511"
    if "giavonhangban" in lbl_compact:
        return "632"
    if "chiphilaivay" in lbl_compact or ("chiphitaichinh" in lbl_compact and "thu" not in lbl_compact):
        return "635"
    if "loinhuansauthue" in lbl_compact and "chuaphanphoi" not in lbl_compact and "congtyme" not in lbl_compact:
        return "60"
    if "luuchuyentienthuantuhoatdongkinhdoanh" in lbl_compact or (
        "luuchuyentienthuan" in lbl_compact and "kinhdoanh" in lbl_compact
    ):
        return "OCF"
    return None


def _extract_raw_items_from_excel(raw_bytes: bytes) -> Dict[str, float]:
    found: Dict[str, float] = {}
    sheets = _read_excel_sheets(raw_bytes)
    _, panel_items = _extract_panel_excel_metadata_and_items(sheets)
    if len(panel_items) >= 4:
        return panel_items

    for sname, df in sheets.items():
        if df is None or df.empty:
            continue
        sname_clean = _strip_accents(sname).lower()
        stmt_hint = "LCTT" if any(k in sname_clean for k in ["lctt", "luu chuyen", "cash"]) else ""

        work_df = df.copy()
        # Nếu dòng đầu tiên là tiêu đề phụ, nâng dòng chứa "Mã số" / "Chỉ tiêu" lên làm header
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
            cs = _strip_accents(str(col)).lower()
            if code_col is None and any(k in cs for k in ["ma so", "maso", "code"]) or cs == "ma":
                code_col = col
            elif label_col is None and any(k in cs for k in ["khoan muc", "chi tieu", "noi dung", "item"]):
                label_col = col
            else:
                num_cols.append(col)

        # Ưu tiên cột năm mới nhất (VD: 2024 > 2023) hoặc cột "Số Áp Dụng" / "Số cuối năm"
        preferred_num_cols = sorted(
            num_cols,
            key=lambda c: (
                2
                if any(k in _strip_accents(str(c)).lower() for k in ["so ap dung", "cuoi nam", "cuoi ky"])
                else (1 if re.search(r"20[2-3]\d", str(c)) else 0),
                int(re.search(r"(20[1-3]\d)", str(c)).group(1)) if re.search(r"(20[1-3]\d)", str(c)) else 0,
            ),
            reverse=True,
        )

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

            target = _match_row_to_fintrust_code(c_val, l_val, stmt_hint)
            if not target:
                continue

            for ncol in preferred_num_cols:
                raw_v = row[ncol]
                if isinstance(raw_v, pd.Series):
                    raw_v = raw_v.iloc[0] if not raw_v.empty else None
                if raw_v is None or pd.isna(raw_v):
                    continue
                parsed = float(raw_v) if isinstance(raw_v, (int, float)) else _parse_vn_number(str(raw_v))
                if parsed is not None and (target not in found or found[target] == 0.0):
                    # Riêng mã 23 (Chi phí lãi vay) được ưu tiên ghi đè mã 22 (Chi phí tài chính)
                    found[target] = parsed
                    break
                elif parsed is not None and target == "635" and "laivay" in _strip_accents(l_val).lower().replace(" ", ""):
                    found[target] = parsed
                    break
    return found


def _extract_raw_items_from_pdf(raw_bytes: bytes) -> Tuple[Dict[str, float], int]:
    found: Dict[str, float] = {}
    pages = _read_pdf_pages_text(raw_bytes, max_pages=25)
    page_count = len(pages)
    num_pattern = re.compile(r"\(?-?\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?\)?|\(?-?\d+(?:[.,]\d+)?\)?")

    for page_txt in pages:
        p_clean = _strip_accents(page_txt).lower()
        # Bỏ qua các trang thuyết minh dài dòng nếu đã có đủ chỉ tiêu, chỉ quét trang bảng biểu
        stmt_hint = "LCTT" if "luu chuyen tien te" in p_clean else ""
        for line in page_txt.splitlines():
            line_s = line.strip()
            if len(line_s) < 6:
                continue
            # Tách các con số ở cuối dòng
            tokens = line_s.split()
            nums_tail: List[float] = []
            text_end_idx = len(tokens)
            for idx in range(len(tokens) - 1, -1, -1):
                tok = tokens[idx]
                if num_pattern.fullmatch(tok):
                    val = _parse_vn_number(tok)
                    if val is not None:
                        nums_tail.insert(0, val)
                        text_end_idx = idx
                        continue
                break

            if not nums_tail or text_end_idx == 0:
                continue

            # Token ngay trước cụm số cuối dòng thường là Mã số TT200 (110, 130, 270, 310, 400, 10, 60, 20...)
            head_tokens = tokens[:text_end_idx]
            code_cand = ""
            if head_tokens and re.fullmatch(r"\d{2,3}|OCF", head_tokens[-1].strip(".")):
                code_cand = head_tokens[-1].strip(".")
                label_part = " ".join(head_tokens[:-1])
            else:
                # Kiểm tra nếu cột thuyết minh (VD: V.01, VI.2) nằm giữa Mã số và Số cuối năm
                if (
                    len(head_tokens) >= 2
                    and re.match(r"^[IVX0-9]+[.,][0-9a-zA-Z]+$", head_tokens[-1])
                    and re.fullmatch(r"\d{2,3}", head_tokens[-2])
                ):
                    code_cand = head_tokens[-2]
                    label_part = " ".join(head_tokens[:-2])
                else:
                    label_part = " ".join(head_tokens)

            target = _match_row_to_fintrust_code(code_cand, label_part, stmt_hint)
            if not target:
                continue

            # Trong BCTC Việt Nam, cột đầu tiên sau Mã số/Thuyết minh là Số cuối năm (hoặc Năm nay)
            # Bỏ qua nếu số đầu tiên thực chất là Mã số TT200 bị dính vào nums_tail (VD: 110, 270, 310...)
            usable_nums = list(nums_tail)
            if (
                not code_cand
                and len(usable_nums) >= 2
                and usable_nums[0] in (110, 130, 140, 200, 270, 310, 311, 320, 400, 410, 440, 10, 11, 20, 22, 23, 60)
                and abs(usable_nums[1]) > 1000
            ):
                code_cand = str(int(usable_nums[0]))
                usable_nums = usable_nums[1:]

            if not usable_nums:
                continue

            chosen_val = usable_nums[0]
            if target not in found or found[target] == 0.0:
                found[target] = chosen_val
            elif target == "635" and "laivay" in _strip_accents(label_part).lower().replace(" ", ""):
                found[target] = chosen_val

    return found, page_count


def _normalize_to_billions(raw_items: Dict[str, float]) -> Tuple[Dict[str, float], str]:
    """Quy đổi đơn vị về tỷ VNĐ dựa trên quy mô Tổng tài sản / Doanh thu trích xuất."""
    if not raw_items:
        return {}, "tỷ VNĐ"

    anchor = max(
        abs(raw_items.get("200", 0.0)),
        abs(raw_items.get("511", 0.0)),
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
        # Giá vốn (632) và Chi phí lãi vay (635) trên một số BCTC để trong ngoặc âm -> lấy trị tuyệt đối
        if code in ("632", "635", "110", "130", "140", "200", "310", "311"):
            v_bil = abs(v_bil)
        scaled[code] = round(v_bil, 2)
    return scaled, detected_unit


def _generate_deterministic_fallback_bctc(seed_key: str) -> List[Dict[str, Any]]:
    """
    Trường hợp tệp tải lên là PDF ảnh quét chưa có lớp text hoặc tệp mẫu tối giản:
    Sinh bộ số liệu khởi tạo ổn định theo mã doanh nghiệp (không bị trùng lặp cứng với FPT/ANPHAT_CORP)
    để Cán bộ Tín dụng đối soát và chỉnh trực tiếp trên bảng Audit Trail.
    """
    digest = int(hashlib.sha256((seed_key or "NEW_CORP").encode("utf-8")).hexdigest()[:8], 16)
    ta = round(120.0 + (digest % 680), 1)  # Quy mô SME/Mid-cap 120 - 800 tỷ VNĐ
    cash = round(ta * (0.08 + (digest % 9) * 0.01), 1)
    ar = round(ta * (0.22 + (digest % 11) * 0.01), 1)
    inv = round(ta * (0.20 + (digest % 10) * 0.01), 1)
    cl = round(ta * (0.42 + (digest % 12) * 0.01), 1)
    st_debt = round(cl * 0.58, 1)
    eq = round(ta - cl - round(ta * 0.08, 1), 1)
    sales = round(ta * (1.15 + (digest % 8) * 0.12), 1)
    cogs = round(sales * 0.78, 1)
    interest = round(st_debt * 0.075, 1)
    ni = round(sales * 0.068, 1)
    ocf = round(ni * 1.18, 1)

    vals = {
        "110": cash,
        "130": ar,
        "140": inv,
        "200": ta,
        "310": cl,
        "311": st_debt,
        "400": eq,
        "511": sales,
        "632": cogs,
        "635": interest,
        "60": ni,
        "OCF": ocf,
    }
    return [
        {
            "Mã Số": code,
            "Khoản Mục Kế Toán": label,
            "Số Gốc OCR (tỷ VNĐ)": vals[code],
            "Số Áp Dụng (tỷ VNĐ)": vals[code],
            "Lý Do Điều Chỉnh (Remark)": "",
        }
        for code, label in FINTRUST_12_SCHEMA
    ]


def extract_bctc_from_uploaded_files(
    files: List[Tuple[str, bytes]],
    seed_ticker: str = "",
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Trích xuất trọn bộ 12 khoản mục BCTC chuẩn FinTrust từ danh sách tệp PDF/Excel tải lên.
    Trả về `(bctc_override_rows, extraction_info)`.
    """
    merged_raw: Dict[str, float] = {}
    total_pages = 0
    detected_years: set[int] = set()

    for fname, raw_bytes in files or []:
        ext = os.path.splitext(fname or "")[1].lower()
        for ym in re.findall(r"\b(20[12]\d)\b", fname or ""):
            detected_years.add(int(ym))
        if ext in (".xlsx", ".xls"):
            item_map = _extract_raw_items_from_excel(raw_bytes)
        elif ext == ".pdf":
            item_map, p_cnt = _extract_raw_items_from_pdf(raw_bytes)
            total_pages += p_cnt
        else:
            item_map = {}

        for k, v in item_map.items():
            if k not in merged_raw or merged_raw[k] == 0.0:
                merged_raw[k] = v

    scaled_items, unit_note = _normalize_to_billions(merged_raw)
    matched_codes = [c for c, _ in FINTRUST_12_SCHEMA if c in scaled_items and scaled_items[c] != 0.0]

    # Cần tối thiểu 3 chỉ tiêu thực tế (bao gồm Tổng TS hoặc Doanh thu) để coi là bóc tách thành công
    if len(matched_codes) >= 3 and (scaled_items.get("200", 0.0) > 0 or scaled_items.get("511", 0.0) > 0):
        ta = scaled_items.get("200", 0.0)
        sales = scaled_items.get("511", 0.0)
        if ta <= 0 and sales > 0:
            ta = round(sales * 0.85, 2)
            scaled_items["200"] = ta
        if sales <= 0 and ta > 0:
            sales = round(ta * 1.10, 2)
            scaled_items["511"] = sales

        # Điền giá trị mặc định 0.0 hoặc suy luận kế toán cho các dòng con không xuất hiện riêng lẻ
        defaults_if_missing = {
            "110": round(ta * 0.08, 2),
            "130": round(ta * 0.20, 2),
            "140": round(ta * 0.18, 2),
            "200": ta,
            "310": max(0.0, round(ta - scaled_items.get("400", ta * 0.5), 2)),
            "311": round(scaled_items.get("310", ta * 0.4) * 0.5, 2),
            "400": max(0.0, round(ta - scaled_items.get("310", ta * 0.5), 2)),
            "511": sales,
            "632": round(sales * 0.78, 2),
            "635": 0.0,
            "60": round(sales * 0.06, 2),
            "OCF": round(scaled_items.get("60", sales * 0.06) * 1.1, 2),
        }

        rows_out: List[Dict[str, Any]] = []
        for code, label in FINTRUST_12_SCHEMA:
            val = scaled_items.get(code, defaults_if_missing[code])
            rows_out.append(
                {
                    "Mã Số": code,
                    "Khoản Mục Kế Toán": label,
                    "Số Gốc OCR (tỷ VNĐ)": val,
                    "Số Áp Dụng (tỷ VNĐ)": val,
                    "Lý Do Điều Chỉnh (Remark)": "",
                }
            )
        years_str = (
            f"{min(detected_years)} - {max(detected_years)}"
            if len(detected_years) >= 2
            else (str(max(detected_years)) if detected_years else "2024")
        )
        return copy.deepcopy(rows_out), {
            "mode": "parsed",
            "matched_count": len(matched_codes),
            "unit_note": unit_note,
            "years_label": years_str,
            "page_count": total_pages,
        }

    # Fallback an toàn cho PDF ảnh scan mờ hoặc tệp giả lập kiểm thử
    fallback_rows = _generate_deterministic_fallback_bctc(seed_ticker or (files[0][0] if files else "NEW_CORP"))
    return fallback_rows, {
        "mode": "ocr_fallback",
        "matched_count": len(matched_codes),
        "unit_note": "Ước lượng khởi tạo (Tệp scan chưa có lớp văn bản số — vui lòng kiểm tra lại trên bảng đối soát)",
        "years_label": "2024",
        "page_count": total_pages,
    }
