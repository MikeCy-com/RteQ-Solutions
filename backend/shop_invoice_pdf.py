"""Private, read-only rendering of an already issued Shop invoice snapshot."""
import io
import re
from xml.sax.saxutils import escape

from fastapi import Response
from core import fail

ISSUED_STATES = ('issued', 'paid', 'partially_paid', 'overdue')


def _money(minor, currency):
    if type(minor) is not int or minor < 0:
        fail(409, 'INVOICE_DOCUMENT_INVALID', 'The issued invoice totals require review.')
    return f'{minor // 100:,}.{minor % 100:02d} {currency}'


def render_shop_invoice(row, language='en', *, credit=False):
    if credit:
        if row.get('status')!='issued' or not row.get('shop_refund_id') or not row.get('invoice_no') or not row.get('credit_note_no'):
            fail(404,'CREDIT_NOTE_NOT_FOUND','Issued Shop credit note not found.')
        original_invoice=row['invoice_no']
        row={**row,'invoice_no':row['credit_note_no']}
    else:
        original_invoice=None
    # No templates, paths, URLs, markup or remote images from customer input.
    if (row.get('status') not in ISSUED_STATES or not row.get('shop_order_id')
            or row.get('tax_status') != 'approved' or not row.get('issued_at')
            or not re.fullmatch(r'[A-Z0-9]{1,12}-[0-9]{4}-[0-9]{1,20}', str(row.get('invoice_no', '')))):
        fail(404, 'INVOICE_DOCUMENT_NOT_FOUND', 'Issued invoice document not found.')
    buyer, issuer = row.get('billing_snapshot'), row.get('issuer_snapshot')
    if not isinstance(buyer, dict) or not isinstance(issuer, dict):
        fail(409, 'INVOICE_DOCUMENT_INVALID', 'The issued invoice details require review.')
    currency = row.get('currency')
    if not isinstance(currency, str) or not re.fullmatch(r'[A-Z]{3}', currency):
        fail(409, 'INVOICE_DOCUMENT_INVALID', 'The issued invoice currency requires review.')
    lines = row.get('lines')
    if not isinstance(lines, list) or not 1 <= len(lines) <= 100:
        fail(409, 'INVOICE_DOCUMENT_INVALID', 'The issued invoice lines require review.')
    for line in lines:
        if (not isinstance(line, dict) or any(type(line.get(k)) is not int or line[k] < 0
            for k in ('quantity', 'unit_price_minor', 'discount_minor', 'subtotal_minor', 'tax_minor', 'total_minor'))
            or line['quantity'] < 1
            or line['quantity'] * line['unit_price_minor'] - line['discount_minor'] != line['subtotal_minor']
            or line['subtotal_minor'] + line['tax_minor'] != line['total_minor']):
            fail(409, 'INVOICE_DOCUMENT_INVALID', 'The issued invoice lines require review.')
    for field in ('subtotal_minor', 'tax_minor', 'total_minor'):
        target = 'amount_total_minor' if field == 'total_minor' else field
        if sum(line[field] for line in lines) != row.get(target):
            fail(409, 'INVOICE_DOCUMENT_INVALID', 'The issued invoice totals require review.')

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    # DejaVu Sans is installed in the container and CI for Greek/Latin glyphs.
    if 'RteqInvoiceSans' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('RteqInvoiceSans', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
    el = language == 'el'
    def tr(en, greek):
        return greek if el else en
    ink = colors.HexColor('#172334')
    base = ParagraphStyle('invoice', fontName='RteqInvoiceSans', fontSize=9, leading=13, textColor=ink)
    small = ParagraphStyle('invoice-small', parent=base, fontSize=8, leading=11)
    header = ParagraphStyle('invoice-header', parent=base, fontSize=21, leading=27)
    white = ParagraphStyle('invoice-table-header', parent=small, textColor=colors.white)
    def p(value, style=base):
        return Paragraph(escape(str(value if value is not None else '')), style)
    def party(title, snapshot):
        return [p(title, small)] + [p(snapshot.get(k), base) for k in
            ('legal_name', 'address', 'city', 'postal_code', 'country_code') if snapshot.get(k)] + (
            [p(tr('VAT number: ', 'Αρ. ΦΠΑ: ') + str(snapshot['vat_number']))] if snapshot.get('vat_number') else [])
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36,
        bottomMargin=42, title=('Credit note ' if credit else 'Invoice ') + row['invoice_no'], author='RTEQ Solutions')
    story = [p(tr('CREDIT NOTE','ΠΙΣΤΩΤΙΚΟ ΣΗΜΕΙΩΜΑ') if credit else tr('INVOICE', 'ΤΙΜΟΛΟΓΙΟ'), header),
        p(row['invoice_no']), p(tr('Issued: ', 'Έκδοση: ') + str(row['issued_at'])[:10]), Spacer(1, 16)]
    if credit:
        story.extend([p(tr('Original invoice: ','Αρχικό τιμολόγιο: ')+original_invoice),Spacer(1,8)])
    parties = Table([[party(tr('SUPPLIER', 'ΠΡΟΜΗΘΕΥΤΗΣ'), issuer), party(tr('BILL TO', 'ΠΕΛΑΤΗΣ'), buyer)]],
        colWidths=[255, 255], hAlign='LEFT')
    parties.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0), ('RIGHTPADDING', (0,0), (-1,-1), 12)]))
    story.extend([parties, Spacer(1, 17)])
    data = [[p(v, white) for v in (tr('Description / tax treatment', 'Περιγραφή / ΦΠΑ'), tr('Qty', 'Ποσ.'),
        tr('Unit', 'Τιμή'), tr('Discount', 'Έκπτ.'), tr('Net', 'Καθαρό'), tr('Tax', 'ΦΠΑ'), tr('Total', 'Σύνολο'))]]
    for line in lines:
        data.append([p(line.get('description'), small), p(line['quantity'], small),
            *[p(_money(line[k], currency), small) for k in
              ('unit_price_minor', 'discount_minor', 'subtotal_minor', 'tax_minor', 'total_minor')]])
        # Tax treatment is stored from approved review, not inferred from amount.
        data[-1][0] = [data[-1][0], p(line.get('tax_treatment'), small)]
    table = Table(data, colWidths=[145, 25, 67, 67, 67, 67, 72], repeatRows=1, hAlign='LEFT')
    table.setStyle(TableStyle([('BACKGROUND', (0,0), (-1,0), ink),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#F2F5F8')]),
        ('VALIGN', (0,0), (-1,-1), 'TOP'), ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('TOPPADDING', (0,0), (-1,-1), 8)]))
    story.extend([table, Spacer(1, 16)])
    totals = [[p(tr('Net subtotal', 'Καθαρή αξία')), p(_money(row['subtotal_minor'], currency))],
        [p(tr('Tax', 'ΦΠΑ')), p(_money(row['tax_minor'], currency))],
        [p(tr('Credit total','Σύνολο πιστωτικού') if credit else tr('Invoice total', 'Σύνολο τιμολογίου')), p(_money(row['amount_total_minor'], currency))]]
    summary = Table(totals, colWidths=[154, 110], hAlign='RIGHT')
    summary.setStyle(TableStyle([('BACKGROUND', (0,2), (-1,2), colors.HexColor('#E4EAF0')),
        ('VALIGN', (0,0), (-1,-1), 'TOP')]))
    story.append(summary)
    def footer(canvas, document):
        canvas.setFont('RteqInvoiceSans', 8)
        canvas.setFillColor(ink)
        canvas.drawRightString(A4[0]-36, 22, f'{row["invoice_no"]}  |  {document.page}')
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def invoice_pdf_response(row, language='en'):
    content = render_shop_invoice(row, language)
    return Response(content, media_type='application/pdf', headers={
        'Content-Disposition': 'attachment; filename="' + row['invoice_no'] + '.pdf"',
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


def credit_note_pdf_response(row, language='en'):
    pdf=render_shop_invoice(row,language,credit=True)
    return Response(pdf,media_type='application/pdf',headers={
        'Content-Disposition': 'attachment; filename="'+row['credit_note_no']+'.pdf"',
        'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})
