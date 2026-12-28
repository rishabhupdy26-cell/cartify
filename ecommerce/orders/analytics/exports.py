import csv
from datetime import datetime
from decimal import Decimal
from io import BytesIO, StringIO
from xml.sax.saxutils import escape

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from .reports import NOTES, SECTIONS


FORMATS = {'csv': 'text/csv; charset=utf-8', 'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
           'pdf': 'application/pdf'}
EXPORTS = {key: label for key, label in SECTIONS.items() if key not in ('insights', 'exports')}
ACCENT = '#8E1B52'


def financial_text(value, kind=''):
    if value is None:
        return 'Unavailable'
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if isinstance(value, (int, Decimal)):
        if kind == 'money':
            return f'INR {value:,.2f}'
        if kind == 'percent':
            return f'{value:,.2f}%'
        return f'{value:,.2f}' if isinstance(value, Decimal) else f'{value:,}'
    return str(value)


def safe_cell(value):
    if isinstance(value, str) and value.lstrip(' \r\n\t\v\f\ufeff').startswith(('=', '+', '-', '@', '＝', '＋', '－', '＠')):
        return "'" + value
    if isinstance(value, str) and value.startswith(('\t', '\r', '\n')):
        return "'" + value
    return value


def report_tables(data, key):
    sections = ('overview', 'sales', 'revenue') if key == 'overview' else (key,)
    return [item for section in sections for item in data['sections'][section]['tables']]


def label_date(iso):
    return timezone.localtime(datetime.fromisoformat(iso)).strftime('%d %b %Y, %H:%M %Z')


def csv_report(data, key, scope):
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(['Cartify', EXPORTS[key]])
    writer.writerow(['Selected dates', *data['period']])
    writer.writerow(['Comparison dates', *data['previous']])
    writer.writerow(['Generated', label_date(data['generated'])])
    writer.writerow(['Filters', safe_cell(scope)])
    writer.writerow(['Method', NOTES[key]])
    if data['sections'][key]['note']:
        writer.writerow([safe_cell(data['sections'][key]['note'])])
    for item in report_tables(data, key):
        writer.writerow([])
        writer.writerow([safe_cell(item['title'])])
        writer.writerow(item['columns'])
        writer.writerows([[safe_cell(value) if value is not None else 'Unavailable' for value in row] for row in item['rows']])
    return buffer.getvalue().encode('utf-8-sig')


def excel_report(data, key, scope):
    workbook = Workbook()
    intro = workbook.active
    intro.title = 'Summary'
    intro.append(['Cartify', EXPORTS[key]])
    intro.append(['Selected dates', *data['period']])
    intro.append(['Comparison dates', *data['previous']])
    intro.append(['Generated', label_date(data['generated'])])
    intro.append(['Filters', safe_cell(scope)])
    intro.append(['Method', NOTES[key]])
    if data['sections'][key]['note']:
        intro.append(['Availability', safe_cell(data['sections'][key]['note'])])
    intro.append([])
    intro.append(['KPI', 'Current', 'Previous', 'Change (% or pp)'])
    row_index = intro.max_row
    for item in data['metrics']:
        intro.append([item['label'], item['value'], item['previous'], item['delta']])
        for column in (2, 3):
            apply_format(intro.cell(intro.max_row, column), item['type'])
        if item['type'] == 'percent':
            intro.cell(intro.max_row, 4).number_format = '0.00" pp"'
        else:
            apply_format(intro.cell(intro.max_row, 4), 'percent')
    style_sheet(intro, row_index)

    for item in report_tables(data, key):
        sheet = workbook.create_sheet(item['title'][:31].translate(str.maketrans({c: ' ' for c in '[]:*?/\\'})))
        sheet.append(item['columns'])
        for values in item['rows']:
            sheet.append([safe_cell(value) for value in values])
        for column, kind in enumerate(item['types'], 1):
            for i in range(2, sheet.max_row + 1):
                apply_format(sheet.cell(i, column), kind)
        style_sheet(sheet, 1)
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def apply_format(cell, kind):
    if kind == 'money':
        cell.number_format = '"INR "#,##0.00'
    elif kind == 'percent':
        cell.number_format = '0.00"%"'
    elif isinstance(cell.value, Decimal):
        cell.number_format = '#,##0.00'


def style_sheet(sheet, heading):
    for cell in sheet[heading]:
        cell.fill = PatternFill('solid', fgColor=ACCENT.lstrip('#'))
        cell.font = Font(name='Calibri', color='FFFFFF', bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical='center')
    sheet.row_dimensions[heading].height = 32
    sheet.freeze_panes = f'B{heading + 1}'
    sheet.auto_filter.ref = f'A{heading}:{get_column_letter(sheet.max_column)}{sheet.max_row}'
    for column in sheet.columns:
        width = max((min(len(str(cell.value or '')), 60) for cell in column), default=12)
        sheet.column_dimensions[column[0].column_letter].width = max(13, width + 3)


def pdf_report(data, key, scope):
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=landscape(A4), title=f'Cartify · {EXPORTS[key]}',
                                 leftMargin=15 * mm, rightMargin=15 * mm, topMargin=18 * mm, bottomMargin=16 * mm)
    styles = getSampleStyleSheet()
    tiny = ParagraphStyle('AnalyticsRow', parent=styles['BodyText'], fontSize=8, leading=10, alignment=TA_LEFT)
    head = ParagraphStyle('AnalyticsHeader', parent=tiny, textColor=colors.white)
    facts = data['sections'][key]
    elements = [Paragraph('Cartify | Business Intelligence', styles['Heading3']),
                Paragraph(escape(facts['title']), styles['Title']),
                Paragraph(escape(f"Selected dates: {' to '.join(data['period'])} | Generated: {label_date(data['generated'])}"), styles['Normal']),
                Paragraph(escape(f'Filters: {scope}'), styles['Normal']), Spacer(1, 5 * mm),
                Paragraph('Executive summary', styles['Heading2']),
                Paragraph(escape(f"Recognised revenue: {financial_text(data['metrics'][0]['value'], 'money')}. "
                                 f"Eligible units sold: {financial_text(data['metrics'][1]['value'])}. "
                                 f"Orders placed: {financial_text(data['metrics'][2]['value'])}."), styles['Normal']),
                Paragraph(escape(NOTES[key]), styles['Normal'])]
    if facts['note']:
        elements.append(Paragraph(escape(facts['note']), styles['Normal']))
    if facts['charts'] and key != 'forecast':
        drawing = pdf_chart(facts['charts'][0])
        if drawing:
            elements += [Spacer(1, 3 * mm), drawing]

    for item in report_tables(data, key):
        elements.extend([Spacer(1, 3 * mm), Paragraph(escape(item['title']), styles['Heading2'])])
        if not item['rows']:
            elements.append(Paragraph('No matching records.', styles['Normal']))
            continue
        cells = [[Paragraph(escape(str(value)), head) for value in item['columns']]]
        for row in item['rows']:
            cells.append([Paragraph(escape(financial_text(value, item['types'][i] if i < len(item['types']) else '')), tiny)
                          for i, value in enumerate(row)])
        sheet = LongTable(cells, repeatRows=1, colWidths=[document.width / len(item['columns'])] * len(item['columns']))
        sheet.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor(ACCENT)),
                                  ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9f1f6')]),
                                  ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                  ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
                                  ('TOPPADDING', (0, 0), (-1, -1), 7)]))
        elements.append(sheet)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 9)
        canvas.setFillColor(colors.HexColor(ACCENT))
        canvas.drawString(doc.leftMargin, 9 * mm, 'Cartify | Internal business report')
        canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, 9 * mm, f'Page {doc.page}')
        canvas.restoreState()

    document.build(elements, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def pdf_chart(series):
    primary = series['series'][0]['values'] if series['series'] else []
    if not primary or not any(value is not None and value > 0 for value in primary):
        return None
    bars = VerticalBarChart()
    bars.x, bars.y = 40, 40
    bars.width, bars.height = 620, 100
    indices = list(range(max(0, len(primary) - 10), len(primary)))
    bars.data = [[float(primary[i] or 0) for i in indices]]
    bars.bars[0].fillColor = colors.HexColor(ACCENT)
    bars.categoryAxis.categoryNames = [str(series['labels'][i])[:18] for i in indices]
    bars.categoryAxis.labels.fontSize = 7
    bars.valueAxis.valueMin = 0
    drawing = Drawing(660, 148)
    drawing.add(bars)
    return drawing


WRITERS = {'csv': csv_report, 'xlsx': excel_report, 'pdf': pdf_report}
