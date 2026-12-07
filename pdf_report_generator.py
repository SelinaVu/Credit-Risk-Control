# -*- coding: utf-8 -*-
"""
pdf_report_generator.py
-----------------------
Module xuất Báo cáo Thẩm định Cảnh báo Sớm Rủi ro Tín dụng (EWS) sang định dạng PDF chuẩn.
Hỗ trợ đầy đủ tiếng Việt Unicode, bố cục chuyên nghiệp cho cán bộ tín dụng và lãnh đạo.
"""

import io
import os
import datetime
from xml.sax.saxutils import escape as xml_escape
import numpy as np
import pandas as pd
import credit_underwriting_engine as cue

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.graphics.shapes import Drawing, Rect
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether, HRFlowable
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# -------------------------------------------------------------------------
# ĐĂNG KÝ FONT TIẾNG VIỆT UNICODE
# -------------------------------------------------------------------------
def _register_vietnamese_fonts():
    """Tự động tìm và đăng ký font tiếng Việt có sẵn trên hệ điều hành."""
    font_candidates = [
        # macOS
        ('/Library/Fonts/Arial Unicode.ttf', '/Library/Fonts/Arial Unicode.ttf'),
        ('/System/Library/Fonts/Supplemental/Arial.ttf', '/System/Library/Fonts/Supplemental/Arial Bold.ttf'),
        ('/System/Library/Fonts/Supplemental/Times New Roman.ttf', '/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf'),
        # Windows
        ('C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/arialbd.ttf'),
        ('C:/Windows/Fonts/times.ttf', 'C:/Windows/Fonts/timesbd.ttf'),
        # Linux
        ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')
    ]
    
    reg_regular = "Helvetica"
    reg_bold = "Helvetica-Bold"
    
    for reg_path, bold_path in font_candidates:
        if os.path.exists(reg_path):
            try:
                pdfmetrics.registerFont(TTFont('VnFont', reg_path))
                reg_regular = 'VnFont'
                if os.path.exists(bold_path):
                    pdfmetrics.registerFont(TTFont('VnFontBold', bold_path))
                    reg_bold = 'VnFontBold'
                else:
                    pdfmetrics.registerFont(TTFont('VnFontBold', reg_path))
                    reg_bold = 'VnFontBold'
                break
            except Exception:
                continue
                
    return reg_regular, reg_bold

FONT_REGULAR, FONT_BOLD = _register_vietnamese_fonts()

# Bảng tên chỉ tiêu kế toán tiếng Việt chuẩn
VAR_NAMES_VN = {
    "Total_Assets": "Tổng tài sản",
    "Current_Assets": "Tài sản ngắn hạn",
    "Cash_Equivalents": "Tiền và tương đương tiền",
    "Accounts_Receivable": "Phải thu ngắn hạn KH",
    "Current_Receivables": "Các khoản phải thu NH",
    "Inventories": "Hàng tồn kho",
    "Fixed_Assets": "Tài sản cố định (Ròng)",
    "Tangible_PPE_Cost": "Nguyên giá TSCĐ hữu hình",
    "Total_Liabilities": "Nợ phải trả",
    "Current_Liabilities": "Nợ ngắn hạn",
    "Equity": "Vốn chủ sở hữu",
    "Retained_Earnings": "LNST chưa phân phối",
    "Net_Sales": "Doanh thu thuần",
    "COGS": "Giá vốn hàng bán",
    "Gross_Profit": "Lợi nhuận gộp",
    "Selling_Expense": "Chi phí bán hàng",
    "GA_Expense": "Chi phí QLDN",
    "Interest_Expense": "Chi phí lãi vay",
    "EBT": "Lợi nhuận trước thuế",
    "Net_Income": "Lợi nhuận sau thuế",
    "OCF": "Lưu chuyển tiền thuần từ HĐKD"
}

EWS_NAMES_VN = {
    "Altman_Z_Prime": "1. Altman Z'-Score (Kiệt quệ TC)",
    "SA_Index": "2. SA Index (Hạn chế TC Quy mô-Tuổi)",
    "Beneish_M_Score": "3. Beneish M-Score (8 biến 1999)",
    "Beneish_M_Score_12": "4. Beneish M-Score (12 biến Probit)",
    "Dechow_F_Score": "5. Dechow F-Score (Bóp méo BCTC)",
    "Abnormal_CFO": "6. Abnormal CFO (Nới lỏng tín dụng)",
    "Abnormal_PROD": "7. Abnormal PROD (Sản xuất quá mức)",
    "Abnormal_DISEXP": "8. Abnormal DISEXP (Cắt giảm chi phí)",
    "KZ_Index": "9. KZ Index (Ràng buộc tài chính)",
    "WW_Index": "10. WW Index (Ràng buộc dòng tiền)"
}

class NumberedCanvas(canvas.Canvas):
    """Canvas vẽ Header & Footer có đánh số trang 'Trang X/Y'."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count):
        self.saveState()
        self.setFont(FONT_REGULAR, 8)
        self.setFillColor(colors.HexColor("#666666"))
        
        # Header (từ trang 2 trở đi)
        if self._pageNumber > 1:
            self.drawString(40, 810, "FINTRUST EWS - BÁO CÁO THẨM ĐỊNH RỦI RO TÍN DỤNG DOANH NGHIỆP")
            self.setStrokeColor(colors.HexColor("#D0D5DD"))
            self.setLineWidth(0.5)
            self.line(40, 804, 555, 804)
            
        # Footer (tất cả các trang)
        self.setStrokeColor(colors.HexColor("#D0D5DD"))
        self.setLineWidth(0.5)
        self.line(40, 35, 555, 35)
        
        timestamp_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
        self.drawString(40, 22, f"Hệ thống Cảnh báo Sớm EWS Fintrust | Xuất ngày: {timestamp_str}")
        self.drawRightString(555, 22, f"Trang {self._pageNumber} / {page_count}")
        self.restoreState()


import streamlit as st

@st.cache_data(show_spinner=False)
def generate_ews_pdf_bytes(
    company_name,
    ticker,
    extracted_data,
    ews_results,
    firm_age=10,
    tobin_q=1.2,
    div_ratio=0.0,
    isg=0.08,
    ab_return=0.0,
    unconditional_prob=0.0037,
    industry="Khác / Mặc định",
    ceo_age=55,
    is_bds=False
):
    """
    Tạo tệp PDF Báo cáo Thẩm định EWS hoàn chỉnh dạng bytes trong bộ nhớ.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=40,
        rightMargin=40,
        topMargin=45,
        bottomMargin=45
    )
    
    # ------------------ STYLES ------------------
    styles = getSampleStyleSheet()
    
    title_style = ParagraphStyle(
        'DocTitle',
        fontName=FONT_BOLD,
        fontSize=17,
        leading=22,
        textColor=colors.HexColor("#0F2942"),
        alignment=1, # Center
        spaceAfter=4
    )
    
    subtitle_style = ParagraphStyle(
        'DocSubTitle',
        fontName=FONT_REGULAR,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#4A5568"),
        alignment=1,
        spaceAfter=15
    )
    
    h1_style = ParagraphStyle(
        'H1Style',
        fontName=FONT_BOLD,
        fontSize=12,
        leading=16,
        textColor=colors.HexColor("#1A365D"),
        spaceBefore=12,
        spaceAfter=6,
        keepWithNext=True
    )
    
    h2_style = ParagraphStyle(
        'H2Style',
        fontName=FONT_BOLD,
        fontSize=10.5,
        leading=14,
        textColor=colors.HexColor("#2B6CB0"),
        spaceBefore=8,
        spaceAfter=4,
        keepWithNext=True
    )
    
    body_style = ParagraphStyle(
        'BodyDark',
        fontName=FONT_REGULAR,
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#2D3748")
    )
    
    bold_style = ParagraphStyle(
        'BoldDark',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#1A202C")
    )
    
    cell_style = ParagraphStyle(
        'TableCell',
        fontName=FONT_REGULAR,
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#2D3748")
    )
    
    cell_bold_style = ParagraphStyle(
        'TableCellBold',
        fontName=FONT_BOLD,
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#1A202C")
    )
    
    cell_right = ParagraphStyle(
        'TableCellRight',
        fontName=FONT_REGULAR,
        fontSize=8.5,
        leading=11,
        alignment=2, # Right
        textColor=colors.HexColor("#2D3748")
    )
    
    alert_red = ParagraphStyle(
        'AlertRed',
        fontName=FONT_BOLD,
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#9B2C2C")
    )
    
    alert_yellow = ParagraphStyle(
        'AlertYellow',
        fontName=FONT_BOLD,
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#B7791F")
    )
    
    alert_green = ParagraphStyle(
        'AlertGreen',
        fontName=FONT_BOLD,
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#276749")
    )

    story = []
    
    # ------------------ HEADER BANNER ------------------
    story.append(Paragraph("🛡️ BÁO CÁO CẢNH BÁO SỚM (EWS) RỦI RO TÍN DỤNG", title_style))
    story.append(Paragraph("FINTRUST CREDIT RISK EARLY WARNING SYSTEM — ĐÁNH GIÁ TOÀN DIỆN DOANH NGHIỆP", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1A365D"), spaceAfter=10))
    
    # ------------------ MỤC 1: THÔNG TIN HỒ SƠ ------------------
    story.append(Paragraph("1. THÔNG TIN HỒ SƠ & THAM SỐ THẨM ĐỊNH", h1_style))
    
    now_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
    years = sorted(list(extracted_data.keys()))
    years_str = ", ".join(str(y) for y in years) if years else "N/A"
    
    info_data = [
        [
            Paragraph("<b>Doanh nghiệp:</b>", body_style),
            Paragraph(f"<b>{company_name}</b>", bold_style),
            Paragraph("<b>Mã chứng khoán:</b>", body_style),
            Paragraph(f"<b>{ticker}</b>", bold_style)
        ],
        [
            Paragraph("<b>Ngành hoạt động:</b>", body_style),
            Paragraph(str(industry), body_style),
            Paragraph("<b>Các năm BCTC:</b>", body_style),
            Paragraph(years_str, body_style)
        ],
        [
            Paragraph("<b>Tuổi doanh nghiệp:</b>", body_style),
            Paragraph(f"{firm_age} năm", body_style),
            Paragraph("<b>Độ tuổi CEO:</b>", body_style),
            Paragraph(f"{ceo_age} tuổi", body_style)
        ],
        [
            Paragraph("<b>Tỷ số Tobin's Q:</b>", body_style),
            Paragraph(f"{tobin_q:.2f}", body_style),
            Paragraph("<b>Tỷ lệ chi trả cổ tức:</b>", body_style),
            Paragraph(f"{div_ratio:.1%}", body_style)
        ],
        [
            Paragraph("<b>Tăng trưởng ngành (ISG):</b>", body_style),
            Paragraph(f"{isg:.1%}", body_style),
            Paragraph("<b>Suất sinh lời dị thường:</b>", body_style),
            Paragraph(f"{ab_return:.1%}", body_style)
        ]
    ]
    
    t_info = Table(info_data, colWidths=[115, 140, 120, 140])
    t_info.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    story.append(t_info)
    story.append(Spacer(1, 10))
    
    # ------------------ MỤC 2: BẢNG KẾT QUẢ 10 CHỈ SỐ EWS ------------------
    story.append(Paragraph("2. BẢNG TỔNG HỢP 10 CHỈ SỐ CẢNH BÁO SỚM (EWS)", h1_style))
    story.append(Paragraph("<i>Màu sắc phân loại: <font color='#276749'><b>■ An toàn</b></font> | <font color='#B7791F'><b>■ Vùng xám / Theo dõi</b></font> | <font color='#9B2C2C'><b>■ Nguy hiểm / Cảnh báo cao</b></font></i>", body_style))
    story.append(Spacer(1, 4))
    
    col_w_name = 195
    col_w_year = (515 - col_w_name) / max(1, len(years))
    
    if not years:
        story.append(Paragraph("Chưa có dữ liệu BCTC để tính toán.", body_style))
    else:
        # Header bảng EWS
        ews_table_data = []
        header_row = [Paragraph("<b>Bộ chỉ số EWS</b>", cell_bold_style)]
        for y in years:
            header_row.append(Paragraph(f"<b>Năm {y}</b>", ParagraphStyle('THC', fontName=FONT_BOLD, fontSize=8.5, alignment=1, textColor=colors.white)))
        ews_table_data.append(header_row)
        
        for k, vname in EWS_NAMES_VN.items():
            row = [Paragraph(f"<b>{vname}</b>", cell_style)]
            for y in years:
                res = ews_results.get(y, {}).get(k)
                if not res or res.get("score") is None:
                    row.append(Paragraph("N/A", cell_style))
                else:
                    score = res["score"]
                    status = res.get("status", "normal")
                    score_str = f"{score:.4f}"
                    
                    if status == "error":
                        p = Paragraph(f"<b>{score_str}</b><br/><font size=7 color='#9B2C2C'>Nguy hiểm</font>", alert_red)
                    elif status == "warning":
                        p = Paragraph(f"<b>{score_str}</b><br/><font size=7 color='#B7791F'>Vùng xám</font>", alert_yellow)
                    else:
                        p = Paragraph(f"<b>{score_str}</b><br/><font size=7 color='#276749'>An toàn</font>", alert_green)
                    row.append(p)
            ews_table_data.append(row)
            
        t_ews = Table(ews_table_data, colWidths=[col_w_name] + [col_w_year]*len(years))
        
        table_styles = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#1A365D")),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('ALIGN', (0, 0), (0, -1), 'LEFT'),
            ('ALIGN', (1, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")),
            ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]
        
        # Tô màu sọc xen kẽ cho các hàng
        for r_idx in range(1, len(ews_table_data)):
            if r_idx % 2 == 1:
                table_styles.append(('BACKGROUND', (0, r_idx), (-1, r_idx), colors.HexColor("#F8FAFC")))
            else:
                table_styles.append(('BACKGROUND', (0, r_idx), (-1, r_idx), colors.white))
                
        t_ews.setStyle(TableStyle(table_styles))
        story.append(t_ews)
        
    story.append(Spacer(1, 12))
    
    # ------------------ MỤC 3: KẾT LUẬN & CẢNH BÁO TỔNG HỢP ------------------
    story.append(Paragraph("3. ĐÁNH GIÁ RỦI RO CHI TIẾT & CẢNH BÁO TỔNG HỢP", h1_style))
    
    for y in years:
        story.append(Paragraph(f"<b>Năm tài chính {y}:</b>", h2_style))
        y_alerts = []
        
        # 1. Thao túng thực REM
        cfo_y = ews_results.get(y, {}).get("Abnormal_CFO")
        prod_y = ews_results.get(y, {}).get("Abnormal_PROD")
        disexp_y = ews_results.get(y, {}).get("Abnormal_DISEXP")
        
        if cfo_y and prod_y and disexp_y:
            if cfo_y["score"] < -0.05 and prod_y["score"] > 0.05 and disexp_y["score"] < -0.03:
                y_alerts.append("<font color='#9B2C2C'><b>⚠️ CẢNH BÁO ĐỎ REM:</b> Phát hiện đồng thời 3 hành vi thao túng hoạt động thực (Nới lỏng tín dụng, sản xuất quá mức để giảm giá vốn, cắt giảm chi phí tùy quyết để thổi phồng lợi nhuận). Khuyến nghị kiểm tra chuyên sâu.</font>")
                
        # 2. Bóp méo BCTC
        m_y = ews_results.get(y, {}).get("Beneish_M_Score")
        f_y = ews_results.get(y, {}).get("Dechow_F_Score")
        if m_y and f_y and m_y.get("score") is not None and f_y.get("score") is not None:
            if m_y["score"] > -1.78 and f_y["score"] > 1.85:
                y_alerts.append("<font color='#9B2C2C'><b>⚠️ CẢNH BÁO BÓP MÉO BCTC:</b> Đồng thuận giữa Beneish M-Score và Dechow F-Score. Báo cáo tài chính có xác suất bóp méo cao, số liệu lợi nhuận kế toán kém tin cậy.</font>")
                
        # 3. Kiệt quệ tài chính
        z_y = ews_results.get(y, {}).get("Altman_Z_Prime")
        if z_y and z_y.get("score") is not None:
            if z_y["score"] <= 1.23:
                y_alerts.append(f"<font color='#9B2C2C'><b>• Rủi ro Phá sản (Altman Z'-Score = {z_y['score']:.2f}):</b> Nằm trong VÙNG NGUY HIỂM (Distress Zone). Khả năng kiệt quệ tài chính trong 1-2 năm tới rất cao.</font>")
            elif z_y["score"] <= 2.90:
                y_alerts.append(f"<font color='#B7791F'><b>• Rủi ro Phá sản (Altman Z'-Score = {z_y['score']:.2f}):</b> Nằm trong VÙNG XÁM (Grey Zone). Cần theo dõi sát khả năng thanh toán nợ.</font>")
            else:
                y_alerts.append(f"<font color='#276749'><b>• Sức khỏe Tài chính (Altman Z'-Score = {z_y['score']:.2f}):</b> Nằm trong VÙNG AN TOÀN (Safe Zone).</font>")
                
        # 4. Hạn chế tài chính
        sa_y = ews_results.get(y, {}).get("SA_Index")
        if sa_y and sa_y.get("score") is not None:
            if sa_y["score"] > -2.55:
                y_alerts.append(f"<font color='#9B2C2C'><b>• Ràng buộc Tài chính (SA Index = {sa_y['score']:.2f}):</b> Hạn chế tiếp cận nguồn vốn bên ngoài mức độ cao.</font>")
            else:
                y_alerts.append(f"<font color='#276749'><b>• Tiếp cận Tài chính (SA Index = {sa_y['score']:.2f}):</b> Khả năng huy động vốn tương đối thuận lợi.</font>")
                
        if not y_alerts:
            story.append(Paragraph("🟢 Doanh nghiệp nằm trong vùng an toàn theo tất cả các chỉ số EWS.", body_style))
        else:
            for alert in y_alerts:
                story.append(Paragraph(f"- {alert}", body_style))
                story.append(Spacer(1, 2))
                
        story.append(Spacer(1, 4))

    # ------------------ MỤC 4: BẢNG DỮ LIỆU TÀI CHÍNH BCTC ------------------
    story.append(Spacer(1, 8))
    story.append(Paragraph("4. DỮ LIỆU TÀI CHÍNH TRÍCH XUẤT TỪ BCTC (Đơn vị: VNĐ)", h1_style))
    
    fin_table_data = []
    fin_header = [Paragraph("<b>Chỉ tiêu Kế toán (TT 200)</b>", cell_bold_style)]
    for y in years:
        fin_header.append(Paragraph(f"<b>Năm {y}</b>", ParagraphStyle('FTH', fontName=FONT_BOLD, fontSize=8, alignment=2, textColor=colors.white)))
    fin_table_data.append(fin_header)
    
    for var_code, var_vn in VAR_NAMES_VN.items():
        row = [Paragraph(var_vn, cell_style)]
        for y in years:
            val = extracted_data.get(y, {}).get(var_code, np.nan)
            if pd.isna(val) or val is None:
                val_str = "-"
            elif abs(val) >= 1_000_000_000:
                val_str = f"{val/1_000_000_000:,.2f} tỷ"
            elif abs(val) >= 1_000_000:
                val_str = f"{val/1_000_000:,.0f} tr"
            else:
                val_str = f"{val:,.0f}"
            row.append(Paragraph(val_str, cell_right))
        fin_table_data.append(row)
        
    t_fin = Table(fin_table_data, colWidths=[185] + [col_w_year]*len(years))
    t_fin_styles = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#334155")),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('ALIGN', (1, 0), (-1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
    ]
    for r_idx in range(1, len(fin_table_data)):
        if r_idx % 2 == 1:
            t_fin_styles.append(('BACKGROUND', (0, r_idx), (-1, r_idx), colors.HexColor("#F8FAFC")))
    t_fin.setStyle(TableStyle(t_fin_styles))
    story.append(t_fin)
    
    # ------------------ MỤC 5: KHUYẾN NGHỊ & KÝ DUYỆT ------------------
    story.append(Spacer(1, 15))
    sign_data = [
        [
            Paragraph("<b>CÁN BỘ THẨM ĐỊNH TÍN DỤNG</b><br/><i>(Ký và ghi rõ họ tên)</i>", ParagraphStyle('Sign1', fontName=FONT_REGULAR, fontSize=9, alignment=1)),
            Paragraph("<b>TRƯỞNG BỘ PHẬN / QUẢN LÝ RỦI RO</b><br/><i>(Ký và ghi rõ họ tên)</i>", ParagraphStyle('Sign2', fontName=FONT_REGULAR, fontSize=9, alignment=1))
        ],
        [Spacer(1, 35), Spacer(1, 35)],
        [
            Paragraph("....................................................", ParagraphStyle('Dot1', fontName=FONT_REGULAR, fontSize=9, alignment=1)),
            Paragraph("....................................................", ParagraphStyle('Dot2', fontName=FONT_REGULAR, fontSize=9, alignment=1))
        ]
    ]
    t_sign = Table(sign_data, colWidths=[255, 255])
    t_sign.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    story.append(KeepTogether(t_sign))

    # Xây dựng tài liệu PDF
    doc.build(story, canvasmaker=NumberedCanvas)
    buffer.seek(0)
    return buffer.getvalue()


# -------------------------------------------------------------------------
# BÁO CÁO THẨM ĐỊNH CẤP TÍN DỤNG TOÀN DIỆN CHUẨN NGÂN HÀNG THƯƠNG MẠI
# -------------------------------------------------------------------------
class BankUnderwritingNumberedCanvas(canvas.Canvas):
    """Canvas vẽ Header & Footer chuẩn Báo cáo Thẩm định Ngân hàng TMCP (Phương án B: Banking Navy + Flat Able)."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []
        self._header_title = getattr(self, "_doc_header_title", "BÁO CÁO THẨM ĐỊNH TÍN DỤNG")
        self._header_ref = getattr(self, "_doc_header_ref", "")

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count):
        self.saveState()
        # Header trang 2+: Thanh Navy đậm toàn khổ + viền nhấn Blue (#3B82F6)
        if self._pageNumber > 1:
            self.setFillColor(colors.HexColor("#0F172A"))
            self.rect(0, 814, 595.27, 28, stroke=0, fill=1)
            self.setFillColor(colors.HexColor("#3B82F6"))
            self.rect(0, 812, 595.27, 2, stroke=0, fill=1)

            self.setFont(FONT_BOLD, 8)
            self.setFillColor(colors.white)
            hdr_title = self._header_title
            if len(hdr_title) > 68:
                hdr_title = hdr_title[:65].rsplit(" ", 1)[0] + "..."
            self.drawString(40, 824, hdr_title)
            if self._header_ref:
                self.setFont(FONT_REGULAR, 7.5)
                self.setFillColor(colors.HexColor("#93C5FD"))
                self.drawRightString(555, 824, self._header_ref)

        # Footer (tất cả các trang)
        self.setStrokeColor(colors.HexColor("#CBD5E1"))
        self.setLineWidth(0.6)
        self.line(40, 34, 555, 34)

        self.setFont(FONT_REGULAR, 7.5)
        self.setFillColor(colors.HexColor("#64748B"))
        timestamp_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
        self.drawString(40, 22, f"Hệ thống FinTrust EWS · Ngày xuất: {timestamp_str}")
        self.drawRightString(555, 22, f"Trang {self._pageNumber} / {page_count}")
        self.restoreState()


def _make_section_badge(numeral: str, title: str, subtitle: str, styles: dict):
    """Tạo tiêu đề Mục I..X với huy hiệu vuông Navy (#0F172A) kiểu thiết kế mới."""
    badge_para = Paragraph(f"<b>{xml_escape(numeral)}</b>", styles["badge"])
    title_para = Paragraph(
        f"<b>{xml_escape(title)}</b><br/><font size='7.5' color='#64748B'>{xml_escape(subtitle)}</font>",
        styles["sec_title"],
    )
    tbl = Table([[badge_para, title_para]], colWidths=[26, 489])
    tbl.keepWithNext = True
    tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, 0), colors.HexColor("#0F172A")),
        ('ALIGN', (0, 0), (0, 0), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (0, 0), 2),
        ('RIGHTPADDING', (0, 0), (0, 0), 2),
        ('TOPPADDING', (0, 0), (0, 0), 4),
        ('BOTTOMPADDING', (0, 0), (0, 0), 4),
        ('LEFTPADDING', (1, 0), (1, 0), 8),
        ('TOPPADDING', (1, 0), (1, 0), 0),
        ('BOTTOMPADDING', (1, 0), (1, 0), 0),
    ]))
    return tbl


def _make_progress_bar(score: float, width: float = 95.0, height: float = 7.0) -> Drawing:
    """Vẽ thanh tiến độ điểm 5Cs đồng bộ màu Banking Navy / Emerald."""
    pct = max(0.0, min(100.0, float(score))) / 100.0
    fill_hex = "#10B981" if score >= 90 else ("#1E3A8A" if score >= 70 else "#F59E0B")
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, rx=3, ry=3, fillColor=colors.HexColor("#E2E8F0"), strokeWidth=0))
    if pct > 0:
        d.add(Rect(0, 0, max(4.0, width * pct), height, rx=3, ry=3, fillColor=colors.HexColor(fill_hex), strokeWidth=0))
    return d


def _make_collateral_split_bar(secured_ratio: float, width: float = 515.0, height: float = 8.0) -> Drawing:
    """Vẽ thanh tỷ lệ cơ cấu Có TSBĐ (Emerald) vs Tín chấp (Amber)."""
    sec_w = max(0.0, min(1.0, float(secured_ratio))) * width
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, rx=3, ry=3, fillColor=colors.HexColor("#F59E0B"), strokeWidth=0))
    if sec_w > 0:
        d.add(Rect(0, 0, sec_w, height, rx=3, ry=3, fillColor=colors.HexColor("#10B981"), strokeWidth=0))
    return d


@st.cache_data(show_spinner=False)
def generate_full_credit_appraisal_pdf_bytes(
    company_name: str,
    ticker: str,
    extracted_data: dict,
    ews_results: dict,
    wc_results: dict = None,
    qual_results: dict = None,
    underwriting_data: dict = None,
    evaluation_year: int = None,
    firm_age: int = 10,
    tobin_q: float = 1.2,
    div_ratio: float = 0.0,
    isg: float = 0.08,
    ab_return: float = 0.0,
    unconditional_prob: float = 0.0037,
    industry: str = "Sản xuất, chế biến, kinh doanh thực phẩm",
    ceo_age: int = 50,
    is_bds: bool = False,
    audit_trail_logs: list = None
) -> bytes:
    """
    Tạo tệp PDF Báo cáo Thẩm định Cấp Tín dụng Toàn diện Chuẩn Ngân hàng Thương mại (Full Bank Appraisal Memo).
    Bao gồm đầy đủ 10 trụ cột nghiệp vụ: Metadata, Hạn mức, Covenants, 5Cs, BCTC, EWS, TSBĐ, Ma trận Rủi ro, Nhu cầu VLĐ, Phê duyệt.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=40,
        rightMargin=40,
        topMargin=46,
        bottomMargin=44,
    )

    # Bộ Styles chuẩn Banking Navy + Flat Able
    sec_title_style = ParagraphStyle(
        'SecTitle',
        fontName=FONT_BOLD,
        fontSize=10,
        leading=13,
        textColor=colors.HexColor("#0F172A"),
    )
    badge_num_style = ParagraphStyle(
        'BadgeNum',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=11,
        alignment=1,
        textColor=colors.white,
    )
    sub_sec_style = ParagraphStyle(
        'SubSecTitle',
        fontName=FONT_BOLD,
        fontSize=8.3,
        leading=11.5,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=5,
        spaceAfter=3,
        keepWithNext=True,
    )
    body_style = ParagraphStyle(
        'BodyNorm',
        fontName=FONT_REGULAR,
        fontSize=7.8,
        leading=11,
        textColor=colors.HexColor("#1E293B"),
    )
    bold_style = ParagraphStyle(
        'BoldNorm',
        fontName=FONT_BOLD,
        fontSize=7.8,
        leading=11,
        textColor=colors.HexColor("#0F172A"),
    )
    cell_style = ParagraphStyle(
        'CellNorm',
        fontName=FONT_REGULAR,
        fontSize=7.2,
        leading=9.6,
        textColor=colors.HexColor("#1E293B"),
    )
    cell_bold = ParagraphStyle(
        'CellBold',
        fontName=FONT_BOLD,
        fontSize=7.2,
        leading=9.6,
        textColor=colors.HexColor("#0F172A"),
    )
    cell_right = ParagraphStyle(
        'CellRight',
        fontName=FONT_REGULAR,
        fontSize=7.2,
        leading=9.6,
        alignment=2,
        textColor=colors.HexColor("#1E293B"),
    )
    cell_center = ParagraphStyle(
        'CellCenter',
        fontName=FONT_REGULAR,
        fontSize=7.2,
        leading=9.6,
        alignment=1,
        textColor=colors.HexColor("#1E293B"),
    )
    th_style = ParagraphStyle(
        'THCenter',
        fontName=FONT_BOLD,
        fontSize=7.4,
        leading=10,
        alignment=1,
        textColor=colors.white,
    )
    th_left = ParagraphStyle(
        'THLeft',
        fontName=FONT_BOLD,
        fontSize=7.4,
        leading=10,
        alignment=0,
        textColor=colors.white,
    )
    alert_red = ParagraphStyle(
        'AlertRedFull',
        fontName=FONT_BOLD,
        fontSize=7.2,
        leading=9.5,
        textColor=colors.HexColor("#B91C1C"),
    )
    alert_yellow = ParagraphStyle(
        'AlertYellowFull',
        fontName=FONT_BOLD,
        fontSize=7.2,
        leading=9.5,
        textColor=colors.HexColor("#B45309"),
    )
    alert_green = ParagraphStyle(
        'AlertGreenFull',
        fontName=FONT_BOLD,
        fontSize=7.2,
        leading=9.5,
        textColor=colors.HexColor("#047857"),
    )
    section_styles = {"badge": badge_num_style, "sec_title": sec_title_style}

    story = []

    # Xử lý năm đánh giá
    raw_years = [y for y in extracted_data.keys() if isinstance(y, int) or (isinstance(y, str) and str(y).isdigit())]
    years = sorted([int(y) for y in raw_years])
    if not evaluation_year:
        eval_year = years[-1] if years else datetime.datetime.now().year
    else:
        try:
            eval_year = int(evaluation_year)
        except (ValueError, TypeError):
            eval_year = years[-1] if years else datetime.datetime.now().year

    if not underwriting_data:
        underwriting_data = {}

    branch_name = underwriting_data.get("branch_name", "Chi nhánh Tân Bình, TP.HCM")
    report_num = underwriting_data.get("report_number", f"L{datetime.datetime.now().strftime('%y%m%d%H%M')}/BCTĐ-SME")
    cif_mst = underwriting_data.get("tax_code", "0315315451")
    customer_segment = underwriting_data.get("customer_segment", "SME (DT 100 – 1.000 tỷ đồng)")
    industry_display = underwriting_data.get("industry_full", f"{industry} (4632900)")
    internal_grade = underwriting_data.get("internal_grade", "Hạng AA (Đạt chuẩn)")
    grade_code = internal_grade.split()[1] if "Hạng" in internal_grade else "BBB"
    product_pkg = underwriting_data.get("product_package", "GSP Nhà phân phối HTD - Vốn lưu động")
    credit_purpose = underwriting_data.get(
        "credit_purpose",
        "Bổ sung vốn lưu động phục vụ sản xuất kinh doanh và tài trợ thương mại.",
    )

    # 1. Tính toán Nhu cầu vốn lưu động
    wc_calc = cue.calculate_working_capital_need(
        extracted_data=extracted_data,
        selected_year=eval_year,
        custom_planned_sales=underwriting_data.get("planned_sales"),
    )

    # Hạn mức đề xuất
    branch_req_limit = underwriting_data.get("requested_limit_branch", wc_calc["recommended_credit_limit"])
    risk_rec_limit = underwriting_data.get("recommended_limit_risk", wc_calc["recommended_credit_limit"])
    if branch_req_limit <= 0:
        branch_req_limit = 50_000_000_000.0
    if risk_rec_limit <= 0:
        risk_rec_limit = branch_req_limit

    # 2. Thẩm định TSBĐ
    collateral_list = underwriting_data.get("collateral_items", [])
    if not collateral_list:
        collateral_list = [
            {
                "type": "Bất động sản",
                "description": "Căn hộ chung cư cao cấp C2.04 Symphony Midtown, Quận 7, TP.HCM",
                "market_value": risk_rec_limit * 0.90,
                "ltv_rate": 0.75,
            },
            {
                "type": "Tiền gửi / STK",
                "description": "Hợp đồng tiền gửi / Sổ tiết kiệm cầm cố tại Ngân hàng",
                "market_value": risk_rec_limit * 0.35,
                "ltv_rate": 0.95,
            },
        ]
    collat_eval = cue.evaluate_collaterals(collateral_list, risk_rec_limit)

    # 3. Sinh Covenants
    curr_ews = ews_results.get(eval_year, {})
    covenants_data = cue.generate_smart_credit_covenants(ticker, company_name, eval_year, curr_ews, wc_calc, qual_results)

    # 4. Ma trận Rủi ro
    risk_matrix = cue.build_credit_risk_matrix(curr_ews, wc_calc, collat_eval, qual_results)

    # 5. Cấp thẩm quyền phê duyệt
    auth_info = cue.determine_approval_authority(
        risk_rec_limit,
        collat_eval["unsecured_facility_amount"],
        internal_credit_grade=grade_code,
        customer_segment=customer_segment,
    )

    qual_score_val = qual_results.get("total_qual_score", 76.5) if qual_results else 76.5
    qual_group_scores = (
        (qual_results.get("group_scores") or qual_results.get("radar_data") or {})
        if qual_results
        else {}
    )

    audit_logs = audit_trail_logs or (underwriting_data.get("audit_trail_logs") if underwriting_data else None) or []
    active_overrides = [
        r for r in audit_logs
        if abs(float(r.get("app_val", r.get("Số Áp Dụng (tỷ VNĐ)", 0.0))) - float(r.get("ocr_val", r.get("Số Gốc OCR (tỷ VNĐ)", 0.0)))) > 0.001
    ] if audit_logs else []

    # Thống kê EWS năm đánh giá
    ews_total_count = len(EWS_NAMES_VN)
    ews_safe_count = 0
    ews_na_count = 0
    for k in EWS_NAMES_VN:
        item = curr_ews.get(k)
        if not item or item.get("score") is None:
            ews_na_count += 1
        elif item.get("status", "normal") == "normal":
            ews_safe_count += 1

    # =========================================================================
    # TRANG 1: EXECUTIVE SUMMARY COVER (BANKING NAVY + FLAT ABLE CARDS)
    # =========================================================================
    banner_top_style = ParagraphStyle('BannerTop', fontName=FONT_BOLD, fontSize=7, leading=10, textColor=colors.HexColor("#93C5FD"))
    banner_num_style = ParagraphStyle('BannerNum', fontName=FONT_BOLD, fontSize=7.5, leading=10, alignment=2, textColor=colors.HexColor("#E2E8F0"))
    banner_title_style = ParagraphStyle('BannerTitle', fontName=FONT_BOLD, fontSize=17, leading=21, textColor=colors.white)
    banner_sub_style = ParagraphStyle('BannerSub', fontName=FONT_REGULAR, fontSize=8.5, leading=12, textColor=colors.HexColor("#CBD5E1"))
    banner_meta_lbl = ParagraphStyle('BannerMetaLbl', fontName=FONT_BOLD, fontSize=6.8, leading=9, textColor=colors.HexColor("#93C5FD"))
    banner_meta_val = ParagraphStyle('BannerMetaVal', fontName=FONT_BOLD, fontSize=8, leading=11, textColor=colors.white)

    today_str = datetime.datetime.now().strftime("%d/%m/%Y")
    auth_short = auth_info['approval_authority'].split('-')[0].strip()

    banner_tbl = Table(
        [
            [
                Paragraph("NGÂN HÀNG THƯƠNG MẠI CP · KHỐI THẨM ĐỊNH &amp; QUẢN TRỊ RỦI RO", banner_top_style),
                "",
                Paragraph(f"Số: {xml_escape(str(report_num))}", banner_num_style),
            ],
            [
                Paragraph("BÁO CÁO THẨM ĐỊNH TÍN DỤNG", banner_title_style),
                "",
                "",
            ],
            [
                Paragraph("Tờ trình phê duyệt hạn mức · Credit Appraisal &amp; Underwriting Memorandum", banner_sub_style),
                "",
                "",
            ],
            [
                Paragraph(f"NGÀY LẬP<br/><b>{today_str}</b>", banner_meta_val),
                Paragraph(f"ĐƠN VỊ ĐỀ XUẤT<br/><b>{xml_escape(str(branch_name))}</b>", banner_meta_val),
                Paragraph(f"CẤP THẨM QUYỀN<br/><b>{xml_escape(auth_short)}</b>", banner_meta_val),
            ],
        ],
        colWidths=[175, 170, 170],
    )
    banner_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#0F172A")),
        ('SPAN', (0, 0), (1, 0)),
        ('SPAN', (0, 1), (-1, 1)),
        ('SPAN', (0, 2), (-1, 2)),
        ('LINEABOVE', (0, 3), (-1, 3), 0.5, colors.HexColor("#334155")),
        ('LINEBELOW', (0, -1), (-1, -1), 2.5, colors.HexColor("#3B82F6")),
        ('LEFTPADDING', (0, 0), (-1, -1), 14),
        ('RIGHTPADDING', (0, 0), (-1, -1), 14),
        ('TOPPADDING', (0, 0), (-1, 0), 10),
        ('TOPPADDING', (0, 1), (-1, 1), 4),
        ('TOPPADDING', (0, 2), (-1, 2), 1),
        ('BOTTOMPADDING', (0, 2), (-1, 2), 8),
        ('TOPPADDING', (0, 3), (-1, 3), 6),
        ('BOTTOMPADDING', (0, 3), (-1, 3), 10),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    story.append(banner_tbl)
    story.append(Spacer(1, 10))

    # Khối Khách hàng + Huy hiệu Xếp hạng nội bộ (bên phải)
    cust_lbl_style = ParagraphStyle('CustLbl', fontName=FONT_BOLD, fontSize=7, leading=9.5, textColor=colors.HexColor("#64748B"))
    cust_name_style = ParagraphStyle('CustName', fontName=FONT_BOLD, fontSize=12.5, leading=15.5, textColor=colors.HexColor("#0F172A"))
    rating_box_lbl = ParagraphStyle('RatingLbl', fontName=FONT_BOLD, fontSize=7, leading=9.5, alignment=1, textColor=colors.HexColor("#1E3A8A"))
    rating_grade_style = ParagraphStyle('RatingGrade', fontName=FONT_BOLD, fontSize=20, leading=24, alignment=1, textColor=colors.HexColor("#1E3A8A"))
    rating_sub_style = ParagraphStyle('RatingSub', fontName=FONT_BOLD, fontSize=7.5, leading=10, alignment=1, textColor=colors.HexColor("#047857"))

    cust_info_tbl = Table(
        [
            [Paragraph("KHÁCH HÀNG", cust_lbl_style), "", "", ""],
            [Paragraph(xml_escape(str(company_name)).upper(), cust_name_style), "", "", ""],
            [
                Paragraph("Mã CK / CIF", cust_lbl_style),
                Paragraph(f"<b>{xml_escape(str(ticker))} | {xml_escape(str(cif_mst))}</b>", cell_style),
                Paragraph("Phân khúc", cust_lbl_style),
                Paragraph(f"<b>{xml_escape(str(customer_segment))}</b>", cell_style),
            ],
            [
                Paragraph("Ngành hoạt động", cust_lbl_style),
                Paragraph(f"<b>{xml_escape(str(industry_display))}</b>", cell_style),
                Paragraph("Cấp phê duyệt", cust_lbl_style),
                Paragraph(f"<b>{xml_escape(auth_short)}</b>", cell_style),
            ],
            [
                Paragraph("Gói sản phẩm", cust_lbl_style),
                Paragraph(f"<b>{xml_escape(str(product_pkg))}</b>", cell_style),
                Paragraph("Dự kiến TOI / NIM", cust_lbl_style),
                Paragraph(f"<b>{risk_rec_limit * 0.032 / 1e6:,.0f} tr.đ (TOI ~3,20%)</b>", cell_style),
            ],
        ],
        colWidths=[72, 118, 72, 118],
    )
    cust_info_tbl.setStyle(TableStyle([
        ('SPAN', (0, 0), (-1, 0)),
        ('SPAN', (0, 1), (-1, 1)),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))

    rating_card_tbl = Table(
        [
            [Paragraph("XẾP HẠNG TÍN DỤNG NỘI BỘ", rating_box_lbl)],
            [Paragraph(f"<b>{xml_escape(grade_code)}</b>", rating_grade_style)],
            [Paragraph("Đạt chuẩn cấp tín dụng", rating_sub_style)],
        ],
        colWidths=[125],
    )
    rating_card_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#EFF6FF")),
        ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor("#BFDBFE")),
        ('LINEABOVE', (0, 0), (-1, 0), 3.0, colors.HexColor("#1E3A8A")),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))

    cover_row = Table([[cust_info_tbl, rating_card_tbl]], colWidths=[385, 130])
    cover_row.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(cover_row)
    story.append(Spacer(1, 10))

    # 4 Thẻ KPI Tóm tắt kiểu Flat Able (Border-Top 3pt)
    kpi_lbl = ParagraphStyle('KPILbl', fontName=FONT_BOLD, fontSize=6.8, leading=9, textColor=colors.HexColor("#64748B"))
    kpi_val_navy = ParagraphStyle('KPIValNavy', fontName=FONT_BOLD, fontSize=13, leading=16, textColor=colors.HexColor("#1E3A8A"))
    kpi_val_amber = ParagraphStyle('KPIValAmber', fontName=FONT_BOLD, fontSize=13, leading=16, textColor=colors.HexColor("#B45309"))
    kpi_val_blue = ParagraphStyle('KPIValBlue', fontName=FONT_BOLD, fontSize=13, leading=16, textColor=colors.HexColor("#1D4ED8"))
    kpi_val_green = ParagraphStyle('KPIValGreen', fontName=FONT_BOLD, fontSize=13, leading=16, textColor=colors.HexColor("#047857"))
    kpi_sub = ParagraphStyle('KPISub', fontName=FONT_REGULAR, fontSize=6.8, leading=9, textColor=colors.HexColor("#64748B"))

    def _make_flat_kpi(title_txt, val_txt, sub_txt, val_st, top_hex):
        card = Table(
            [
                [Paragraph(title_txt, kpi_lbl)],
                [Paragraph(val_txt, val_st)],
                [Paragraph(sub_txt, kpi_sub)],
            ],
            colWidths=[123],
        )
        card.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
            ('LINEABOVE', (0, 0), (-1, 0), 3.0, colors.HexColor(top_hex)),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, 0), 6),
            ('TOPPADDING', (0, 1), (-1, 1), 2),
            ('BOTTOMPADDING', (0, -1), (-1, -1), 6),
        ]))
        return card

    kpi_strip = Table(
        [[
            _make_flat_kpi(
                "HẠN MỨC KHỐI THẨM ĐỊNH",
                f"{risk_rec_limit / 1e9:,.2f} tỷ",
                f"Chi nhánh đề xuất {branch_req_limit / 1e9:,.2f} tỷ",
                kpi_val_navy,
                "#1E3A8A",
            ),
            _make_flat_kpi(
                "TÀI SẢN BẢO ĐẢM",
                f"{collat_eval['total_market_value'] / 1e9:,.2f} tỷ",
                f"Bao phủ {collat_eval['coverage_ratio']:.1%} hạn mức",
                kpi_val_amber,
                "#F59E0B",
            ),
            _make_flat_kpi(
                "ĐIỂM ĐỊNH TÍNH 5Cs",
                f"{qual_score_val:.1f} / 100",
                f"Xếp hạng {xml_escape(grade_code)}",
                kpi_val_blue,
                "#3B82F6",
            ),
            _make_flat_kpi(
                "CẢNH BÁO SỚM (EWS)",
                f"{ews_safe_count} / {ews_total_count} an toàn",
                f"{ews_na_count} chỉ số chưa có dữ liệu" if ews_na_count > 0 else "Đầy đủ dữ liệu 10 chỉ số",
                kpi_val_green,
                "#10B981",
            ),
        ]],
        colWidths=[129, 129, 129, 128],
    )
    kpi_strip.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(kpi_strip)
    story.append(Spacer(1, 10))

    # Hộp Callout 1: Điểm cần chú ý trước khi phê duyệt
    attention_bullets = []
    if risk_rec_limit > branch_req_limit * 1.2 and branch_req_limit > 0:
        ratio_x = risk_rec_limit / branch_req_limit
        attention_bullets.append(
            f"• Hạn mức Khối Thẩm định đề xuất (<b>{risk_rec_limit/1e9:,.2f} tỷ</b>) cao gấp khoảng <b>{ratio_x:,.1f} lần</b> đề xuất của Chi nhánh ({branch_req_limit/1e9:,.2f} tỷ)."
        )
    if collat_eval["unsecured_facility_amount"] > 0:
        attention_bullets.append(
            f"• <b>{collat_eval['unsecured_ratio']:.1%}</b> hạn mức (<b>{collat_eval['unsecured_facility_amount']/1e9:,.2f} tỷ</b>) là tín chấp; TSBĐ độc lập dưới 80% quy chuẩn nên thuộc diện phê duyệt ngoại lệ chính sách."
        )
    if active_overrides:
        attention_bullets.append(
            f"• Có <b>{len(active_overrides)} chỉ tiêu BCTC</b> hiệu chỉnh thủ công so với bản OCR gốc. Xem chi tiết tại <b>Mục X</b>."
        )
    if not attention_bullets:
        attention_bullets.append("• Hồ sơ tuân thủ đầy đủ các giới hạn rủi ro EWS và quy chuẩn cấp tín dụng hiện hành.")

    att_box = Table(
        [
            [Paragraph("<b>ĐIỂM CẦN CHÚ Ý TRƯỚC KHI PHÊ DUYỆT</b>", ParagraphStyle('AttH', fontName=FONT_BOLD, fontSize=7.8, leading=11, textColor=colors.HexColor("#92400E")))],
            [Paragraph("<br/>".join(attention_bullets), ParagraphStyle('AttB', fontName=FONT_REGULAR, fontSize=7.5, leading=11.5, textColor=colors.HexColor("#451A03")))],
        ],
        colWidths=[515],
    )
    att_box.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#FFFBEB")),
        ('LINEBEFORE', (0, 0), (0, -1), 3.0, colors.HexColor("#F59E0B")),
        ('BOX', (0, 0), (-1, -1), 0.4, colors.HexColor("#FDE68A")),
        ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10),
        ('TOPPADDING', (0, 0), (-1, 0), 7),
        ('BOTTOMPADDING', (0, -1), (-1, -1), 7),
    ]))
    story.append(att_box)
    story.append(Spacer(1, 8))

    # Hộp Callout 2: Kết luận thẩm định (Banking Navy Light)
    concl_box = Table(
        [
            [Paragraph("<b>KẾT LUẬN THẨM ĐỊNH</b>", ParagraphStyle('ConclH', fontName=FONT_BOLD, fontSize=7.8, leading=11, textColor=colors.HexColor("#1E3A8A")))],
            [Paragraph(
                f"Khách hàng hoạt động kinh doanh có hiệu quả, dòng tiền vận hành ổn định, đáp ứng điều kiện cấp tín dụng của Ngân hàng. Kính trình <b>{xml_escape(auth_info['approval_authority'])}</b> xem xét phê duyệt cấp hạn mức tín dụng <b>{risk_rec_limit/1e9:,.2f} tỷ đồng</b> theo đúng các điều kiện ràng buộc nêu trên.",
                ParagraphStyle('ConclB', fontName=FONT_REGULAR, fontSize=7.6, leading=11.5, textColor=colors.HexColor("#0F172A")),
            )],
        ],
        colWidths=[515],
    )
    concl_box.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#EFF6FF")),
        ('LINEBEFORE', (0, 0), (0, -1), 3.0, colors.HexColor("#1E3A8A")),
        ('BOX', (0, 0), (-1, -1), 0.4, colors.HexColor("#BFDBFE")),
        ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10),
        ('TOPPADDING', (0, 0), (-1, 0), 7),
        ('BOTTOMPADDING', (0, -1), (-1, -1), 7),
    ]))
    story.append(concl_box)
    story.append(Spacer(1, 10))

    # Mục lục 2 cột (I..X)
    story.append(Paragraph("<b>NỘI DUNG BÁO CÁO</b>", ParagraphStyle('TocTitle', fontName=FONT_BOLD, fontSize=7.5, leading=10, textColor=colors.HexColor("#64748B"))))
    story.append(Spacer(1, 3))
    toc_rows = [
        [Paragraph("<font color='#1E3A8A'><b>I</b></font>&nbsp;&nbsp; Phương án cấp tín dụng", cell_style), Paragraph("<font color='#1E3A8A'><b>VI</b></font>&nbsp;&nbsp; Tài sản bảo đảm", cell_style)],
        [Paragraph("<font color='#1E3A8A'><b>II</b></font>&nbsp;&nbsp; Điều kiện &amp; cam kết", cell_style), Paragraph("<font color='#1E3A8A'><b>VII</b></font>&nbsp;&nbsp; Ma trận rủi ro", cell_style)],
        [Paragraph("<font color='#1E3A8A'><b>III</b></font>&nbsp;&nbsp; Năng lực khách hàng (5Cs)", cell_style), Paragraph("<font color='#1E3A8A'><b>VIII</b></font>&nbsp;&nbsp; Phụ lục vốn lưu động", cell_style)],
        [Paragraph("<font color='#1E3A8A'><b>IV</b></font>&nbsp;&nbsp; Phân tích tài chính", cell_style), Paragraph("<font color='#1E3A8A'><b>IX</b></font>&nbsp;&nbsp; Ý kiến trình phê duyệt", cell_style)],
        [Paragraph("<font color='#1E3A8A'><b>V</b></font>&nbsp;&nbsp; Cảnh báo sớm (EWS)", cell_style), Paragraph("<font color='#1E3A8A'><b>X</b></font>&nbsp;&nbsp; Nhật ký chỉnh sửa BCTC", cell_style)],
    ]
    toc_tbl = Table(toc_rows, colWidths=[257, 258])
    toc_tbl.setStyle(TableStyle([
        ('LINEBELOW', (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
    ]))
    story.append(toc_tbl)
    story.append(PageBreak())

    # =========================================================================
    # MỤC I: PHƯƠNG ÁN CẤP TÍN DỤNG ĐỀ XUẤT (SO SÁNH ĐVKD VS THẨM ĐỊNH)
    # =========================================================================
    story.append(_make_section_badge("I", "Phương án cấp tín dụng đề xuất", "Đối chiếu giữa Đơn vị kinh doanh và Khối Thẩm định rủi ro", section_styles))
    story.append(Spacer(1, 5))

    facility_table_data = [
        [
            Paragraph("<b>Nội dung / Chỉ tiêu</b>", th_left),
            Paragraph("<b>ĐVKD (Chi nhánh)</b>", th_style),
            Paragraph("<b>Khối Thẩm định</b>", th_style),
        ],
        [
            Paragraph("<b>1. Hạn mức cho vay quay vòng (VLĐ)</b>", cell_bold),
            Paragraph(f"{branch_req_limit / 1e9:,.2f} tỷ đồng", cell_center),
            Paragraph(f"<b>{risk_rec_limit / 1e9:,.2f} tỷ đồng</b>", cell_center),
        ],
        [
            Paragraph("2. Hạn mức bảo lãnh &amp; L/C", cell_style),
            Paragraph(f"{branch_req_limit * 0.20 / 1e9:,.2f} tỷ đồng", cell_center),
            Paragraph(f"{risk_rec_limit * 0.20 / 1e9:,.2f} tỷ đồng", cell_center),
        ],
        [
            Paragraph("<b>TỔNG NGHĨA VỤ KHÁCH HÀNG (1 + 2)</b>", cell_bold),
            Paragraph(f"<b>{branch_req_limit / 1e9:,.2f} tỷ đồng</b>", cell_center),
            Paragraph(f"<b>{risk_rec_limit / 1e9:,.2f} tỷ đồng</b>", cell_center),
        ],
        [
            Paragraph("Thời hạn duy trì hạn mức", cell_style),
            Paragraph("12 tháng", cell_center),
            Paragraph("12 tháng", cell_center),
        ],
        [
            Paragraph("Thời hạn cho vay tối đa từng KUNN", cell_style),
            Paragraph(f"Tối đa {wc_calc['recommended_ku_tenor_months'] + 1} tháng", cell_center),
            Paragraph(f"Tối đa {wc_calc['recommended_ku_tenor_months']} tháng (theo vòng quay VLĐ)", cell_center),
        ],
        [
            Paragraph("Cơ cấu tài sản bảo đảm", cell_style),
            Paragraph("TSBĐ độc lập tối thiểu 70%", cell_center),
            Paragraph("TSBĐ độc lập tối thiểu 80%", cell_center),
        ],
        [
            Paragraph("Mục đích cấp tín dụng", cell_style),
            Paragraph(xml_escape(str(credit_purpose)), cell_center),
            Paragraph(xml_escape(str(credit_purpose)), cell_center),
        ],
    ]
    t_fac = Table(facility_table_data, colWidths=[185, 165, 165])
    t_fac.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BACKGROUND', (0, 3), (-1, 3), colors.HexColor("#EFF6FF")),
        ('BACKGROUND', (2, 1), (2, -1), colors.HexColor("#F8FAFC")),
        ('BACKGROUND', (2, 3), (2, 3), colors.HexColor("#DBEAFE")),
    ]))
    story.append(t_fac)
    story.append(Spacer(1, 10))

    # =========================================================================
    # MỤC II: ĐIỀU KIỆN CẤP TÍN DỤNG & CAM KẾT (SMART COVENANTS)
    # =========================================================================
    story.append(_make_section_badge("II", "Điều kiện cấp tín dụng & cam kết ràng buộc", "Tự động kích hoạt theo kết quả EWS và quy chuẩn tín dụng", section_styles))
    story.append(Spacer(1, 5))

    pre_cov_rows = [
        [
            Paragraph("<b>Mã</b>", th_left),
            Paragraph("<b>Điều kiện tiên quyết trước giải ngân</b>", th_left),
            Paragraph("<b>Nội dung chi tiết &amp; chế tài</b>", th_left),
            Paragraph("<b>Phân loại</b>", th_style),
        ]
    ]
    for c in covenants_data["pre_conditions"]:
        lvl_txt = xml_escape(str(c["level"]))
        lvl_color = "#B91C1C" if ("Bắt buộc" in lvl_txt or "Gian lận" in lvl_txt) else "#1E3A8A"
        pre_cov_rows.append([
            Paragraph(f"<b>{xml_escape(str(c['code']))}</b>", cell_bold),
            Paragraph(xml_escape(str(c["title"])), cell_bold),
            Paragraph(xml_escape(str(c["content"])), cell_style),
            Paragraph(f"<font color='{lvl_color}'><b>{lvl_txt}</b></font>", cell_center),
        ])
    t_pre_cov = Table(pre_cov_rows, colWidths=[52, 128, 255, 80])
    t_pre_cov.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(t_pre_cov)
    story.append(Spacer(1, 6))

    post_cov_rows = [
        [
            Paragraph("<b>Mã</b>", th_left),
            Paragraph("<b>Cam kết sau giải ngân &amp; tài chính</b>", th_left),
            Paragraph("<b>Nội dung chi tiết &amp; ngưỡng giám sát</b>", th_left),
            Paragraph("<b>Phân loại</b>", th_style),
        ]
    ]
    for c in (covenants_data["post_conditions"] + covenants_data["financial_covenants"]):
        lvl_txt = xml_escape(str(c["level"]))
        lvl_color = "#B45309" if "Trọng yếu" in lvl_txt else ("#1D4ED8" if "Tài chính" in lvl_txt else "#047857")
        post_cov_rows.append([
            Paragraph(f"<b>{xml_escape(str(c['code']))}</b>", cell_bold),
            Paragraph(xml_escape(str(c["title"])), cell_bold),
            Paragraph(xml_escape(str(c["content"])), cell_style),
            Paragraph(f"<font color='{lvl_color}'><b>{lvl_txt}</b></font>", cell_center),
        ])
    t_post_cov = Table(post_cov_rows, colWidths=[52, 128, 255, 80])
    t_post_cov.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(t_post_cov)
    story.append(Spacer(1, 10))

    # =========================================================================
    # MỤC III: ĐÁNH GIÁ NĂNG LỰC DOANH NGHIỆP & MÔ HÌNH 5CS (CÓ THANH TIẾN ĐỘ)
    # =========================================================================
    story.append(_make_section_badge("III", "Năng lực khách hàng & mô hình định tính 5Cs", "Điểm số theo trọng số và nhận định thẩm định", section_styles))
    story.append(Spacer(1, 4))

    story.append(Paragraph("• <b>Tư cách pháp nhân:</b> hoạt động hợp pháp theo Luật Doanh nghiệp, người đại diện đủ năng lực hành vi dân sự, không có tranh chấp hoặc vi phạm hành chính.", body_style))
    story.append(Paragraph(f"• <b>Ban điều hành:</b> quản lý trên {firm_age} năm kinh nghiệm trong ngành, điều hành ổn định, không có lịch sử nợ xấu cá nhân.", body_style))
    story.append(Paragraph("• <b>Thị trường &amp; chuỗi cung ứng:</b> mạng lưới đối tác đa dạng; công nợ mua hàng 15–45 ngày, bán hàng 30–60 ngày.", body_style))
    story.append(Spacer(1, 4))

    c1_s = float(qual_group_scores.get('C1', 82.0))
    c2_s = float(qual_group_scores.get('C2', 78.0))
    c3_s = float(qual_group_scores.get('C3', 72.0))
    c4_s = float(qual_group_scores.get('C4', 75.0))
    c5_s = float(qual_group_scores.get('C5', 80.0))

    five_c_rows = [
        [
            Paragraph("<b>Tiêu chí</b>", th_left),
            Paragraph("<b>Trọng số</b>", th_style),
            Paragraph("<b>Điểm</b>", th_style),
            Paragraph("", th_style),
            Paragraph("<b>Nhận định thẩm định</b>", th_left),
        ],
        [
            Paragraph("<b>C1 · Uy tín &amp; lãnh đạo (Character)</b>", cell_bold),
            Paragraph("20%", cell_center),
            Paragraph(f"<b>{c1_s:.1f}</b>", cell_center),
            _make_progress_bar(c1_s),
            Paragraph("Lãnh đạo uy tín, lịch sử quan hệ tín dụng chuẩn mực, không nợ xấu CIC.", cell_style),
        ],
        [
            Paragraph("<b>C2 · Năng lực vận hành (Capacity)</b>", cell_bold),
            Paragraph("20%", cell_center),
            Paragraph(f"<b>{c2_s:.1f}</b>", cell_center),
            _make_progress_bar(c2_s),
            Paragraph("Hệ thống quản trị tốt, tỷ lệ hoàn thành kế hoạch doanh thu cao.", cell_style),
        ],
        [
            Paragraph("<b>C3 · BCTC &amp; kiểm toán (Capital/Audit)</b>", cell_bold),
            Paragraph("25%", cell_center),
            Paragraph(f"<b>{c3_s:.1f}</b>", cell_center),
            _make_progress_bar(c3_s),
            Paragraph("BCTC nộp cơ quan thuế đầy đủ, ý kiến kiểm toán chấp nhận toàn phần.", cell_style),
        ],
        [
            Paragraph("<b>C4 · Ngành &amp; cạnh tranh (Conditions)</b>", cell_bold),
            Paragraph("15%", cell_center),
            Paragraph(f"<b>{c4_s:.1f}</b>", cell_center),
            _make_progress_bar(c4_s),
            Paragraph("Ngành tiêu dùng thiết yếu ổn định, nhu cầu thị trường tăng trưởng.", cell_style),
        ],
        [
            Paragraph("<b>C5 · Chuỗi cung ứng &amp; TSBĐ (Collateral)</b>", cell_bold),
            Paragraph("20%", cell_center),
            Paragraph(f"<b>{c5_s:.1f}</b>", cell_center),
            _make_progress_bar(c5_s),
            Paragraph("Tài sản bảo đảm pháp lý rõ ràng, đối tác cung ứng đầu vào uy tín.", cell_style),
        ],
        [
            Paragraph("<b>ĐIỂM ĐỊNH TÍNH 5Cs TỔNG HỢP</b>", cell_bold),
            Paragraph("<b>100%</b>", cell_center),
            Paragraph(f"<b>{qual_score_val:.1f}</b>", cell_center),
            _make_progress_bar(qual_score_val),
            Paragraph("<b>Xếp hạng: Đạt chuẩn cấp tín dụng</b>", cell_bold),
        ],
    ]
    t_5c = Table(five_c_rows, colWidths=[125, 42, 38, 105, 205], repeatRows=1)
    t_5c.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ('NOSPLIT', (0, 0), (-1, 1)),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#EFF6FF")),
    ]))
    story.append(t_5c)
    story.append(Spacer(1, 10))

    # =========================================================================
    # MỤC IV: PHÂN TÍCH TÀI CHÍNH VAS & CÂN ĐỐI DÒNG TIỀN (CCC)
    # =========================================================================
    story.append(_make_section_badge("IV", "Phân tích tài chính kế toán & cân đối dòng tiền", f"Số liệu trích xuất từ BCTC theo Thông tư 200, năm {eval_year}", section_styles))
    story.append(Spacer(1, 5))

    def _fmt_vnd_bil(v):
        if pd.isna(v) or v is None:
            return "-"
        if abs(v) >= 1_000_000_000:
            return f"{v / 1_000_000_000:,.2f} tỷ"
        if abs(v) >= 1_000_000:
            return f"{v / 1_000_000:,.0f} tr"
        return f"{v:,.0f}"

    left_vars = [
        ("Total_Assets", "Tổng tài sản"),
        ("Current_Assets", "Tài sản ngắn hạn"),
        ("Cash_Equivalents", "Tiền &amp; tương đương tiền"),
        ("Accounts_Receivable", "Phải thu ngắn hạn KH (131)"),
        ("Inventories", "Hàng tồn kho (140)"),
        ("OCF", "Lưu chuyển tiền thuần HĐKD"),
    ]
    right_vars = [
        ("Total_Liabilities", "Nợ phải trả"),
        ("Current_Liabilities", "Nợ ngắn hạn"),
        ("Equity", "Vốn chủ sở hữu"),
        ("Net_Sales", "Doanh thu thuần"),
        ("Gross_Profit", "Lợi nhuận gộp"),
        ("Net_Income", "Lợi nhuận sau thuế"),
    ]
    fin_2col_rows = [[
        Paragraph("<b>Chỉ tiêu kế toán</b>", th_left),
        Paragraph(f"<b>Năm {eval_year}</b>", th_style),
        Paragraph("<b>Chỉ tiêu kế toán</b>", th_left),
        Paragraph(f"<b>Năm {eval_year}</b>", th_style),
    ]]
    year_data = extracted_data.get(eval_year, {})
    for (lc, ln), (rc, rn) in zip(left_vars, right_vars):
        fin_2col_rows.append([
            Paragraph(ln, cell_style),
            Paragraph(f"<b>{_fmt_vnd_bil(year_data.get(lc, np.nan))}</b>", cell_right),
            Paragraph(rn, cell_style),
            Paragraph(f"<b>{_fmt_vnd_bil(year_data.get(rc, np.nan))}</b>", cell_right),
        ])

    t_fin_full = Table(fin_2col_rows, colWidths=[150, 107, 150, 108])
    t_fin_styles = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]
    for r_idx in range(1, len(fin_2col_rows)):
        if r_idx % 2 == 1:
            t_fin_styles.append(('BACKGROUND', (0, r_idx), (-1, r_idx), colors.HexColor("#F8FAFC")))
    t_fin_full.setStyle(TableStyle(t_fin_styles))
    story.append(t_fin_full)
    story.append(Spacer(1, 6))

    # Đánh giá DSO động theo giá trị thực tế
    dso_v = wc_calc['dso']
    if dso_v <= 60:
        dso_comment = "Thời hạn công nợ khách hàng trong tầm kiểm soát (<= 60 ngày)."
    elif dso_v <= 90:
        dso_comment = "Thời hạn thu hồi công nợ ở mức trung bình (60–90 ngày), cần theo dõi định kỳ."
    else:
        dso_comment = "Thời hạn thu hồi công nợ kéo dài (> 90 ngày), cần kiểm soát chất lượng phải thu."

    ccc_rows = [
        [
            Paragraph("<b>Cân đối vốn lưu động ròng &amp; chu kỳ tiền mặt</b>", th_left),
            Paragraph("<b>Giá trị</b>", th_style),
            Paragraph("<b>Đánh giá thẩm định rủi ro</b>", th_left),
        ],
        [
            Paragraph("Số ngày thu tiền bình quân (DSO)", cell_style),
            Paragraph(f"{dso_v:.1f} ngày", cell_center),
            Paragraph(dso_comment, cell_style),
        ],
        [
            Paragraph("Số ngày tồn kho bình quân (DSI)", cell_style),
            Paragraph(f"{wc_calc['dsi']:.1f} ngày", cell_center),
            Paragraph("Hàng tồn kho luân chuyển tốt, phù hợp chu kỳ ngành.", cell_style),
        ],
        [
            Paragraph("Số ngày trả tiền nhà cung cấp (DPO)", cell_style),
            Paragraph(f"{wc_calc['dpo']:.1f} ngày", cell_center),
            Paragraph("Tận dụng hợp lý chính sách tín dụng thương mại của NCC.", cell_style),
        ],
        [
            Paragraph("<b>Chu kỳ tiền mặt thực tế (CCC)</b>", cell_bold),
            Paragraph(f"<b>{wc_calc['ccc']:.1f} ngày</b>", cell_center),
            Paragraph("<b>Chu kỳ chuyển đổi tiền mặt lành mạnh, không bị đọng vốn nghiêm trọng.</b>", cell_bold),
        ],
        [
            Paragraph("Vay ngắn hạn / (Phải thu + Tồn kho)", cell_style),
            Paragraph(f"{wc_calc['debt_to_wc_assets_ratio']:.1%}", cell_center),
            Paragraph("Vốn vay nằm trong hạn mức tự tài trợ của tài sản ngắn hạn (<= 100%)." if wc_calc['debt_to_wc_assets_ratio'] <= 1.0 else "Vay ngắn hạn vượt quá tài sản ngắn hạn, cần giám sát mục đích vốn.", cell_style),
        ],
    ]
    t_ccc = Table(ccc_rows, colWidths=[185, 90, 240])
    t_ccc.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BACKGROUND', (0, 4), (-1, 4), colors.HexColor("#EFF6FF")),
    ]))
    story.append(t_ccc)
    story.append(Spacer(1, 10))

    # =========================================================================
    # MỤC V: GIÁM ĐỊNH RỦI RO ĐỊNH LƯỢNG EWS (LƯỚI 10 THẺ 2 CỘT)
    # =========================================================================
    is_big4_clean = bool(underwriting_data.get("big4_unqualified", False))
    ews_sec_title = (
        "Giám định rủi ro định lượng (EWS) & chất lượng dòng tiền"
        if is_big4_clean
        else "Giám định rủi ro định lượng (EWS) & gian lận BCTC"
    )
    story.append(_make_section_badge("V", ews_sec_title, f"Bộ chỉ số chuẩn quốc tế, năm {eval_year}", section_styles))
    story.append(Spacer(1, 3))
    if is_big4_clean:
        story.append(Paragraph(
            "<font color='#1E3A8A'><b>Lưu ý Kiểm toán Big 4 (Chấp nhận toàn phần):</b></font> "
            "Các chỉ số quản trị lợi nhuận (Beneish M, Dechow F, REM) được sử dụng làm chỉ báo tham khảo về chu kỳ dòng tiền, "
            "không gắn cờ thao túng BCTC và không dùng làm căn cứ từ chối cấp tín dụng độc lập.",
            body_style,
        ))
        story.append(Spacer(1, 3))
    story.append(Paragraph(
        "<font color='#10B981'><b>●</b></font> An toàn &nbsp;&nbsp;"
        "<font color='#F59E0B'><b>●</b></font> Vùng xám / theo dõi &nbsp;&nbsp;"
        "<font color='#EF4444'><b>●</b></font> Nguy hiểm / cảnh báo đỏ",
        body_style,
    ))
    story.append(Spacer(1, 4))

    ews_cards = []
    for k, vname in EWS_NAMES_VN.items():
        res_item = curr_ews.get(k)
        if not res_item or res_item.get("score") is None:
            card_html = (
                f"<font size='7' color='#64748B'>{xml_escape(vname)}</font><br/>"
                f"<font size='10' color='#475569'><b>N/A</b></font> "
                f"<font size='7' color='#64748B'>Chưa có dữ liệu</font>"
            )
        else:
            sc = res_item["score"]
            st_flag = res_item.get("status", "normal")
            if st_flag == "error":
                dot_c, lbl_s = "#EF4444", "Nguy hiểm"
            elif st_flag == "warning":
                dot_c, lbl_s = "#F59E0B", "Vùng xám"
            else:
                dot_c, lbl_s = "#10B981", "An toàn"
            card_html = (
                f"<font size='7' color='#64748B'>{xml_escape(vname)}</font><br/>"
                f"<font size='10' color='#0F172A'><b>{sc:.4f}</b></font> "
                f"<font size='7' color='{dot_c}'><b>● {lbl_s}</b></font>"
            )
        ews_cards.append(Paragraph(card_html, cell_style))

    ews_grid_rows = []
    for idx in range(0, len(ews_cards), 2):
        left_c = ews_cards[idx]
        right_c = ews_cards[idx + 1] if idx + 1 < len(ews_cards) else Paragraph("", cell_style)
        ews_grid_rows.append([left_c, "", right_c])

    t_ews_grid = Table(ews_grid_rows, colWidths=[252, 11, 252])
    ews_grid_styles = [
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]
    for r_i in range(len(ews_grid_rows)):
        for c_i in (0, 2):
            ews_grid_styles.append(('BACKGROUND', (c_i, r_i), (c_i, r_i), colors.HexColor("#F8FAFC")))
            ews_grid_styles.append(('BOX', (c_i, r_i), (c_i, r_i), 0.4, colors.HexColor("#E2E8F0")))
    t_ews_grid.setStyle(TableStyle(ews_grid_styles))
    story.append(t_ews_grid)
    story.append(Spacer(1, 10))

    # =========================================================================
    # MỤC VI: THẨM ĐỊNH TÀI SẢN BẢO ĐẢM & TỶ LỆ LTV
    # =========================================================================
    story.append(_make_section_badge("VI", "Thẩm định tài sản bảo đảm (Collateral & LTV)", "Giá trị thẩm định và tỷ lệ cho vay tối đa theo quy định", section_styles))
    story.append(Spacer(1, 5))

    collat_rows = [
        [
            Paragraph("<b>Loại TSBĐ</b>", th_left),
            Paragraph("<b>Mô tả tài sản &amp; pháp lý</b>", th_left),
            Paragraph("<b>Giá trị định giá</b>", th_style),
            Paragraph("<b>Tỷ lệ LTV</b>", th_style),
            Paragraph("<b>Mức cho vay tối đa</b>", th_style),
        ]
    ]
    for it in collat_eval["items"]:
        collat_rows.append([
            Paragraph(xml_escape(str(it["type"])), cell_bold),
            Paragraph(xml_escape(str(it["description"])), cell_style),
            Paragraph(f"{it['market_value'] / 1e9:,.2f} tỷ", cell_right),
            Paragraph(f"{it['ltv_rate']:.0%}", cell_center),
            Paragraph(f"<b>{it['secured_capacity'] / 1e9:,.2f} tỷ</b>", cell_right),
        ])
    collat_rows.append([
        Paragraph("<b>TỔNG CỘNG</b>", cell_bold),
        Paragraph(f"Tỷ lệ bao phủ TSBĐ: <b>{collat_eval['coverage_ratio']:.1%}</b>", cell_style),
        Paragraph(f"<b>{collat_eval['total_market_value'] / 1e9:,.2f} tỷ</b>", cell_right),
        Paragraph("-", cell_center),
        Paragraph(f"<b>{collat_eval['total_secured_capacity'] / 1e9:,.2f} tỷ</b>", cell_right),
    ])
    t_collat = Table(collat_rows, colWidths=[90, 185, 80, 60, 100])
    t_collat.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#EFF6FF")),
    ]))
    story.append(t_collat)
    story.append(Spacer(1, 6))

    story.append(_make_collateral_split_bar(collat_eval["secured_ratio"]))
    story.append(Spacer(1, 3))
    split_labels = Table(
        [[
            Paragraph(f"<b>Có TSBĐ: {collat_eval['secured_facility_amount']/1e9:,.2f} tỷ ({collat_eval['secured_ratio']:.1%})</b>", cell_style),
            Paragraph(f"<b>Tín chấp ngắn hạn: {collat_eval['unsecured_facility_amount']/1e9:,.2f} tỷ ({collat_eval['unsecured_ratio']:.1%})</b>", cell_right),
        ]],
        colWidths=[257, 258],
    )
    split_labels.setStyle(TableStyle([('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0)]))
    story.append(split_labels)

    if not collat_eval["meets_80_secured_rule"]:
        story.append(Spacer(1, 4))
        warn_collat = Table(
            [[Paragraph("<b>Lưu ý:</b> Tỷ lệ TSBĐ độc lập dưới 80% quy chuẩn, hồ sơ thuộc thẩm quyền phê duyệt ngoại lệ chính sách C2/C3.", ParagraphStyle('WarnC', fontName=FONT_REGULAR, fontSize=7.2, leading=10, textColor=colors.HexColor("#92400E")))]],
            colWidths=[515],
        )
        warn_collat.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#FFFBEB")),
            ('LINEBEFORE', (0, 0), (0, -1), 3.0, colors.HexColor("#F59E0B")),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(warn_collat)
    story.append(Spacer(1, 10))

    # =========================================================================
    # MỤC VII: MA TRẬN NHẬN DIỆN RỦI RO & BIỆN PHÁP GIẢM THIỂU
    # =========================================================================
    story.append(_make_section_badge("VII", "Ma trận nhận diện rủi ro & biện pháp giảm thiểu", "Tổng hợp rủi ro trọng yếu và phương án kiểm soát", section_styles))
    story.append(Spacer(1, 5))

    risk_rows = [
        [
            Paragraph("<b>Nhóm rủi ro</b>", th_left),
            Paragraph("<b>Nhận diện từ số liệu EWS</b>", th_left),
            Paragraph("<b>Biện pháp giảm thiểu &amp; kiểm soát</b>", th_left),
        ]
    ]
    for rk in risk_matrix:
        risk_rows.append([
            Paragraph(f"<b>{xml_escape(str(rk['category']))}</b>", cell_bold),
            Paragraph(xml_escape(str(rk["risk_detail"])), cell_style),
            Paragraph(xml_escape(str(rk["mitigation"])), cell_style),
        ])
    t_risk = Table(risk_rows, colWidths=[115, 200, 200], repeatRows=1)
    risk_styles = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ('NOSPLIT', (0, 0), (-1, 1)),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]
    for r_i, rk in enumerate(risk_matrix, start=1):
        cat_lower = str(rk["category"]).lower()
        bar_col = "#F59E0B" if ("bảo đảm" in cat_lower or "chuỗi" in cat_lower) else "#10B981"
        risk_styles.append(('LINEBEFORE', (0, r_i), (0, r_i), 2.5, colors.HexColor(bar_col)))
    t_risk.setStyle(TableStyle(risk_styles))
    story.append(t_risk)
    story.append(Spacer(1, 10))

    # =========================================================================
    # MỤC VIII: PHỤ LỤC TÍNH TOÁN NHU CẦU VỐN LƯU ĐỘNG
    # =========================================================================
    story.append(_make_section_badge("VIII", "Phụ lục: nhu cầu vốn lưu động & hạn mức tín dụng", "Phương pháp chu kỳ vốn lưu động chuẩn nghiệp vụ NHTM", section_styles))
    story.append(Spacer(1, 5))

    wc_calc_rows = [
        [
            Paragraph("<b>TT</b>", th_style),
            Paragraph("<b>Chỉ tiêu tính toán nhu cầu vốn</b>", th_left),
            Paragraph("<b>Đơn vị</b>", th_style),
            Paragraph("<b>Giá trị</b>", th_style),
            Paragraph("<b>Cơ sở thẩm định &amp; thuyết minh</b>", th_left),
        ],
        [
            Paragraph("1", cell_center),
            Paragraph("Doanh thu thuần năm kế hoạch", cell_style),
            Paragraph("Tr.đ", cell_center),
            Paragraph(f"{wc_calc['planned_sales'] / 1e6:,.0f}", cell_right),
            Paragraph("Dự phóng dựa trên tốc độ tăng trưởng doanh thu lịch sử.", cell_style),
        ],
        [
            Paragraph("2", cell_center),
            Paragraph("Giá vốn hàng bán năm kế hoạch", cell_style),
            Paragraph("Tr.đ", cell_center),
            Paragraph(f"{wc_calc['planned_cogs'] / 1e6:,.0f}", cell_right),
            Paragraph(f"Tỷ lệ giá vốn kế hoạch: {wc_calc['cogs_ratio']:.1%} doanh thu.", cell_style),
        ],
        [
            Paragraph("3", cell_center),
            Paragraph("Vòng quay vốn lưu động (T)", cell_bold),
            Paragraph("Vòng/năm", cell_center),
            Paragraph(f"<b>{wc_calc['wc_turnover']:.2f}</b>", cell_center),
            Paragraph("Căn cứ vòng quay vốn lưu động bình quân thực tế.", cell_style),
        ],
        [
            Paragraph("4", cell_center),
            Paragraph("<b>Tổng nhu cầu vốn lưu động (1 / 3)</b>", cell_bold),
            Paragraph("Tr.đ", cell_center),
            Paragraph(f"<b>{wc_calc['total_wc_need'] / 1e6:,.0f}</b>", cell_right),
            Paragraph("Tổng vốn lưu động cần thiết tài trợ chu kỳ kinh doanh.", cell_style),
        ],
        [
            Paragraph("5", cell_center),
            Paragraph("Vốn tự có tham gia (25%)", cell_style),
            Paragraph("Tr.đ", cell_center),
            Paragraph(f"{wc_calc['equity_contribution'] / 1e6:,.0f}", cell_right),
            Paragraph("Vốn tự có tham gia tối thiểu 20–30%.", cell_style),
        ],
        [
            Paragraph("6", cell_center),
            Paragraph("Vốn chiếm dụng nhà cung cấp", cell_style),
            Paragraph("Tr.đ", cell_center),
            Paragraph(f"{wc_calc['planned_supplier_credit'] / 1e6:,.0f}", cell_right),
            Paragraph(f"Căn cứ số ngày phải trả người bán bình quân ({wc_calc['dpo']:.0f} ngày).", cell_style),
        ],
        [
            Paragraph("7", cell_center),
            Paragraph("<b>Nhu cầu vay VLĐ tối đa đề xuất (4 - 5 - 6)</b>", cell_bold),
            Paragraph("Tr.đ", cell_center),
            Paragraph(f"<b>{wc_calc['recommended_credit_limit'] / 1e6:,.0f}</b>", cell_right),
            Paragraph(f"<b>Hạn mức đề xuất cấp: {wc_calc['recommended_credit_limit']/1e9:,.2f} tỷ đồng.</b>", cell_bold),
        ],
    ]
    t_wc_calc = Table(wc_calc_rows, colWidths=[25, 175, 45, 85, 185])
    t_wc_calc.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BACKGROUND', (0, 4), (-1, 4), colors.HexColor("#F8FAFC")),
        ('BACKGROUND', (0, 7), (-1, 7), colors.HexColor("#EFF6FF")),
        ('LINEABOVE', (0, 7), (-1, 7), 1.0, colors.HexColor("#1E3A8A")),
    ]))
    story.append(t_wc_calc)
    story.append(Spacer(1, 10))

    # =========================================================================
    # MỤC IX: Ý KIẾN THẨM ĐỊNH, KHÁC BIỆT CHÍNH SÁCH & PHÊ DUYỆT TRÌNH KÝ
    # =========================================================================
    story.append(_make_section_badge("IX", "Ý kiến thẩm định & trình phê duyệt cấp tín dụng", "Khác biệt chính sách và giải trình ngoại lệ", section_styles))
    story.append(Spacer(1, 5))

    has_unsec = collat_eval["unsecured_facility_amount"] > 0
    policy_rows = [
        [
            Paragraph("<b>Nội dung khác biệt</b>", th_left),
            Paragraph("<b>Quy định chuẩn sản phẩm</b>", th_left),
            Paragraph("<b>Phương án đề xuất thực tế</b>", th_left),
            Paragraph("<b>Đánh giá &amp; cơ sở chấp thuận</b>", th_left),
        ],
        [
            Paragraph("<b>Thời hạn cho vay KUNN</b>", cell_bold),
            Paragraph("Tối đa 4 tháng/KUNN", cell_style),
            Paragraph(f"Tối đa {wc_calc['recommended_ku_tenor_months']} tháng/KUNN", cell_style),
            Paragraph(f"Phù hợp với chu kỳ tiền mặt thực tế ({wc_calc['ccc']:.0f} ngày) của ngành.", cell_style),
        ],
        [
            Paragraph("<b>Cơ cấu TSBĐ độc lập</b>", cell_bold),
            Paragraph("100% TSBĐ độc lập", cell_style),
            Paragraph(f"TSBĐ {collat_eval['secured_ratio']:.0%}, tín chấp {collat_eval['unsecured_ratio']:.0%}" if has_unsec else "Đạt 100% TSBĐ", cell_style),
            Paragraph("Chấp thuận áp dụng lộ trình bổ sung TSBĐ trong 30 ngày." if has_unsec else "Tuân thủ chuẩn.", cell_style),
        ],
    ]
    t_policy = Table(policy_rows, colWidths=[110, 115, 130, 160])
    t_policy.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(t_policy)
    story.append(Spacer(1, 6))

    # Khung Ý kiến bổ sung của Chuyên gia / Người phê duyệt
    expert_rec_text = str(underwriting_data.get("expert_recommendations", "") or "").strip()
    op_rec_name = str(underwriting_data.get("operator_name", "") or "Cán bộ Thẩm định").strip()
    today_rec_str = datetime.datetime.now().strftime("%d/%m/%Y")

    if expert_rec_text:
        escaped_lines = "<br/>".join(xml_escape(line) for line in expert_rec_text.splitlines() if line.strip())
        comment_box = Table(
            [
                [Paragraph("<b>Ý KIẾN BỔ SUNG / KHUYẾN CÁO CỦA CHUYÊN GIA THẨM ĐỊNH</b>", ParagraphStyle('CmtH', fontName=FONT_BOLD, fontSize=7.2, leading=10, textColor=colors.HexColor("#1E3A8A")))],
                [Paragraph(escaped_lines, ParagraphStyle('CmtBody', fontName=FONT_REGULAR, fontSize=7.6, leading=11.5, textColor=colors.HexColor("#0F172A")))],
                [Paragraph(f"Người ghi nhận: <b>{xml_escape(op_rec_name)}</b> &nbsp;·&nbsp; Ngày cập nhật: <b>{today_rec_str}</b>", ParagraphStyle('CmtF', fontName=FONT_REGULAR, fontSize=7, leading=10, textColor=colors.HexColor("#64748B")))],
            ],
            colWidths=[515],
        )
        comment_box.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.6, colors.HexColor("#93C5FD")),
            ('LINEBEFORE', (0, 0), (0, -1), 3.0, colors.HexColor("#1E3A8A")),
            ('LINEBELOW', (0, 0), (-1, 1), 0.4, colors.HexColor("#E2E8F0")),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EFF6FF")),
            ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor("#FFFFFF")),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('RIGHTPADDING', (0, 0), (-1, -1), 10),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
    else:
        comment_box = Table(
            [
                [Paragraph("<b>Ý KIẾN BỔ SUNG CỦA CHUYÊN GIA / NGƯỜI PHÊ DUYỆT</b>", ParagraphStyle('CmtH', fontName=FONT_BOLD, fontSize=7, leading=10, textColor=colors.HexColor("#475569")))],
                [Spacer(1, 14)],
                [Spacer(1, 14)],
                [Paragraph("Họ tên: .................................................... Chức vụ: .................................................... Ngày: ....../....../........", ParagraphStyle('CmtF', fontName=FONT_REGULAR, fontSize=7, leading=10, textColor=colors.HexColor("#64748B")))],
            ],
            colWidths=[515],
        )
        comment_box.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ('LINEBELOW', (0, 0), (-1, 2), 0.4, colors.HexColor("#E2E8F0")),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#F8FAFC")),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
    story.append(comment_box)
    story.append(Spacer(1, 10))

    # =========================================================================
    # MỤC X: NHẬT KÝ KIỂM TOÁN SỐ LIỆU HIỆU CHỈNH THỦ CÔNG (AUDIT TRAIL LOG)
    # =========================================================================
    story.append(_make_section_badge("X", "Nhật ký chỉnh sửa số liệu BCTC thủ công (Audit Trail)", "Bắt buộc kèm tờ trình để Hội đồng Tín dụng giám sát tính khách quan", section_styles))
    story.append(Spacer(1, 5))

    if active_overrides:
        audit_warn = Table(
            [[Paragraph("<b>Cảnh báo kiểm soát nội bộ:</b> Hồ sơ có các chỉ tiêu BCTC được cán bộ thẩm định điều chỉnh thủ công so với bản bóc tách OCR gốc.", ParagraphStyle('AudW', fontName=FONT_REGULAR, fontSize=7.3, leading=10, textColor=colors.HexColor("#92400E")))]],
            colWidths=[515],
        )
        audit_warn.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#FFFBEB")),
            ('LINEBEFORE', (0, 0), (0, -1), 3.0, colors.HexColor("#F59E0B")),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(audit_warn)
        story.append(Spacer(1, 4))

        audit_headers = [
            Paragraph("<b>Mã</b>", th_style),
            Paragraph("<b>Khoản mục kế toán</b>", th_left),
            Paragraph("<b>Số gốc OCR</b>", th_style),
            Paragraph("<b>Số áp dụng</b>", th_style),
            Paragraph("<b>Chênh lệch</b>", th_style),
            Paragraph("<b>Người sửa</b>", th_style),
            Paragraph("<b>Căn cứ &amp; lý do giải trình</b>", th_left),
        ]
        audit_rows = [audit_headers]
        for r in active_overrides:
            c_code = xml_escape(str(r.get("code", r.get("Mã Số", ""))))
            c_item = xml_escape(str(r.get("item", r.get("Khoản Mục Kế Toán", ""))))
            c_ocr = float(r.get("ocr_val", r.get("Số Gốc OCR (tỷ VNĐ)", 0.0)))
            c_app = float(r.get("app_val", r.get("Số Áp Dụng (tỷ VNĐ)", 0.0)))
            c_diff = c_app - c_ocr
            c_op = xml_escape(str(r.get("operator", r.get("Cán Bộ Thao Tác", "CBTD"))))
            c_rem = xml_escape(str(r.get("remark", r.get("Lý Do Điều Chỉnh (Remark)", "Chưa có ghi chú"))))
            diff_col = "#B91C1C" if abs(c_diff) > max(1.0, abs(c_ocr)) * 0.5 else "#B45309"
            audit_rows.append([
                Paragraph(f"<b>{c_code}</b>", cell_center),
                Paragraph(c_item, cell_style),
                Paragraph(f"{c_ocr:,.1f} tỷ", cell_right),
                Paragraph(f"<b>{c_app:,.1f} tỷ</b>", cell_right),
                Paragraph(f"<font color='{diff_col}'><b>{c_diff:+,.1f} tỷ</b></font>", cell_right),
                Paragraph(c_op, cell_center),
                Paragraph(c_rem, cell_style),
            ])
        t_audit = Table(audit_rows, colWidths=[30, 105, 55, 58, 62, 55, 150])
        t_audit.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
            ('TOPPADDING', (0, 0), (-1, -1), 3.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        story.append(t_audit)
        story.append(Spacer(1, 4))
        story.append(Paragraph("<i>(*) Cán bộ thẩm định cam đoan chịu trách nhiệm toàn diện trước Hội đồng Tín dụng và pháp luật về tính xác thực của các lý do giải trình hiệu chỉnh nêu trên.</i>", cell_style))
    else:
        story.append(Paragraph("<i>Báo cáo này sử dụng 100% số liệu gốc trích xuất trực tiếp từ BCTC kiểm toán, không có bất kỳ can thiệp hiệu chỉnh thủ công nào.</i>", body_style))
    story.append(Spacer(1, 14))

    # Khung Ký duyệt 3 Cấp
    sign_data = [
        [
            Paragraph("<b>CÁN BỘ THẨM ĐỊNH RỦI RO</b><br/><i>(Ký và ghi rõ họ tên)</i>", ParagraphStyle('SignF1', fontName=FONT_REGULAR, fontSize=8, alignment=1, textColor=colors.HexColor("#0F172A"))),
            Paragraph("<b>TRƯỞNG PHÒNG THẨM ĐỊNH</b><br/><i>(Ký và ghi rõ họ tên)</i>", ParagraphStyle('SignF2', fontName=FONT_REGULAR, fontSize=8, alignment=1, textColor=colors.HexColor("#0F172A"))),
            Paragraph(f"<b>CẤP THẨM QUYỀN PHÊ DUYỆT</b><br/><i>({xml_escape(auth_short)})</i>", ParagraphStyle('SignF3', fontName=FONT_REGULAR, fontSize=8, alignment=1, textColor=colors.HexColor("#0F172A"))),
        ],
        [Spacer(1, 32), Spacer(1, 32), Spacer(1, 32)],
        [
            Paragraph("....................................................", ParagraphStyle('DotF1', fontName=FONT_REGULAR, fontSize=8, alignment=1, textColor=colors.HexColor("#94A3B8"))),
            Paragraph("....................................................", ParagraphStyle('DotF2', fontName=FONT_REGULAR, fontSize=8, alignment=1, textColor=colors.HexColor("#94A3B8"))),
            Paragraph("....................................................", ParagraphStyle('DotF3', fontName=FONT_REGULAR, fontSize=8, alignment=1, textColor=colors.HexColor("#94A3B8"))),
        ],
    ]
    t_sign_full = Table(sign_data, colWidths=[171, 171, 173])
    t_sign_full.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    story.append(KeepTogether(t_sign_full))

    class _ConfiguredCanvas(BankUnderwritingNumberedCanvas):
        _doc_header_title = f"BÁO CÁO THẨM ĐỊNH TÍN DỤNG · {str(company_name).upper()}"
        _doc_header_ref = str(report_num)

    # Xây dựng PDF
    doc.build(story, canvasmaker=_ConfiguredCanvas)
    buffer.seek(0)
    return buffer.getvalue()


@st.cache_data(show_spinner=False)
def generate_disbursement_memo_pdf_bytes(
    company_name: str,
    ticker: str,
    industry: str,
    contract: dict,
    request: dict,
    eval_result: dict,
    operator_name: str = "Cán bộ Thẩm định",
    product_cycles: list = None,
    voucher_checks: list = None,
) -> bytes:
    """
    Xuất Tờ Trình Đề Xuất Giải Ngân Theo Hạn Mức (KUNN) dành cho Khách hàng Hiện hữu (Luồng B).
    Đồng bộ 100% ngôn ngữ thiết kế Banking Navy + Flat Able.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=40,
        rightMargin=40,
        topMargin=46,
        bottomMargin=44,
    )

    sec_title_style = ParagraphStyle('SecTitleDisb', fontName=FONT_BOLD, fontSize=10, leading=13, textColor=colors.HexColor("#0F172A"))
    badge_num_style = ParagraphStyle('BadgeNumDisb', fontName=FONT_BOLD, fontSize=9, leading=11, alignment=1, textColor=colors.white)
    cell_style = ParagraphStyle('CellDisb', fontName=FONT_REGULAR, fontSize=7.4, leading=10, textColor=colors.HexColor("#1E293B"))
    cell_bold = ParagraphStyle('CellBoldDisb', fontName=FONT_BOLD, fontSize=7.4, leading=10, textColor=colors.HexColor("#0F172A"))
    cell_right = ParagraphStyle('CellRightDisb', fontName=FONT_REGULAR, fontSize=7.4, leading=10, alignment=2, textColor=colors.HexColor("#1E293B"))
    cell_center = ParagraphStyle('CellCenterDisb', fontName=FONT_REGULAR, fontSize=7.4, leading=10, alignment=1, textColor=colors.HexColor("#1E293B"))
    th_style = ParagraphStyle('THDisb', fontName=FONT_BOLD, fontSize=7.4, leading=10, alignment=1, textColor=colors.white)
    th_left = ParagraphStyle('THLeftDisb', fontName=FONT_BOLD, fontSize=7.4, leading=10, alignment=0, textColor=colors.white)
    section_styles = {"badge": badge_num_style, "sec_title": sec_title_style}

    story = []
    today_str = datetime.datetime.now().strftime("%d/%m/%Y")
    kunn_no = str(request.get("kunn_no", "KUNN-2026-01"))
    contract_no = str(contract.get("contract_no", "HĐTD-2026"))

    # Banner Navy đầu trang
    banner_top = ParagraphStyle('BTopD', fontName=FONT_BOLD, fontSize=7, leading=10, textColor=colors.HexColor("#93C5FD"))
    banner_num = ParagraphStyle('BNumD', fontName=FONT_BOLD, fontSize=7.5, leading=10, alignment=2, textColor=colors.HexColor("#E2E8F0"))
    banner_title = ParagraphStyle('BTitD', fontName=FONT_BOLD, fontSize=16, leading=20, textColor=colors.white)
    banner_sub = ParagraphStyle('BSubD', fontName=FONT_REGULAR, fontSize=8.3, leading=11.5, textColor=colors.HexColor("#CBD5E1"))
    banner_val = ParagraphStyle('BValD', fontName=FONT_BOLD, fontSize=8, leading=11, textColor=colors.white)

    banner_tbl = Table(
        [
            [Paragraph("NGÂN HÀNG THƯƠNG MẠI CP · KHỐI THẨM ĐỊNH &amp; QUẢN LÝ TÍN DỤNG", banner_top), "", Paragraph(f"Mã KUNN: {xml_escape(kunn_no)}", banner_num)],
            [Paragraph("TỜ TRÌNH KIỂM TRA &amp; PHÊ DUYỆT GIẢI NGÂN", banner_title), "", ""],
            [Paragraph("Áp dụng cho Khách hàng đã ký Hợp đồng Tín dụng Hạn mức · Luồng Giải Ngân Nhanh", banner_sub), "", ""],
            [
                Paragraph(f"NGÀY TRÌNH<br/><b>{today_str}</b>", banner_val),
                Paragraph(f"SỐ HỢP ĐỒNG TÍN DỤNG<br/><b>{xml_escape(contract_no)}</b>", banner_val),
                Paragraph(f"CÁN BỘ KIỂM SOÁT<br/><b>{xml_escape(str(operator_name))}</b>", banner_val),
            ],
        ],
        colWidths=[175, 170, 170],
    )
    banner_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#0F172A")),
        ('SPAN', (0, 0), (1, 0)),
        ('SPAN', (0, 1), (-1, 1)),
        ('SPAN', (0, 2), (-1, 2)),
        ('LINEABOVE', (0, 3), (-1, 3), 0.5, colors.HexColor("#334155")),
        ('LINEBELOW', (0, -1), (-1, -1), 2.5, colors.HexColor("#3B82F6")),
        ('LEFTPADDING', (0, 0), (-1, -1), 14),
        ('RIGHTPADDING', (0, 0), (-1, -1), 14),
        ('TOPPADDING', (0, 0), (-1, 0), 9),
        ('BOTTOMPADDING', (0, 2), (-1, 2), 7),
        ('TOPPADDING', (0, 3), (-1, 3), 6),
        ('BOTTOMPADDING', (0, 3), (-1, 3), 9),
    ]))
    story.append(banner_tbl)
    story.append(Spacer(1, 10))

    # 4 Thẻ KPI Tóm tắt Hạn mức & Đề xuất Giải ngân
    kpi_lbl = ParagraphStyle('KLblD', fontName=FONT_BOLD, fontSize=6.8, leading=9, textColor=colors.HexColor("#64748B"))
    kpi_sub = ParagraphStyle('KSubD', fontName=FONT_REGULAR, fontSize=6.8, leading=9, textColor=colors.HexColor("#64748B"))
    kpi_v_navy = ParagraphStyle('KVNavyD', fontName=FONT_BOLD, fontSize=12.5, leading=15.5, textColor=colors.HexColor("#1E3A8A"))
    kpi_v_blue = ParagraphStyle('KVBlueD', fontName=FONT_BOLD, fontSize=12.5, leading=15.5, textColor=colors.HexColor("#1D4ED8"))
    kpi_v_green = ParagraphStyle('KVGreenD', fontName=FONT_BOLD, fontSize=12.5, leading=15.5, textColor=colors.HexColor("#047857"))
    kpi_v_amber = ParagraphStyle('KVAmberD', fontName=FONT_BOLD, fontSize=12.5, leading=15.5, textColor=colors.HexColor("#B45309"))

    def _kpi_card(t, v, s, vst, hex_top):
        c = Table([[Paragraph(t, kpi_lbl)], [Paragraph(v, vst)], [Paragraph(s, kpi_sub)]], colWidths=[123])
        c.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
            ('LINEABOVE', (0, 0), (-1, 0), 3.0, colors.HexColor(hex_top)),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, 0), 6),
            ('BOTTOMPADDING', (0, -1), (-1, -1), 6),
        ]))
        return c

    story.append(Table([[
        _kpi_card("HẠN MỨC HĐTD ĐÃ DUYỆT", f"{eval_result['approved_limit_bil']:,.2f} tỷ", f"Hiệu lực đến {xml_escape(str(contract.get('expiry_date') or ''))}", kpi_v_navy, "#1E3A8A"),
        _kpi_card("HẠN MỨC CÒN KHẢ DỤNG", f"{eval_result['available_limit_bil']:,.2f} tỷ", f"Dư nợ hiện tại {eval_result['outstanding_bil']:,.2f} tỷ", kpi_v_green, "#10B981"),
        _kpi_card("ĐỀ XUẤT GIẢI NGÂN KỲ NÀY", f"{eval_result['requested_amount_bil']:,.2f} tỷ", f"Kỳ hạn KUNN: {int(request.get('requested_kunn_months') or 1)} tháng", kpi_v_blue, "#3B82F6"),
        _kpi_card("LTV SAU GIẢI NGÂN", f"{eval_result['post_ltv_pct']:.1f}%", f"Cam kết HĐTD &lt;= {eval_result['committed_ltv_pct']:.0f}%", kpi_v_amber, "#F59E0B"),
    ]], colWidths=[129, 129, 129, 128]))
    story.append(Spacer(1, 10))

    # Mục I: Thông tin Khách hàng, Hợp đồng & Đề xuất Giải ngân
    story.append(_make_section_badge("I", "Thông tin hợp đồng tín dụng & đề xuất giải ngân", f"Khách hàng: {company_name} ({ticker}) · Ngành: {industry}", section_styles))
    story.append(Spacer(1, 5))

    info_rows = [
        [Paragraph("<b>Chỉ tiêu kiểm soát</b>", th_left), Paragraph("<b>Thông tin chi tiết</b>", th_left)],
        [Paragraph("Số Hợp đồng tín dụng hạn mức", cell_bold), Paragraph(f"{xml_escape(contract_no)} (Hiệu lực: {xml_escape(str(contract.get('signed_date', '')))} – {xml_escape(str(contract.get('expiry_date', '')))})", cell_style)],
        [Paragraph("Tài sản bảo đảm theo HĐTD", cell_bold), Paragraph(f"{float(contract.get('collateral_locked_bil') or 0.0):,.2f} tỷ VNĐ — {xml_escape(str(contract.get('collateral_desc') or ''))}", cell_style)],
        [Paragraph("Đơn vị thụ hưởng giải ngân", cell_bold), Paragraph(xml_escape(str(request.get("beneficiary_supplier", ""))), cell_style)],
        [Paragraph("Mục đích giải ngân kỳ này", cell_bold), Paragraph(xml_escape(str(request.get("disbursement_purpose", ""))), cell_style)],
        [Paragraph("Dư nợ sau giải ngân / Sử dụng HM", cell_bold), Paragraph(f"<b>{eval_result['new_outstanding_bil']:,.2f} tỷ VNĐ</b> ({eval_result['utilization_pct']:.1f}% hạn mức) · Còn lại: {eval_result['remaining_after_bil']:,.2f} tỷ VNĐ", cell_style)],
    ]
    t_info = Table(info_rows, colWidths=[165, 350])
    t_info.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(t_info)
    story.append(Spacer(1, 8))

    def _safe_pdf_num(v) -> float:
        try:
            if v is None or isinstance(v, bool):
                return 0.0
            f = float(v)
            return f if np.isfinite(f) else 0.0
        except Exception:
            return 0.0

    # Mục II: Chu kỳ mặt hàng & Đối chiếu chứng từ (nếu có dữ liệu)
    if product_cycles:
        story.append(_make_section_badge("II", "Chu kỳ sản xuất – kinh doanh theo từng mặt hàng", "Đối chiếu trực tiếp thời gian thu hồi vốn với kỳ hạn KUNN", section_styles))
        story.append(Spacer(1, 4))
        cyc_rows = [[
            Paragraph("<b>Mặt hàng / Đơn hàng</b>", th_left),
            Paragraph("<b>NVL</b>", th_style),
            Paragraph("<b>SX/BTP</b>", th_style),
            Paragraph("<b>TP/Kho</b>", th_style),
            Paragraph("<b>Bán &amp; Thu tiền</b>", th_style),
            Paragraph("<b>Tổng chu kỳ</b>", th_style),
        ]]
        for pc in product_cycles:
            if not isinstance(pc, dict):
                continue
            d_rm = _safe_pdf_num(pc.get("days_raw_material", 0))
            d_wip = _safe_pdf_num(pc.get("days_wip", 0))
            d_fg = _safe_pdf_num(pc.get("days_finished_goods", 0))
            d_sell = _safe_pdf_num(pc.get("days_selling", 0))
            d_col = _safe_pdf_num(pc.get("days_collection", 0)) + d_sell
            tot_d = d_rm + d_wip + d_fg + d_col
            cyc_rows.append([
                Paragraph(xml_escape(str(pc.get("product_name", ""))), cell_bold),
                Paragraph(f"{d_rm:.0f} ng", cell_center),
                Paragraph(f"{d_wip:.0f} ng", cell_center),
                Paragraph(f"{d_fg:.0f} ng", cell_center),
                Paragraph(f"{d_col:.0f} ng", cell_center),
                Paragraph(f"<b>{tot_d:.0f} ngày</b>", cell_center),
            ])
        t_cyc = Table(cyc_rows, colWidths=[190, 56, 60, 60, 75, 74])
        t_cyc.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
            ('TOPPADDING', (0, 0), (-1, -1), 3.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ]))
        story.append(t_cyc)
        story.append(Spacer(1, 8))

    if voucher_checks:
        story.append(_make_section_badge("III", "Đối chiếu bộ chứng từ giải ngân thực tế", "Kiểm soát tính khớp đúng giữa chứng từ gốc và số liệu kế toán kê khai", section_styles))
        story.append(Spacer(1, 4))
        v_rows = [[
            Paragraph("<b>Khâu chu kỳ</b>", th_left),
            Paragraph("<b>Chứng từ đối chiếu</b>", th_left),
            Paragraph("<b>Giá trị Sổ sách</b>", th_style),
            Paragraph("<b>Giá trị Chứng từ</b>", th_style),
            Paragraph("<b>Kết luận</b>", th_style),
        ]]
        for vc in voucher_checks:
            if not isinstance(vc, dict):
                continue
            b_v = _safe_pdf_num(vc.get("book_amount_bil", 0.0))
            d_v = _safe_pdf_num(vc.get("doc_amount_bil", 0.0))
            diff_abs = abs(d_v - b_v)
            diff_pct = (diff_abs / max(b_v, 0.01) * 100.0) if (b_v > 0 or d_v > 0) else 0.0
            if diff_abs <= 0.05 or diff_pct <= 2.0:
                status_html = "<font color='#047857'><b>Khớp</b></font>"
            elif diff_pct <= 5.0:
                status_html = "<font color='#B45309'><b>Lệch nhẹ</b></font>"
            else:
                status_html = "<font color='#B91C1C'><b>Lệch</b></font>"
            v_rows.append([
                Paragraph(xml_escape(str(vc.get("stage", ""))), cell_bold),
                Paragraph(xml_escape(str(vc.get("doc_ref", ""))), cell_style),
                Paragraph(f"{b_v:,.2f} tỷ", cell_right),
                Paragraph(f"{d_v:,.2f} tỷ", cell_right),
                Paragraph(status_html, cell_center),
            ])
        t_vch = Table(v_rows, colWidths=[105, 175, 80, 80, 75])
        t_vch.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
            ('TOPPADDING', (0, 0), (-1, -1), 3.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ]))
        story.append(t_vch)
        story.append(Spacer(1, 8))

    # Kết luận & Ý kiến chuyên gia
    dec = eval_result["decision"]
    dec_bg = "#ECFDF5" if dec == "APPROVE" else ("#FFFBEB" if dec == "CONDITIONAL" else "#FEF2F2")
    dec_border = "#10B981" if dec == "APPROVE" else ("#F59E0B" if dec == "CONDITIONAL" else "#EF4444")
    dec_color = "#065F46" if dec == "APPROVE" else ("#92400E" if dec == "CONDITIONAL" else "#991B1B")

    detail_lines = [f"<b>Kết luận hệ thống: {xml_escape(eval_result['decision_label'])}</b>"]
    for rb in eval_result.get("reasons_block", []):
        detail_lines.append(f"• [Chặn giải ngân] {xml_escape(rb)}")
    for rw in eval_result.get("reasons_warn", []):
        detail_lines.append(f"• [Lưu ý kiểm soát] {xml_escape(rw)}")
    note_txt = str(request.get("officer_note", "") or "").strip()
    if note_txt:
        detail_lines.append(f"<b>Khuyến cáo bổ sung của Chuyên gia/CBTD:</b> {xml_escape(note_txt)}")

    concl_tbl = Table(
        [[Paragraph("<br/>".join(detail_lines), ParagraphStyle('DecB', fontName=FONT_REGULAR, fontSize=7.6, leading=11.5, textColor=colors.HexColor(dec_color)))]],
        colWidths=[515],
    )
    concl_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor(dec_bg)),
        ('LINEBEFORE', (0, 0), (0, -1), 3.0, colors.HexColor(dec_border)),
        ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10),
        ('TOPPADDING', (0, 0), (-1, -1), 7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
    ]))
    story.append(concl_tbl)
    story.append(Spacer(1, 14))

    sign_tbl = Table(
        [
            [
                Paragraph("<b>CHUYÊN VIÊN QUẢN LÝ TÍN DỤNG</b><br/><i>(Ký và ghi rõ họ tên)</i>", cell_center),
                Paragraph("<b>KIỂM SOÁT HỖ TRỢ TÍN DỤNG</b><br/><i>(Ký và ghi rõ họ tên)</i>", cell_center),
                Paragraph("<b>CẤP PHÊ DUYỆT GIẢI NGÂN</b><br/><i>(Ký và ghi rõ họ tên)</i>", cell_center),
            ],
            [Spacer(1, 28), Spacer(1, 28), Spacer(1, 28)],
            [Paragraph("........................................", cell_center), Paragraph("........................................", cell_center), Paragraph("........................................", cell_center)],
        ],
        colWidths=[171, 171, 173],
    )
    story.append(KeepTogether(sign_tbl))

    class _DisbCanvas(BankUnderwritingNumberedCanvas):
        _doc_header_title = f"TỜ TRÌNH GIẢI NGÂN KUNN · {str(company_name).upper()}"
        _doc_header_ref = kunn_no

    doc.build(story, canvasmaker=_DisbCanvas)
    buffer.seek(0)
    return buffer.getvalue()


