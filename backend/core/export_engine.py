"""
DEAC Platform — Export Engine
Generates PDF and DOCX reports containing results, charts, and metadata.
"""

import io
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from fpdf.fonts import FontFace
from backend.config.settings import get_settings
from backend.models import AnalyticsResult, ExportFormat

logger = logging.getLogger(__name__)
settings = get_settings()


class ExportEngine:
    def __init__(self):
        self.output_dir = Path(settings.EXPORT_OUTPUT_DIR)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _clean_str(self, s: str) -> str:
        """Strip markdown, emojis, and non-latin-1 characters for FPDF compatibility."""
        import re as _re
        if not s:
            return ""

        # Strip markdown bold/italic markers so plain text is readable in PDF
        s = _re.sub(r'\*\*([^*]*)\*\*', r'\1', s)
        s = _re.sub(r'\*([^*]*)\*', r'\1', s)
        # Strip markdown list markers
        s = _re.sub(r'^\s*[-*\u2022]\s+', '  ', s, flags=_re.MULTILINE)

        # Map common high-unicode \u2192 latin-1 equivalents
        replacements = {
            "\u2013": "-",   "\u2014": "-",
            "\u2018": "'",   "\u2019": "'",
            "\u201c": '"',   "\u201d": '"',
            "\u2022": "*",   "\u2212": "-",
            "\u00a0": " ",   "\u2026": "...",
            # Emoji replacements so PDF doesn't crash
            "\u2705": "[OK]",    "\u274c": "[X]",
            "\u26a0": "[!]",     "\u2139": "[i]",
            "\u2714": "[OK]",    "\u270d": "",
            "\U0001f4ca": "",    "\U0001f4c4": "",
            "\U0001f4e5": "",    "\U0001f4c8": "",
            "\U0001f4cb": "",    "\U0001f4dd": "",
            "\U0001f522": "",    "\U0001f4c5": "",
            "\u2728": "",        "\u2b50": "",
            "\u2764": "",        "\U0001f44d": "",
            "\U0001f44f": "",    "\u2615": "",
        }
        for orig, repl in replacements.items():
            s = s.replace(orig, repl)

        # Remove any remaining characters outside latin-1 (0x00\u20130xFF)
        return s.encode("latin-1", errors="ignore").decode("latin-1")

    def _filename(self, session_id: str, fmt: ExportFormat) -> Path:
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        return self.output_dir / f"report_{session_id[:8]}_{ts}.{fmt.value}"

    # ─────────────────────────────────────────────────────────────────────────
    # PDF Export
    # ─────────────────────────────────────────────────────────────────────────

    def _write_result_pdf_content(self, pdf, result: AnalyticsResult):
        # Filters
        if result.query_plan and result.query_plan.filters:
            pdf.set_font("helvetica", "B", 11)
            pdf.set_text_color(22, 33, 62)
            pdf.cell(0, 8, "Applied Filters:", ln=1)  # type: ignore[call-arg]
            pdf.set_font("helvetica", "", 10)
            pdf.set_text_color(50, 50, 50)
            for f in result.query_plan.filters:
                filter_text = self._clean_str(f"  - {f.column} {f.operator.value} {f.value}")
                pdf.cell(0, 6, filter_text, ln=1)  # type: ignore[call-arg]
            pdf.ln(4)
            
        # Summary
        if result.natural_language_summary:
            pdf.set_font("helvetica", "B", 11)
            pdf.set_text_color(22, 33, 62)
            pdf.cell(0, 8, "Summary:", ln=1)  # type: ignore[call-arg]
            pdf.set_font("helvetica", "", 10)
            pdf.set_text_color(30, 30, 30)
            
            # Use multi_cell to handle text wrapping
            clean_summary = self._clean_str(result.natural_language_summary)
            pdf.multi_cell(0, 6, clean_summary)
            pdf.ln(6)
            
        # Draw Visuals (Chart) if present
        if result.chart_data and "data" in result.chart_data:
            chart_data = result.chart_data
            raw_points = chart_data["data"]
            chart_type = chart_data.get("type", "bar")
            
            if raw_points:
                data_points = raw_points  # show all items, no cap

                pdf.set_font("helvetica", "B", 11)
                pdf.set_text_color(22, 33, 62)

                if chart_type == "pie":
                    chart_title = "Visualization (Distribution Breakdown)"
                else:
                    chart_title = f"Visualization ({chart_type.capitalize()} Chart)"
                pdf.cell(0, 8, self._clean_str(chart_title) + ":", ln=1)  # type: ignore[call-arg]
                pdf.ln(2)

                # Setup chart coordinates
                x_start = 25
                y_start = pdf.get_y()
                chart_w = 165
                chart_h = 45
                y_end = y_start + chart_h

                # Check for page overflow before drawing (chart area height is ~50mm)
                if y_end > 255:
                    pdf.add_page()
                    y_start = pdf.get_y()
                    y_end = y_start + chart_h

                # Draw outer border/background grid lines
                pdf.set_draw_color(230, 230, 230)
                pdf.set_line_width(0.2)

                # Find max value for scaling
                values = [dp["value"] for dp in data_points if isinstance(dp.get("value"), (int, float))]
                max_val = max(values) if values else 1.0
                if max_val <= 0:
                    max_val = 1.0

                # Draw Y-Axis grid lines & labels (4 lines)
                pdf.set_font("helvetica", "", 7)
                pdf.set_text_color(120, 120, 120)
                for i in range(5):
                    grid_y = y_end - (i * (chart_h / 4))
                    pdf.line(x_start, grid_y, x_start + chart_w, grid_y)
                    # Label
                    lbl_val = (max_val / 4) * i
                    val_label = f"{lbl_val:,.0f}" if lbl_val >= 1 else f"{lbl_val:.2f}"
                    pdf.text(x_start - 12, grid_y + 1, val_label)

                # Draw pie chart
                if chart_type == "pie":
                    import math
                    total = sum(
                        dp.get("value", 0) for dp in data_points
                        if isinstance(dp.get("value"), (int, float))
                    ) or 1.0
                    pie_colors = [
                        (79, 142, 247), (124, 92, 252), (34, 211, 160),
                        (245, 158, 11), (244, 63, 94), (6, 182, 212), (168, 85, 247)
                    ]
                    pie_w = chart_w * 0.52
                    cx = x_start + pie_w / 2
                    cy = y_start + chart_h / 2
                    radius = min(pie_w, chart_h) / 2 - 2
                    start_angle = -90.0  # 12 o'clock

                    for i, dp in enumerate(data_points):
                        val = dp.get("value", 0)
                        if not isinstance(val, (int, float)) or val <= 0:
                            continue
                        sweep = (val / total) * 360.0
                        color = pie_colors[i % len(pie_colors)]
                        pdf.set_fill_color(*color)
                        pdf.set_draw_color(255, 255, 255)
                        pdf.set_line_width(0.4)
                        # Approximate sector as polygon
                        steps = max(20, int(abs(sweep) / 3))
                        pts = [(cx, cy)]
                        for j in range(steps + 1):
                            a = math.radians(start_angle + j * sweep / steps)
                            pts.append((cx + radius * math.cos(a), cy + radius * math.sin(a)))
                        pdf.polygon(pts, style="FD")
                        # Percentage label inside slice when large enough
                        if sweep > 18:
                            mid = math.radians(start_angle + sweep / 2)
                            lx = cx + radius * 0.62 * math.cos(mid)
                            ly = cy + radius * 0.62 * math.sin(mid)
                            pct_s = f"{val/total*100:.1f}%"
                            pdf.set_font("helvetica", "B", 7)
                            pdf.set_text_color(255, 255, 255)
                            pdf.text(lx - pdf.get_string_width(pct_s) / 2, ly + 1, pct_s)
                        start_angle += sweep

                    # Legend to the right of the pie
                    leg_x = x_start + chart_w * 0.57
                    leg_y = y_start + 4
                    for i, dp in enumerate(data_points[:10]):
                        color = pie_colors[i % len(pie_colors)]
                        pdf.set_fill_color(*color)
                        pdf.rect(leg_x, leg_y + i * 5.5, 3, 3, style="F")
                        name_s = self._clean_str(str(dp.get("name", "")))
                        if len(name_s) > 18:
                            name_s = name_s[:16] + ".."
                        pct = dp.get("value", 0) / total * 100
                        pdf.set_font("helvetica", "", 7)
                        pdf.set_text_color(50, 50, 50)
                        pdf.text(leg_x + 4.5, leg_y + i * 5.5 + 2.5, f"{name_s} ({pct:.1f}%)")

                # Draw bars (for bar/histogram/default)
                elif chart_type in ("bar", "histogram", "default"):
                    bar_colors = [
                        (79, 142, 247),   # Blue
                        (124, 92, 252),   # Purple
                        (34, 211, 160),   # Green
                        (245, 158, 11),   # Yellow
                        (244, 63, 94),    # Red
                        (6, 182, 212),    # Cyan
                        (168, 85, 247)    # Violet
                    ]

                    num_bars = len(data_points)
                    # Tighten spacing for many bars so all fit in the chart area
                    space_between = max(0.5, min(4, (chart_w * 0.15) / max(num_bars, 1)))
                    # Calculate width of each bar dynamically, no hard max
                    raw_bar_w = (chart_w - (space_between * (num_bars + 1))) / max(num_bars, 1)
                    bar_w = max(1.0, min(18.0, raw_bar_w))

                    total_bars_w = num_bars * bar_w + (num_bars - 1) * space_between
                    x_offset = (chart_w - total_bars_w) / 2
                    
                    for i, dp in enumerate(data_points):
                        # Color
                        color = bar_colors[i % len(bar_colors)]
                        pdf.set_fill_color(*color)
                        pdf.set_draw_color(*color)
                        
                        # Math
                        val = dp.get("value", 0)
                        h = (val / max_val) * chart_h
                        x = x_start + x_offset + i * (bar_w + space_between)
                        y = y_end - h
                        
                        # Draw bar
                        if h > 0:
                            pdf.rect(x, y, bar_w, h, style="FD")
                            
                        # Label under the X-Axis — truncate more aggressively for many bars
                        pdf.set_font("helvetica", "", 7)
                        pdf.set_text_color(80, 80, 80)

                        name_str = self._clean_str(str(dp.get("name", "")))
                        max_label_chars = max(3, int(bar_w / 1.8))
                        if len(name_str) > max_label_chars:
                            name_str = name_str[:max_label_chars - 2] + ".."

                        # Center label under bar
                        pdf.text(x + (bar_w / 2) - (pdf.get_string_width(name_str) / 2), y_end + 4, name_str)

                        # Show value above bar (skip if bars are very narrow)
                        if bar_w >= 5:
                            pdf.set_font("helvetica", "B", 7)
                            pdf.set_text_color(50, 50, 50)
                            val_str = f"{val:,.0f}" if val >= 1 else f"{val:.2f}"
                            pdf.text(x + (bar_w / 2) - (pdf.get_string_width(val_str) / 2), y - 2, val_str)
                
                elif chart_type == "line":
                    # Line Chart Drawing
                    pdf.set_draw_color(79, 142, 247) # Blue
                    pdf.set_line_width(1.0)
                    
                    num_points = len(data_points)
                    if num_points > 1:
                        col_step = chart_w / (num_points - 1)
                        x_offset = 0
                    else:
                        col_step = 0
                        x_offset = chart_w / 2
                    
                    prev_x = None
                    prev_y = None
                    for i, dp in enumerate(data_points):
                        val = dp.get("value", 0)
                        x = x_start + x_offset + i * col_step
                        y = y_end - (val / max_val) * chart_h
                        
                        # Draw line connection
                        if prev_x is not None:
                            pdf.line(prev_x, prev_y, x, y)
                            
                        # Draw dot/marker
                        pdf.set_fill_color(124, 92, 252) # Purple
                        pdf.set_draw_color(79, 142, 247)
                        pdf.circle(x, y, 1.5, style="FD")
                        
                        # Label under the X-Axis
                        pdf.set_font("helvetica", "", 7)
                        pdf.set_text_color(80, 80, 80)
                        name_str = self._clean_str(str(dp.get("name", "")))
                        if len(name_str) > 12:
                            name_str = name_str[:10] + ".."
                        pdf.text(x - (pdf.get_string_width(name_str) / 2), y_end + 4, name_str)
                        
                        # Value label above point
                        pdf.set_font("helvetica", "B", 7)
                        pdf.set_text_color(50, 50, 50)
                        val_str = f"{val:,.0f}" if val >= 1 else f"{val:.2f}"
                        pdf.text(x - (pdf.get_string_width(val_str) / 2), y - 3, val_str)
                        
                        prev_x = x
                        prev_y = y
                
                # Reset margins/positions
                pdf.set_y(y_end + 10)
                pdf.ln(5)
            
        # Results Table
        rows = result.rows[: settings.EXPORT_MAX_ROWS_IN_DOC]
        pdf.set_font("helvetica", "B", 11)
        pdf.set_text_color(22, 33, 62)
        pdf.cell(0, 8, f"Results ({min(len(rows), settings.EXPORT_MAX_ROWS_IN_DOC)} rows):", ln=1)  # type: ignore[call-arg]
        
        if rows and result.columns:
            # Calculate column widths dynamically to fit page width (190mm total width)
            col_count = len(result.columns)
            col_widths = tuple(190.0 / col_count for _ in range(col_count))
            
            # Setup styles
            header_style = FontFace(color=(255, 255, 255), fill_color=(15, 52, 96), emphasis="B", size_pt=9)
            zebra_style = FontFace(fill_color=(245, 245, 245), size_pt=8)
            normal_style = FontFace(size_pt=8)
            
            with pdf.table(
                col_widths=col_widths,
                align="LEFT",
                text_align="LEFT",
                line_height=5,
            ) as table:
                # Table Header
                h_row = table.row()
                for col in result.columns:
                    h_row.cell(self._clean_str(str(col)), style=header_style)
                
                # Table Body
                for idx, row in enumerate(rows):
                    d_row = table.row()
                    row_style = zebra_style if idx % 2 == 1 else normal_style
                    for col in result.columns:
                        val_str = self._clean_str(str(row.get(col, "")))
                        d_row.cell(val_str, style=row_style)

    def export_pdf(
        self,
        result: Optional[AnalyticsResult],
        report_name: str,
        session_id: str,
        user_id: str,
        items: Optional[list] = None,
    ) -> str:
        """Generate a PDF and return the file path using fpdf2 (pure python)."""
        from fpdf import FPDF
        
        class DEACPDF(FPDF):
            def header(self):
                self.set_font("helvetica", "B", 16)
                self.set_text_color(15, 52, 96) # Dark Blue #0F3460
                self.cell(0, 10, f"DEAC Analytics Report", border=0, ln=1, align="L")  # type: ignore[call-arg]
                self.set_draw_color(233, 69, 96) # Crimson #E94560
                self.set_line_width(1)
                self.line(10, self.get_y(), 200, self.get_y())
                self.ln(5)

            def footer(self):
                self.set_y(-15)
                self.set_font("helvetica", "I", 8)
                self.set_text_color(128, 128, 128)
                self.cell(0, 10, f"Page {self.page_no()}/{{nb}} | Generated by DEAC Platform", border=0, align="C")

        pdf = DEACPDF()
        pdf.alias_nb_pages()
        pdf.add_page()
        pdf.set_margins(10, 10, 10)
        
        if items:
            # Consolidated Report Title
            pdf.set_font("helvetica", "B", 14)
            pdf.set_text_color(22, 33, 62) # Deep navy
            pdf.cell(0, 10, self._clean_str(f"Consolidated Report: {report_name}"), ln=1)  # type: ignore[call-arg]
            
            # Metadata
            pdf.set_font("helvetica", "", 10)
            pdf.set_text_color(100, 100, 100)
            now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
            pdf.cell(0, 6, f"Generated: {now} | User: {user_id} | Queries: {len(items)}", ln=1)  # type: ignore[call-arg]
            pdf.ln(6)
            
            for idx, item in enumerate(items):
                if idx > 0:
                    pdf.add_page()
                
                # Query Subheading
                pdf.set_font("helvetica", "B", 12)
                pdf.set_text_color(15, 52, 96)
                pdf.cell(0, 8, self._clean_str(f"Query {idx + 1}: {item.query}"), ln=1)  # type: ignore[call-arg]
                pdf.set_draw_color(200, 200, 200)
                pdf.set_line_width(0.5)
                pdf.line(10, pdf.get_y(), 200, pdf.get_y())
                pdf.ln(4)
                
                self._write_result_pdf_content(pdf, item.result)
        else:
            if result is None:
                raise ValueError("result must be provided for single-report PDF export")
            # Single export flow
            # Report Name
            pdf.set_font("helvetica", "B", 14)
            pdf.set_text_color(22, 33, 62) # Deep navy
            pdf.cell(0, 10, self._clean_str(f"Report: {report_name}"), ln=1)  # type: ignore[call-arg]

            # Metadata
            pdf.set_font("helvetica", "", 10)
            pdf.set_text_color(100, 100, 100)
            now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
            pdf.cell(0, 6, f"Generated: {now} | User: {user_id} | Total Rows: {result.total_rows}", ln=1)  # type: ignore[call-arg]
            pdf.ln(4)

            self._write_result_pdf_content(pdf, result)
            
        out_path = self._filename(session_id, ExportFormat.PDF)
        pdf.output(str(out_path))
        logger.info(f"PDF exported via fpdf2: {out_path}")
        return str(out_path)


    def _build_html(
        self, result: AnalyticsResult, report_name: str, user_id: str
    ) -> str:
        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
        filters_html = ""
        if result.query_plan and result.query_plan.filters:
            filter_items = "".join(
                f"<li>{f.column} {f.operator.value} {f.value}</li>"
                for f in result.query_plan.filters
            )
            filters_html = f"<h3>Applied Filters</h3><ul>{filter_items}</ul>"

        # Table rows (cap at export max)
        rows = result.rows[: settings.EXPORT_MAX_ROWS_IN_DOC]
        headers = "".join(f"<th>{col}</th>" for col in result.columns)
        body_rows = "".join(
            "<tr>" + "".join(f"<td>{row.get(col, '')}</td>" for col in result.columns) + "</tr>"
            for row in rows
        )

        plan = result.query_plan
        op_desc = (
            f"Operation: <strong>{plan.operation.value if plan.operation else 'N/A'}</strong> "
            f"| Grouped by: <strong>{plan.group_by or 'N/A'}</strong>"
            if plan else ""
        )

        return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>{report_name} — DEAC Export</title>
<style>
  body {{ font-family: 'Segoe UI', Arial, sans-serif; margin: 40px; color: #1a1a2e; }}
  h1 {{ color: #0f3460; border-bottom: 3px solid #e94560; padding-bottom: 8px; }}
  h3 {{ color: #16213e; margin-top: 24px; }}
  .meta {{ color: #666; font-size: 12px; margin-bottom: 20px; }}
  .summary {{ background: #f0f4ff; border-left: 4px solid #0f3460; padding: 12px 16px; margin: 16px 0; border-radius: 4px; }}
  table {{ border-collapse: collapse; width: 100%; margin-top: 16px; font-size: 13px; }}
  th {{ background: #0f3460; color: white; padding: 8px 12px; text-align: left; }}
  td {{ padding: 6px 12px; border-bottom: 1px solid #e0e0e0; }}
  tr:nth-child(even) td {{ background: #f9f9f9; }}
  .footer {{ margin-top: 32px; font-size: 11px; color: #999; border-top: 1px solid #eee; padding-top: 8px; }}
</style>
</head>
<body>
  <h1>📊 {report_name}</h1>
  <div class="meta">
    Generated: {now} | User: {user_id} | Total records: {result.total_rows}
  </div>
  {filters_html}
  <p class="meta">{op_desc}</p>
  {'<div class="summary">' + result.natural_language_summary + '</div>' if result.natural_language_summary else ''}
  <h3>Results ({min(len(rows), settings.EXPORT_MAX_ROWS_IN_DOC)} rows shown)</h3>
  <table>
    <thead><tr>{headers}</tr></thead>
    <tbody>{body_rows}</tbody>
  </table>
  <div class="footer">
    Generated by DEAC — Dynamic Enterprise Analytics Copilot Platform
  </div>
</body>
</html>"""

    # ─────────────────────────────────────────────────────────────────────────
    # DOCX Export
    # ─────────────────────────────────────────────────────────────────────────

    def _write_result_docx_content(self, doc, result: AnalyticsResult):
        # Filters
        if result.query_plan and result.query_plan.filters:
            doc.add_heading("Applied Filters", level=3)
            for f in result.query_plan.filters:
                doc.add_paragraph(
                    f"{f.column} {f.operator.value} {f.value}", style="List Bullet"
                )

        # Summary
        if result.natural_language_summary:
            doc.add_heading("Summary", level=3)
            doc.add_paragraph(result.natural_language_summary)

        # Table
        doc.add_heading(f"Results ({min(len(result.rows), settings.EXPORT_MAX_ROWS_IN_DOC)} rows)", level=3)
        rows = result.rows[: settings.EXPORT_MAX_ROWS_IN_DOC]

        if rows and result.columns:
            table = doc.add_table(rows=1 + len(rows), cols=len(result.columns))
            table.style = "Light Shading Accent 1"

            # Header
            for j, col in enumerate(result.columns):
                table.cell(0, j).text = col

            # Data rows
            for i, row in enumerate(rows, start=1):
                for j, col in enumerate(result.columns):
                    table.cell(i, j).text = str(row.get(col, ""))

    def export_docx(
        self,
        result: Optional[AnalyticsResult],
        report_name: str,
        session_id: str,
        user_id: str,
        items: Optional[list] = None,
    ) -> str:
        try:
            from docx import Document
            from docx.shared import Pt, RGBColor, Inches
            from docx.enum.text import WD_ALIGN_PARAGRAPH
        except ImportError:
            raise RuntimeError(
                "python-docx not installed. Run: pip install python-docx"
            )

        doc = Document()
        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

        if items:
            # Title
            title = doc.add_heading(f"Consolidated Report: {report_name}", level=1)
            title.runs[0].font.color.rgb = RGBColor(15, 52, 96)

            # Metadata
            doc.add_paragraph(f"Generated: {now} | User: {user_id} | Queries: {len(items)}")

            for idx, item in enumerate(items):
                if idx > 0:
                    doc.add_page_break()
                
                # Query Subheading
                q_head = doc.add_heading(f"Query {idx + 1}: {item.query}", level=2)
                q_head.runs[0].font.color.rgb = RGBColor(15, 52, 96)
                
                self._write_result_docx_content(doc, item.result)
        else:
            if result is None:
                raise ValueError("result must be provided for single-report DOCX export")
            # Title
            title = doc.add_heading(report_name, level=1)
            title.runs[0].font.color.rgb = RGBColor(15, 52, 96)

            # Metadata
            doc.add_paragraph(f"Generated: {now} | User: {user_id} | Records: {result.total_rows}")

            self._write_result_docx_content(doc, result)

        # Footer
        doc.add_paragraph()
        doc.add_paragraph("Generated by DEAC — Dynamic Enterprise Analytics Copilot Platform")

        out_path = self._filename(session_id, ExportFormat.DOCX)
        doc.save(str(out_path))
        logger.info(f"DOCX exported: {out_path}")
        return str(out_path)

    def export_xlsx(
        self,
        result: Optional[AnalyticsResult],
        report_name: str,
        session_id: str,
        user_id: str,
        items: Optional[list] = None,
    ) -> str:
        """Generate an Excel workbook using xlsxwriter and return the file path."""
        import re
        import xlsxwriter
        
        out_path = self._filename(session_id, ExportFormat.XLSX)
        workbook = xlsxwriter.Workbook(str(out_path))
        
        # Format presets
        header_format = workbook.add_format({
            "bold": True,
            "font_color": "white",
            "bg_color": "#0F3460",
            "border": 1,
            "align": "left",
        })
        cell_format = workbook.add_format({
            "border": 1,
            "align": "left",
        })
        title_format = workbook.add_format({
            "bold": True,
            "font_size": 14,
            "font_color": "#16213E",
        })
        meta_format = workbook.add_format({
            "font_size": 10,
            "font_color": "#555555",
            "italic": True,
        })
        
        used_sheetnames = set()
        
        def write_sheet(ws_name: str, res: AnalyticsResult, query_title: Optional[str] = None):
            # Clean invalid characters in Excel sheet name & limit to 30 chars
            clean_name = re.sub(r"[\\*?:/\[\]]", "", ws_name)[:30].strip()
            if not clean_name:
                clean_name = "Sheet"
                
            base_name = clean_name
            counter = 1
            while base_name.lower() in used_sheetnames:
                base_name = f"{clean_name[:26]}_{counter}"
                counter += 1
                
            used_sheetnames.add(base_name.lower())
            ws = workbook.add_worksheet(base_name)
            
            # Title
            ws.write("A1", query_title or report_name, title_format)  # type: ignore[arg-type]

            # Metadata
            now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
            ws.write("A2", f"Generated: {now} | User: {user_id} | Total Rows: {res.total_rows}", meta_format)  # type: ignore[arg-type]
            
            row_idx = 3
            if res.natural_language_summary:
                ws.write(row_idx, 0, f"Summary: {res.natural_language_summary}", meta_format)
                row_idx += 2
            else:
                row_idx += 1
                
            if res.columns:
                # Headers
                for col_idx, col in enumerate(res.columns):
                    ws.write(row_idx, col_idx, col, header_format)
                row_idx += 1
                
                # Data Rows
                rows_to_export = res.rows[: settings.EXPORT_MAX_ROWS_IN_DOC]
                for r in rows_to_export:
                    for col_idx, col in enumerate(res.columns):
                        val = r.get(col)
                        if val is None:
                            ws.write(row_idx, col_idx, "", cell_format)
                        elif isinstance(val, (int, float)):
                            ws.write_number(row_idx, col_idx, val, cell_format)
                        else:
                            ws.write(row_idx, col_idx, str(val), cell_format)
                    row_idx += 1
                    
                # Autofit column widths
                for col_idx, col in enumerate(res.columns):
                    max_len = len(str(col))
                    for r in rows_to_export[:20]:
                        val_len = len(str(r.get(col, "")))
                        if val_len > max_len:
                            max_len = val_len
                    ws.set_column(col_idx, col_idx, min(max_len + 3, 50))
        
        if items:
            for idx, item in enumerate(items):
                sheet_title = f"Query {idx + 1}"
                write_sheet(sheet_title, item.result, f"Query {idx + 1}: {item.query}")
        else:
            if result is None:
                raise ValueError("result must be provided for single-report XLSX export")
            write_sheet(report_name, result)
            
        workbook.close()
        logger.info(f"XLSX exported via xlsxwriter: {out_path}")
        return str(out_path)

    # ─────────────────────────────────────────────────────────────────────────
    # Unified Export
    # ─────────────────────────────────────────────────────────────────────────

    def export(
        self,
        fmt: ExportFormat,
        result: Optional[AnalyticsResult],
        report_name: str,
        session_id: str,
        user_id: str,
        items: Optional[list] = None,
    ) -> str:
        if fmt == ExportFormat.PDF:
            return self.export_pdf(result, report_name, session_id, user_id, items)
        elif fmt == ExportFormat.DOCX:
            return self.export_docx(result, report_name, session_id, user_id, items)
        elif fmt == ExportFormat.XLSX:
            return self.export_xlsx(result, report_name, session_id, user_id, items)
        else:
            raise ValueError(f"Unsupported export format: {fmt}")
