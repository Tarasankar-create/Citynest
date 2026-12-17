from decimal import Decimal
import html

INVOICE_ELIGIBLE_ROLES = frozenset({
    "OWNER",
    "BUILDER",
    "BUILDER_AGENT",
    "AGENT",
    "SERVICE_PROVIDER",
})
EXCLUDED_INVOICE_ROLES = frozenset({"CITY_NEST_AGENT", "BUYER"})

PLAN_TYPE_LABELS = {
    "SUBSCRIPTION": "Subscription Plan",
    "POST_PLAN": "Post Plan",
    "SHOW_ON_TOP": "Show on Top",
    "VERIFIED_TAG": "Verified Tag",
}

SUBSCRIPTION_INVOICE_PURPOSES = frozenset({
    "SUBSCRIPTION",
    "LISTING_VERIFICATION",
    "BANNER_AD",
    "PROPERTY_BOOST",
    "SERVICE_BOOST",
    "SP_PROFILE_BOOST",
})


def is_invoice_eligible_user(user):
    """Return True for Admin or subscription-eligible roles (excludes CITY_NEST_AGENT and BUYER)."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    role = str(getattr(user, "role", "") or "").strip().upper()
    if role == "ADMIN" or getattr(user, "is_admin", False) or getattr(user, "is_superuser", False):
        return True
    if role in EXCLUDED_INVOICE_ROLES:
        return False
    return role in INVOICE_ELIGIBLE_ROLES


def resolve_txn_plan_type(txn):
    """Resolve the 4-type subscription category for a PaymentTransaction."""
    pt = (getattr(txn, "plan_type", "") or "").strip().upper()
    if pt in PLAN_TYPE_LABELS:
        return pt
    sub = getattr(txn, "subscription", None)
    if sub and getattr(sub, "plan", None) and getattr(sub.plan, "plan_type", None):
        sub_pt = str(sub.plan.plan_type).strip().upper()
        if sub_pt in PLAN_TYPE_LABELS:
            return sub_pt
    purpose = str(getattr(txn, "purpose", "") or "").strip().upper()
    ref_id = str(getattr(txn, "reference_id", "") or "").strip().upper()
    if purpose == "LISTING_VERIFICATION" or ref_id.startswith(("VERIF_", "VER_")):
        return "VERIFIED_TAG"
    if purpose in ("PROPERTY_BOOST", "SERVICE_BOOST", "SP_PROFILE_BOOST") or ref_id.startswith(("BOOST_", "SRV_BOOST_", "SP_PROFILE_BOOST_")):
        return "SHOW_ON_TOP"
    if purpose == "BANNER_AD" or ref_id.startswith(("PR-", "REQ")):
        return "POST_PLAN"
    if purpose == "SUBSCRIPTION":
        return "SUBSCRIPTION"
    return "SUBSCRIPTION"


def get_global_gst_percentage():
    """Return the Admin-configured platform default GST percentage."""
    try:
        from .models import PlatformGSTConfig
        pct = PlatformGSTConfig.objects.filter(pk=1).values_list("gst_percentage", flat=True).first()
        if pct is not None:
            return Decimal(str(pct))
    except Exception:
        pass
    return Decimal("0.00")


def resolve_effective_gst_percentage(plan=None, override_gst_percentage=None, explicit_gst_percentage=None):
    """
    Resolve effective GST percentage dynamically:
    1. explicit_gst_percentage (if provided)
    2. override_gst_percentage (if provided on listing/project/ad override)
    3. plan.gst_percentage (if > 0)
    4. Admin-configured PlatformGSTConfig.gst_percentage
    """
    if explicit_gst_percentage is not None and explicit_gst_percentage != "":
        return Decimal(str(explicit_gst_percentage))
    if override_gst_percentage is not None and override_gst_percentage != "":
        return Decimal(str(override_gst_percentage))
    global_gst = get_global_gst_percentage()
    if plan is not None:
        plan_gst = getattr(plan, "gst_percentage", None)
        if plan_gst is not None and Decimal(str(plan_gst)) > Decimal("0.00"):
            return Decimal(str(plan_gst))
    return global_gst


def get_seller_invoice_details():
    """Return dynamic seller metadata from PlatformGSTConfig (with safe fallback defaults)."""
    defaults = {
        "company_name": "CityNest Technologies Pvt. Ltd.",
        "gstin": "21AABCC1234F1Z5",
        "address": "DLF Cybercity, Patia, Bhubaneswar, Odisha 751024",
        "support_email": "support@citynest.com",
    }
    try:
        from .models import PlatformGSTConfig
        cfg = PlatformGSTConfig.objects.filter(pk=1).first()
        if cfg:
            return {
                "company_name": cfg.seller_company_name or defaults["company_name"],
                "gstin": cfg.seller_gstin or defaults["gstin"],
                "address": cfg.seller_address or defaults["address"],
                "support_email": cfg.seller_support_email or defaults["support_email"],
            }
    except Exception:
        pass
    return defaults


def resolve_txn_gst_rate(txn):
    """Resolve effective GST percentage for a PaymentTransaction."""
    pct = getattr(txn, "gst_percentage", None)
    if pct is not None and Decimal(str(pct)) > Decimal("0.00"):
        return float(Decimal(str(pct)))
    sub = getattr(txn, "subscription", None)
    if sub and getattr(sub, "gst_percentage", None):
        return float(sub.gst_percentage)
    amt = Decimal(str(getattr(txn, "amount", 0) or 0))
    gst = Decimal(str(getattr(txn, "gst_amount", 0) or 0))
    if amt > 0 and gst > 0:
        return round(float((gst / amt) * Decimal("100")), 2)
    return 0.0


def build_invoice_payload(txn):
    """Build standardized tax invoice dictionary for a PaymentTransaction."""
    plan_type = resolve_txn_plan_type(txn)
    gst_rate = resolve_txn_gst_rate(txn)
    inv_no = txn.invoice_number or f"DRAFT-{txn.transaction_id}"
    return {
        "invoice_number": inv_no,
        "transaction_id": txn.transaction_id,
        "date": txn.created_at,
        "plan_type": plan_type,
        "plan_type_label": PLAN_TYPE_LABELS.get(plan_type, plan_type.replace("_", " ").title()),
        "subscription_id": txn.subscription_id,
        "customer": {
            "user_id": txn.user.user_id,
            "name": txn.user.name or "Valued Customer",
            "role": getattr(txn.user, "role", "") or "",
            "email": txn.user.email or "—",
            "mobile": txn.user.mobile_number or "—",
        },
        "seller": get_seller_invoice_details(),
        "items": [
            {
                "description": txn.description or txn.get_purpose_display(),
                "purpose": txn.purpose,
                "plan_type": plan_type,
                "plan_type_label": PLAN_TYPE_LABELS.get(plan_type, "Subscription Plan"),
                "reference_id": txn.reference_id or "—",
                "quantity": 1,
                "unit_price": float(txn.amount),
                "amount": float(txn.amount),
            }
        ],
        "subtotal": float(txn.amount),
        "gst_rate": gst_rate,
        "gst_percentage": gst_rate,
        "gst_amount": float(txn.gst_amount),
        "total": float(txn.total_amount),
        "currency": txn.currency or "INR",
        "payment_status": txn.get_status_display(),
        "payment_method": txn.get_payment_method_display(),
        "gateway_payment_id": txn.gateway_payment_id or "—",
        "download_url": f"/api/payments/invoice/{txn.transaction_id}/download/",
    }


def render_invoice_html(inv):
    """Render a clean, printable HTML tax invoice."""
    esc = html.escape
    cust = inv["customer"]
    seller = inv["seller"]
    item = inv["items"][0]
    dt_str = inv["date"].strftime("%d %b %Y, %I:%M %p") if hasattr(inv["date"], "strftime") else str(inv["date"])
    cur = esc(str(inv["currency"]))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Tax Invoice {esc(inv['invoice_number'])}</title>
<style>
  body {{ font-family: Arial, Helvetica, sans-serif; color: #1f2937; margin: 32px; }}
  .box {{ max-width: 780px; margin: auto; border: 1px solid #e5e7eb; padding: 28px; border-radius: 8px; }}
  .header {{ display: flex; justify-content: space-between; border-bottom: 2px solid #111827; padding-bottom: 16px; margin-bottom: 20px; }}
  h1 {{ margin: 0; font-size: 22px; }}
  .meta {{ text-align: right; font-size: 13px; }}
  .grid {{ display: flex; justify-content: space-between; margin-bottom: 20px; font-size: 13px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 13px; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 10px; text-align: left; }}
  th {{ background: #f9fafb; }}
  .right {{ text-align: right; }}
  .totals {{ width: 320px; margin-left: auto; margin-top: 16px; }}
  .totals td {{ border: none; padding: 6px 8px; }}
  .totals .grand {{ font-weight: bold; font-size: 15px; border-top: 2px solid #111827; }}
  .footer {{ margin-top: 24px; font-size: 12px; color: #6b7280; border-top: 1px solid #e5e7eb; padding-top: 12px; }}
</style>
</head>
<body>
<div class="box">
  <div class="header">
    <div>
      <h1>TAX INVOICE</h1>
      <div>{esc(seller['company_name'])}</div>
      <div>GSTIN: {esc(seller['gstin'])}</div>
      <div>{esc(seller['address'])}</div>
    </div>
    <div class="meta">
      <div><strong>Invoice #:</strong> {esc(inv['invoice_number'])}</div>
      <div><strong>Transaction ID:</strong> {esc(inv['transaction_id'])}</div>
      <div><strong>Date:</strong> {esc(dt_str)}</div>
      <div><strong>Plan Category:</strong> {esc(inv['plan_type_label'])}</div>
    </div>
  </div>
  <div class="grid">
    <div>
      <strong>Billed To:</strong><br/>
      {esc(cust['name'])} ({esc(cust['user_id'])})<br/>
      Role: {esc(cust['role'])}<br/>
      Email: {esc(str(cust['email']))}<br/>
      Mobile: {esc(str(cust['mobile']))}
    </div>
    <div>
      <strong>Payment Details:</strong><br/>
      Status: {esc(inv['payment_status'])}<br/>
      Method: {esc(inv['payment_method'])}<br/>
      Gateway ID: {esc(str(inv['gateway_payment_id']))}
    </div>
  </div>
  <table>
    <thead>
      <tr>
        <th>Description</th>
        <th>Plan Type</th>
        <th>Reference</th>
        <th class="right">Base Amount ({cur})</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td>{esc(item['description'])}</td>
        <td>{esc(item['plan_type_label'])}</td>
        <td>{esc(str(item['reference_id']))}</td>
        <td class="right">{inv['subtotal']:.2f}</td>
      </tr>
    </tbody>
  </table>
  <table class="totals">
    <tr><td>Subtotal (Base Price):</td><td class="right">{cur} {inv['subtotal']:.2f}</td></tr>
    <tr><td>GST ({inv['gst_rate']:.2f}%):</td><td class="right">{cur} {inv['gst_amount']:.2f}</td></tr>
    <tr class="grand"><td>Total Paid:</td><td class="right">{cur} {inv['total']:.2f}</td></tr>
  </table>
  <div class="footer">
    This is a computer-generated tax invoice from {esc(seller['company_name'])}. Support: {esc(seller['support_email'])}
  </div>
</div>
</body>
</html>"""


def _pdf_escape(text):
    clean = str(text).replace("₹", "Rs.")
    return clean.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_invoice_pdf(inv):
    """Generate a valid single-page PDF 1.4 tax invoice with zero external dependencies."""
    import textwrap
    cust = inv["customer"]
    seller = inv["seller"]
    item = inv["items"][0]
    dt_str = inv["date"].strftime("%d %b %Y %H:%M") if hasattr(inv["date"], "strftime") else str(inv["date"])
    cur = inv["currency"]

    desc_lines = textwrap.wrap(str(item["description"] or "Subscription"), width=68)[:2]
    y_after_desc = 571 - (15 * max(1, len(desc_lines)))

    lines = [
        ("F2", 16, 50, 770, "TAX INVOICE - CITYNEST"),
        ("F1", 10, 50, 750, f"{seller['company_name']} | GSTIN: {seller['gstin']}"),
        ("F1", 9, 50, 736, seller["address"]),
        ("F2", 10, 50, 706, f"Invoice Number: {inv['invoice_number']}"),
        ("F1", 10, 50, 691, f"Transaction ID: {inv['transaction_id']}   Date: {dt_str}"),
        ("F1", 10, 50, 676, f"Plan Category: {inv['plan_type_label']}"),
        ("F2", 11, 50, 646, "Billed To:"),
        ("F1", 10, 50, 631, f"Name: {cust['name']} ({cust['user_id']}) | Role: {cust['role']}"),
        ("F1", 10, 50, 616, f"Email: {cust['email']} | Mobile: {cust['mobile']}"),
        ("F2", 11, 50, 586, "Itemized Summary:"),
    ]
    for i, dl in enumerate(desc_lines):
        prefix = "Description: " if i == 0 else "             "
        lines.append(("F1", 10, 50, 571 - (i * 15), f"{prefix}{dl}"))
    lines.extend([
        ("F1", 10, 50, y_after_desc, f"Reference: {item['reference_id']}"),
        ("F1", 10, 50, y_after_desc - 30, f"Base Amount: {cur} {inv['subtotal']:.2f}"),
        ("F1", 10, 50, y_after_desc - 45, f"GST ({inv['gst_rate']:.2f}%): {cur} {inv['gst_amount']:.2f}"),
        ("F2", 12, 50, y_after_desc - 65, f"Total Amount: {cur} {inv['total']:.2f}"),
        ("F1", 10, 50, y_after_desc - 95, f"Payment Status: {inv['payment_status']} | Method: {inv['payment_method']}"),
        ("F1", 10, 50, y_after_desc - 110, f"Gateway Payment ID: {inv['gateway_payment_id']}"),
        ("F1", 9, 50, y_after_desc - 150, f"Computer-generated tax invoice. Support: {seller['support_email']}"),
    ])

    stream_cmds = []
    for font, size, x, y, txt in lines:
        safe = _pdf_escape(txt.encode("latin-1", "replace").decode("latin-1"))
        stream_cmds.append(f"BT /{font} {size} Tf {x} {y} Td ({safe}) Tj ET")
    stream_bytes = "\n".join(stream_cmds).encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        f"6 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1")
        + stream_bytes
        + b"\nendstream\nendobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(pdf)


def _xlsx_col_letter(col_idx):
    """Convert 1-based column index to Excel column letters (e.g. 1 -> A, 27 -> AA)."""
    letters = []
    while col_idx > 0:
        col_idx, rem = divmod(col_idx - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))


def _xlsx_clean_text(value):
    """Strip XML 1.0 invalid control characters and XML-escape text."""
    text = "" if value is None else str(value)
    cleaned = "".join(
        ch for ch in text
        if ch in ("\t", "\n", "\r") or (0x20 <= ord(ch) <= 0xD7FF) or (0xE000 <= ord(ch) <= 0xFFFD)
    )
    return html.escape(cleaned, quote=False)


def _build_xlsx_sheet_xml(rows, col_widths, merges=None):
    """Build OOXML worksheet XML from row tuples (value, style_idx, is_number) and optional merge ranges."""
    cols_xml = "".join(
        f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(col_widths, start=1)
    )
    row_chunks = []
    for r_idx, row in enumerate(rows, start=1):
        cell_chunks = []
        for c_idx, cell in enumerate(row, start=1):
            val, style_idx, is_num = cell
            ref = f"{_xlsx_col_letter(c_idx)}{r_idx}"
            if val is None or val == "":
                cell_chunks.append(f'<c r="{ref}" s="{style_idx}"/>')
            elif is_num:
                cell_chunks.append(f'<c r="{ref}" s="{style_idx}" t="n"><v>{val}</v></c>')
            else:
                cell_chunks.append(
                    f'<c r="{ref}" s="{style_idx}" t="inlineStr"><is><t xml:space="preserve">{_xlsx_clean_text(val)}</t></is></c>'
                )
        row_chunks.append(f'<row r="{r_idx}">{"".join(cell_chunks)}</row>')

    merge_xml = ""
    if merges:
        merge_tags = "".join(f'<mergeCell ref="{m}"/>' for m in merges)
        merge_xml = f'<mergeCells count="{len(merges)}">{merge_tags}</mergeCells>'

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<cols>{cols_xml}</cols>"
        f'<sheetData>{"".join(row_chunks)}</sheetData>'
        f"{merge_xml}"
        "</worksheet>"
    ).encode("utf-8")


def _build_plan_summary_rows(title, summary):
    """Build Plan Summary worksheet rows across all 4 subscription plan types."""
    summary_headers = ["Plan Type", "Plan Category", "Invoice Count", "Base Amount", "GST Amount", "Total Amount"]
    rows = [
        [(title, 1, False)],
        [],
        [(h, 2, False) for h in summary_headers],
    ]
    grand_count = 0
    grand_base = 0.0
    grand_gst = 0.0
    grand_total = 0.0
    for pt in ("SUBSCRIPTION", "POST_PLAN", "SHOW_ON_TOP", "VERIFIED_TAG"):
        entry = summary.get(pt, {})
        cnt = int(entry.get("count", 0))
        b_amt = float(entry.get("base_amount", 0.0))
        g_amt = float(entry.get("gst_amount", 0.0))
        t_amt = float(entry.get("total_amount", 0.0))
        grand_count += cnt
        grand_base += b_amt
        grand_gst += g_amt
        grand_total += t_amt
        rows.append([
            (pt, 0, False),
            (entry.get("label", PLAN_TYPE_LABELS[pt]), 0, False),
            (str(cnt), 0, True),
            (f"{b_amt:.2f}", 3, True),
            (f"{g_amt:.2f}", 3, True),
            (f"{t_amt:.2f}", 3, True),
        ])
    rows.append([
        ("GRAND TOTAL", 8, False),
        ("", 8, False),
        (str(grand_count), 8, True),
        (f"{grand_base:.2f}", 9, True),
        (f"{grand_gst:.2f}", 9, True),
        (f"{grand_total:.2f}", 9, True),
    ])
    return rows


def _build_xlsx_workbook(sheets):
    """
    Build a multi-sheet .xlsx workbook in memory.
    `sheets` is a list of (sheet_name, rows, col_widths) or (sheet_name, rows, col_widths, merges) tuples.
    """
    import io
    import zipfile

    sheet_overrides = []
    wb_rels = []
    wb_sheets = []
    sheet_xml_files = {}

    for idx, sheet_spec in enumerate(sheets, start=1):
        if len(sheet_spec) == 4:
            sheet_name, rows, col_widths, merges = sheet_spec
        else:
            sheet_name, rows, col_widths = sheet_spec
            merges = None
        sheet_xml_files[f"xl/worksheets/sheet{idx}.xml"] = _build_xlsx_sheet_xml(rows, col_widths, merges=merges)
        sheet_overrides.append(
            f'<Override PartName="/xl/worksheets/sheet{idx}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
        wb_rels.append(
            f'<Relationship Id="rId{idx}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{idx}.xml"/>'
        )
        safe_name = _xlsx_clean_text(sheet_name)[:31]
        wb_sheets.append(f'<sheet name="{safe_name}" sheetId="{idx}" r:id="rId{idx}"/>')

    styles_rid = f"rId{len(sheets) + 1}"
    wb_rels.append(
        f'<Relationship Id="{styles_rid}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-officedocument.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        f'{"".join(sheet_overrides)}'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        "</Types>"
    ).encode("utf-8")

    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    ).encode("utf-8")

    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{"".join(wb_rels)}'
        "</Relationships>"
    ).encode("utf-8")

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{"".join(wb_sheets)}</sheets>'
        "</workbook>"
    ).encode("utf-8")

    # Styles:
    # 0=normal, 1=bold, 2=header(bold+gray), 3=num 0.00, 4=bold num 0.00,
    # 5=user banner(bold+soft blue), 6=subtotal(bold+soft slate), 7=subtotal num,
    # 8=grand total(bold+soft green), 9=grand total num
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font>'
        "</fonts>"
        '<fills count="6">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFE2E8F0"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFDBEAFE"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFF1F5F9"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFECFDF5"/></patternFill></fill>'
        "</fills>"
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="10">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
        '<xf numFmtId="2" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
        '<xf numFmtId="2" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyNumberFormat="1"/>'
        '<xf numFmtId="0" fontId="1" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
        '<xf numFmtId="0" fontId="1" fillId="4" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
        '<xf numFmtId="2" fontId="1" fillId="4" borderId="0" xfId="0" applyFont="1" applyFill="1" applyNumberFormat="1"/>'
        '<xf numFmtId="0" fontId="1" fillId="5" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
        '<xf numFmtId="2" fontId="1" fillId="5" borderId="0" xfId="0" applyFont="1" applyFill="1" applyNumberFormat="1"/>'
        "</cellXfs>"
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    ).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", root_rels_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        for path, xml_bytes in sheet_xml_files.items():
            zf.writestr(path, xml_bytes)
    return buf.getvalue()


_INVOICE_EXCEL_HEADERS = [
    "Invoice Number",
    "Transaction ID",
    "Date",
    "Subscription Type",
    "Plan Type Code",
    "Plan Name",
    "Billing Cycle",
    "Validity (Start -> Expiry)",
    "Subscription Status",
    "Reference ID",
    "Base Amount",
    "GST %",
    "GST Amount",
    "Total Paid",
    "Currency",
    "Payment Method",
    "Payment Status",
    "Gateway Order ID",
    "Gateway Payment ID",
    "Refunded",
    "Refund Amount",
    "Refund Reason",
    "Invoice PDF URL",
]
_INVOICE_EXCEL_WIDTHS = [
    18, 18, 20, 18, 15, 26, 14, 24, 16, 22,
    14, 10, 14, 14, 10, 22, 16, 22, 22, 10, 14, 26, 48,
]


def _extract_txn_excel_meta(txn, inv, base_url=None):
    """Extract subscription plan/validity, refund, and absolute PDF URL details for Excel rows."""
    sub = getattr(txn, "subscription", None)
    plan = getattr(sub, "plan", None) if sub else None
    item = inv["items"][0]

    plan_name = getattr(plan, "name", None) or item["description"] or inv["plan_type_label"]
    if plan and hasattr(plan, "get_billing_cycle_display"):
        billing_cycle = plan.get_billing_cycle_display()
    else:
        billing_cycle = "One-Time"

    if sub:
        start_txt = sub.started_at.strftime("%Y-%m-%d") if getattr(sub, "started_at", None) else "—"
        exp_txt = sub.expires_at.strftime("%Y-%m-%d") if getattr(sub, "expires_at", None) else "Lifetime"
        validity = f"{start_txt} -> {exp_txt}"
        sub_status = sub.get_status_display() if hasattr(sub, "get_status_display") else str(sub.status)
    else:
        validity = "—"
        sub_status = "—"

    is_refunded = bool(getattr(txn, "is_refunded", False))
    refund_amt = Decimal(str(getattr(txn, "refund_amount", 0) or 0))
    refund_reason = (getattr(txn, "refund_reason", "") or "").strip() or "—"
    gw_order_id = (getattr(txn, "gateway_order_id", "") or "").strip() or "—"
    pdf_url = f"{base_url.rstrip('/')}{inv['download_url']}" if base_url else inv["download_url"]

    return {
        "plan_name": plan_name,
        "billing_cycle": billing_cycle,
        "validity": validity,
        "sub_status": sub_status,
        "gw_order_id": gw_order_id,
        "is_refunded": "Yes" if is_refunded else "No",
        "refund_amount": f"{refund_amt:.2f}",
        "refund_reason": refund_reason,
        "pdf_url": pdf_url,
    }


def _build_invoice_excel_row(txn, inv, base_url=None):
    """Build one itemized invoice row matching _INVOICE_EXCEL_HEADERS."""
    item = inv["items"][0]
    meta = _extract_txn_excel_meta(txn, inv, base_url=base_url)
    dt_str = inv["date"].strftime("%Y-%m-%d %H:%M:%S") if hasattr(inv["date"], "strftime") else str(inv["date"])
    base_val = Decimal(str(inv["subtotal"]))
    gst_val = Decimal(str(inv["gst_amount"]))
    tot_val = Decimal(str(inv["total"]))
    row = [
        (inv["invoice_number"], 0, False),
        (inv["transaction_id"], 0, False),
        (dt_str, 0, False),
        (inv["plan_type_label"], 0, False),
        (inv["plan_type"], 0, False),
        (meta["plan_name"], 0, False),
        (meta["billing_cycle"], 0, False),
        (meta["validity"], 0, False),
        (meta["sub_status"], 0, False),
        (item["reference_id"], 0, False),
        (f"{base_val:.2f}", 3, True),
        (f"{inv['gst_rate']:.2f}", 3, True),
        (f"{gst_val:.2f}", 3, True),
        (f"{tot_val:.2f}", 3, True),
        (inv["currency"], 0, False),
        (inv["payment_method"], 0, False),
        (inv["payment_status"], 0, False),
        (meta["gw_order_id"], 0, False),
        (inv["gateway_payment_id"], 0, False),
        (meta["is_refunded"], 0, False),
        (meta["refund_amount"], 3, True),
        (meta["refund_reason"], 0, False),
        (meta["pdf_url"], 0, False),
    ]
    return row, base_val, gst_val, tot_val


def render_user_invoices_xlsx(target_user, transactions, summary, base_url=None):
    """Generate a two-sheet .xlsx workbook of all subscription invoices for a specific user."""
    seller = get_seller_invoice_details()
    user_name = getattr(target_user, "name", "") or "User"
    user_code = getattr(target_user, "user_id", "") or str(getattr(target_user, "pk", ""))
    user_role = getattr(target_user, "role", "") or ""
    user_email = getattr(target_user, "email", "") or "—"
    user_mobile = getattr(target_user, "mobile_number", "") or "—"

    last_col = _xlsx_col_letter(len(_INVOICE_EXCEL_HEADERS))
    sheet1_rows = [
        [(f"{seller['company_name']} - USER SUBSCRIPTION TAX INVOICES", 1, False)],
        [(f"GSTIN: {seller['gstin']} | Address: {seller['address']} | Support: {seller['support_email']}", 0, False)],
        [(f"User: {user_name} ({user_code}) | Role: {user_role} | Email: {user_email} | Mobile: {user_mobile}", 5, False)],
        [],
        [(h, 2, False) for h in _INVOICE_EXCEL_HEADERS],
    ]
    merges = [f"A1:{last_col}1", f"A2:{last_col}2", f"A3:{last_col}3"]

    total_base = Decimal("0.00")
    total_gst = Decimal("0.00")
    total_paid = Decimal("0.00")

    for txn in transactions:
        inv = build_invoice_payload(txn)
        row, base_val, gst_val, tot_val = _build_invoice_excel_row(txn, inv, base_url=base_url)
        total_base += base_val
        total_gst += gst_val
        total_paid += tot_val
        sheet1_rows.append(row)

    totals_row = [("", 8, False)] * len(_INVOICE_EXCEL_HEADERS)
    totals_row[0] = (f"TOTAL ({len(transactions)} Invoices)", 8, False)
    totals_row[10] = (f"{total_base:.2f}", 9, True)
    totals_row[12] = (f"{total_gst:.2f}", 9, True)
    totals_row[13] = (f"{total_paid:.2f}", 9, True)
    sheet1_rows.append(totals_row)
    merges.append(f"A{len(sheet1_rows)}:J{len(sheet1_rows)}")

    sheet2_rows = _build_plan_summary_rows(f"Subscription Invoice Summary - {user_name} ({user_code})", summary)

    return _build_xlsx_workbook([
        ("Subscription Invoices", sheet1_rows, _INVOICE_EXCEL_WIDTHS, merges),
        ("Plan Summary", sheet2_rows, [18, 22, 15, 16, 16, 16]),
    ])


def render_admin_invoices_xlsx(transactions, summary=None, date_from=None, date_to=None, base_url=None):
    """
    Generate a single-sheet .xlsx workbook (`User-Wise Invoices`) for Admin date-range download:
      continuous per-user sections (1. User -> taken types & invoice details -> Subtotal, 2. User -> ..., GRAND TOTAL).
    """
    from django.utils import timezone as dj_tz

    seller = get_seller_invoice_details()
    range_label = f"{date_from or 'Start'} to {date_to or 'Present'}"
    generated_at = dj_tz.localtime(dj_tz.now()).strftime("%Y-%m-%d %H:%M")

    # Group transactions by user while preserving order
    user_groups = []
    group_by_uid = {}
    for txn in transactions:
        inv = build_invoice_payload(txn)
        cust = inv["customer"]
        uid = cust["user_id"]
        if uid not in group_by_uid:
            grp = {
                "customer": cust,
                "items": [],
                "counts": {"SUBSCRIPTION": 0, "POST_PLAN": 0, "SHOW_ON_TOP": 0, "VERIFIED_TAG": 0},
                "base_amount": Decimal("0.00"),
                "gst_amount": Decimal("0.00"),
                "total_amount": Decimal("0.00"),
            }
            group_by_uid[uid] = grp
            user_groups.append(grp)
        grp = group_by_uid[uid]
        row, base_val, gst_val, tot_val = _build_invoice_excel_row(txn, inv, base_url=base_url)
        grp["items"].append(row)
        pt = inv["plan_type"]
        if pt in grp["counts"]:
            grp["counts"][pt] += 1
        grp["base_amount"] += base_val
        grp["gst_amount"] += gst_val
        grp["total_amount"] += tot_val

    last_col = _xlsx_col_letter(len(_INVOICE_EXCEL_HEADERS))
    sheet1_rows = [
        [(f"{seller['company_name']} - SUBSCRIPTION TAX INVOICES (BY USER)", 1, False)],
        [(f"GSTIN: {seller['gstin']} | Address: {seller['address']} | Support: {seller['support_email']}", 0, False)],
        [(f"Date Range: {range_label} | Total Users: {len(user_groups)} | Total Invoices: {len(transactions)} | Generated: {generated_at}", 0, False)],
        [],
    ]
    merges = [f"A1:{last_col}1", f"A2:{last_col}2", f"A3:{last_col}3"]

    grand_base = Decimal("0.00")
    grand_gst = Decimal("0.00")
    grand_paid = Decimal("0.00")

    if not user_groups:
        sheet1_rows.append([("No subscription invoices found in the selected date range.", 0, False)])
        merges.append(f"A{len(sheet1_rows)}:{last_col}{len(sheet1_rows)}")
    else:
        for idx, grp in enumerate(user_groups, start=1):
            cust = grp["customer"]
            ordered_labels = [
                PLAN_TYPE_LABELS[pt]
                for pt in ("SUBSCRIPTION", "POST_PLAN", "SHOW_ON_TOP", "VERIFIED_TAG")
                if grp["counts"].get(pt, 0) > 0
            ]
            banner_txt = (
                f"{idx}. {cust['name']} ({cust['user_id']})   |   "
                f"Role: {cust['role']}   |   Email: {cust['email']}   |   Mobile: {cust['mobile']}   |   "
                f"Taken Subscription Types: {', '.join(ordered_labels)}"
            )
            banner_row = [("", 5, False)] * len(_INVOICE_EXCEL_HEADERS)
            banner_row[0] = (banner_txt, 5, False)
            sheet1_rows.append(banner_row)
            merges.append(f"A{len(sheet1_rows)}:{last_col}{len(sheet1_rows)}")

            # Table column headers for this user's invoices
            sheet1_rows.append([(h, 2, False) for h in _INVOICE_EXCEL_HEADERS])

            for inv_row in grp["items"]:
                sheet1_rows.append(inv_row)

            # User Subtotal row
            sub_cnt = len(grp["items"])
            inv_word = "Invoice" if sub_cnt == 1 else "Invoices"
            sub_row = [("", 6, False)] * len(_INVOICE_EXCEL_HEADERS)
            sub_row[0] = (f"Subtotal for {cust['name']} ({sub_cnt} {inv_word})", 6, False)
            sub_row[10] = (f"{grp['base_amount']:.2f}", 7, True)
            sub_row[12] = (f"{grp['gst_amount']:.2f}", 7, True)
            sub_row[13] = (f"{grp['total_amount']:.2f}", 7, True)
            sheet1_rows.append(sub_row)
            merges.append(f"A{len(sheet1_rows)}:J{len(sheet1_rows)}")

            # Blank separator row between users
            sheet1_rows.append([])

            grand_base += grp["base_amount"]
            grand_gst += grp["gst_amount"]
            grand_paid += grp["total_amount"]

    grand_row = [("", 8, False)] * len(_INVOICE_EXCEL_HEADERS)
    grand_row[0] = (f"GRAND TOTAL ({len(user_groups)} Users | {len(transactions)} Invoices)", 8, False)
    grand_row[10] = (f"{grand_base:.2f}", 9, True)
    grand_row[12] = (f"{grand_gst:.2f}", 9, True)
    grand_row[13] = (f"{grand_paid:.2f}", 9, True)
    sheet1_rows.append(grand_row)
    merges.append(f"A{len(sheet1_rows)}:J{len(sheet1_rows)}")

    return _build_xlsx_workbook([
        ("User-Wise Invoices", sheet1_rows, _INVOICE_EXCEL_WIDTHS, merges),
    ])
