from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.graphics.shapes import Drawing, Path, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def receipt_pdf(payment):
    order = payment.order
    stream = BytesIO()
    styles = getSampleStyleSheet()
    rows = [['Product', 'Quantity', 'Unit price (INR)', 'Line total (INR)']]
    for line in order.items.all():
        rows.append([Paragraph(escape(line.product_name), styles['Normal']),
                     str(line.quantity), f'{line.price:,.2f}', f'{line.subtotal:,.2f}'])
    items = Table(rows, colWidths=[220, 55, 85, 85], repeatRows=1)
    items.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#a51c60')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.HexColor('#fcebf5'), colors.white]),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8), ('TOPPADDING', (0, 0), (-1, -1), 8),
    ]))
    facts = [
        f'Receipt UPI-{payment.pk:06d} | Order {order.order_number}',
        f'Customer: {order.full_name}', f'UPI reference: {payment.verified_reference}',
        f'Verified: {timezone.localtime(payment.verified_at):%d %b %Y, %H:%M %Z}',
        f'Coupon / checkout discount: INR {order.discount_amount:,.2f}',
        f'Delivery: INR {payment.delivery_charge:,.2f} | Additional taxes: INR {payment.tax_amount:,.2f}',
        f'Total verified: INR {payment.received_amount:,.2f}',
    ]
    pink = colors.HexColor('#a51c60')
    brand = Drawing(145, 34)
    brand.add(Rect(0, 3, 26, 25, 5, 5, strokeColor=None, fillColor=pink))
    handle = Path(strokeColor=colors.white, fillColor=None, strokeWidth=1.8)
    handle.moveTo(8, 19)
    handle.curveTo(8, 28, 18, 28, 18, 19)
    brand.add(handle)
    brand.add(String(34, 8, 'Cartify', fontName='Helvetica-Bold', fontSize=20, fillColor=pink))
    story = [brand,
             Paragraph('Demo Mode | no funds transferred' if order.payment_demo else 'Verified UPI payment receipt', styles['Heading2'])]
    story += [Paragraph(escape(line), styles['Normal']) for line in facts]
    SimpleDocTemplate(stream, pagesize=A4).build([*story, Spacer(1, 18), items])
    return stream.getvalue()
