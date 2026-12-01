import csv
import hashlib
import json
from datetime import date, datetime
from io import BytesIO, StringIO
from unittest.mock import patch

import openpyxl
from odoo.tests import HttpCase, TransactionCase, tagged

from ..tools import fmt
from ..tools.meta import DocMeta
from ..tools.pdf import build_table_pdf, stamp_existing_pdf


def _meta(**kw):
    base = dict(
        ref="BPR-261010-K7M2QX", title="Payslip", company="Acme Pvt Ltd",
        user="Asha HR", printed_at=datetime(2026, 10, 10, 16, 52, 7), tz_label="IST",
        subject="Ravi Kumar Sep-2026", file_name="x.pdf", records=1)
    base.update(kw)
    return DocMeta(**base)


def _pdf_text(pdf_bytes):
    from odoo.tools.pdf import PdfReader
    reader = PdfReader(BytesIO(pdf_bytes))
    return "\n".join(p.extract_text() for p in reader.pages), len(reader.pages)


class TestFormatting(TransactionCase):

    def test_inr_grouping(self):
        self.assertEqual(fmt.inr(1234567.5), "12,34,567.50")
        self.assertEqual(fmt.inr(999), "999.00")
        self.assertEqual(fmt.inr(100000), "1,00,000.00")
        self.assertEqual(fmt.inr(-23456.1), "-23,456.10")
        self.assertEqual(fmt.inr(12345678, 0), "1,23,45,678")
        self.assertEqual(fmt.inr(None), "")

    def test_file_name_is_safe_and_keeps_ref(self):
        when = datetime(2026, 10, 10, 16, 52)
        name = fmt.file_name(["Acme Pvt. Ltd", "Payslip", "Ravi Kumar / Sep-2026"],
                             "BPR-261010-K7M2QX", "pdf", when)
        self.assertEqual(
            name, "Acme_Pvt._Ltd_Payslip_Ravi_Kumar_Sep-2026_2026-10-10_1652_BPR-261010-K7M2QX.pdf")
        self.assertNotIn(" ", name)
        self.assertNotIn("/", name)

    def test_long_names_are_trimmed_but_date_time_ref_survive(self):
        when = datetime(2026, 10, 10, 9, 5)
        name = fmt.file_name(["C" * 80, "T" * 80, "S" * 80], "BPR-261010-K7M2QX", "xlsx", when)
        self.assertLessEqual(len(name), 150)
        self.assertTrue(name.endswith("_2026-10-10_0905_BPR-261010-K7M2QX.xlsx"))

    def test_local_now_defaults_to_ist(self):
        aware, label = fmt.local_now(None, datetime(2026, 10, 10, 0, 0, 0))
        self.assertEqual(label, "IST")
        self.assertEqual((aware.hour, aware.minute), (5, 30))
        aware, label = fmt.local_now("Not/AZone", datetime(2026, 10, 10, 0, 0, 0))
        self.assertEqual(label, "IST")


@tagged("post_install", "-at_install")
class TestRegister(TransactionCase):
    # post_install: creating a res.company must run with every module's
    # company columns (e.g. bpro_recruitment's NOT NULL SLA) loaded.


    def test_issue_logs_and_seal_stores_hash(self):
        log, meta = self.env["bpro.report.log"].issue(
            "Payslip", "pdf", "document", subject="Ravi", records=1,
            res_model="hr.payslip", res_ids=[1, 2])
        self.assertRegex(meta.ref, fmt.REF_RE)
        self.assertEqual(log.ref, meta.ref)
        self.assertEqual(log.file_name, meta.file_name)
        self.assertIn(meta.ref, meta.file_name)
        self.assertEqual(log.res_ids, "1,2")
        log.seal(b"abc")
        self.assertEqual(log.sha256, hashlib.sha256(b"abc").hexdigest())

    def test_references_are_unique(self):
        Log = self.env["bpro.report.log"]
        refs = {Log.issue("T", "pdf", "document")[1].ref for _ in range(40)}
        self.assertEqual(len(refs), 40)

    def test_register_is_read_only_for_hr_admins(self):
        hr = self.env["res.users"].create({
            "name": "Reg HR", "login": "reg-hr@test.example", "email": "reg-hr@test.example",
            "groups_id": [(6, 0, [self.env.ref("bpro_base.group_client_hr").id,
                                  self.env.ref("base.group_user").id])]})
        log, _meta_ = self.env["bpro.report.log"].issue("T", "pdf", "document")
        self.assertTrue(log.with_user(hr).ref)
        from odoo.exceptions import AccessError
        with self.assertRaises(AccessError):
            log.with_user(hr).write({"title": "tampered"})
        with self.assertRaises(AccessError):
            log.with_user(hr).unlink()
        with self.assertRaises(AccessError):
            self.env["bpro.report.log"].with_user(hr).create({
                "ref": "BPR-000000-AAAAAA", "title": "x", "fmt": "pdf", "kind": "document"})

    def test_register_is_company_walled(self):
        other = self.env["res.company"].create({"name": "Other Co"})
        log, _m = self.env["bpro.report.log"].with_company(other).issue("T", "pdf", "document")
        hr = self.env["res.users"].create({
            "name": "Wall HR", "login": "wall-hr@test.example", "email": "wall-hr@test.example",
            "groups_id": [(6, 0, [self.env.ref("bpro_base.group_client_hr").id,
                                  self.env.ref("base.group_user").id])]})
        self.assertFalse(
            self.env["bpro.report.log"].with_user(hr).search([("id", "=", log.id)]))


class TestPdfStamp(TransactionCase):

    def _two_page_pdf(self):
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.pdfgen import canvas
        buf = BytesIO()
        c = canvas.Canvas(buf, pagesize=A4)
        c.drawString(100, 700, "Page one body")
        c.showPage()
        c.setPageSize(landscape(A4))
        c.drawString(100, 400, "Page two body")
        c.showPage()
        c.save()
        return buf.getvalue()

    def test_stamp_every_page_and_properties(self):
        meta = _meta()
        out = stamp_existing_pdf(self._two_page_pdf(), meta)
        text, pages = _pdf_text(out)
        self.assertEqual(pages, 2)
        self.assertIn("Page one body", text)
        self.assertIn("Page two body", text)
        self.assertEqual(text.count(meta.ref), 2)  # once per page
        self.assertIn("Page 1 of 2", text)
        self.assertIn("Page 2 of 2", text)
        self.assertIn("10-Oct-2026 16:52:07 IST", text)
        self.assertIn("Asha HR", text)
        from odoo.tools.pdf import PdfReader
        info = PdfReader(BytesIO(out)).metadata
        self.assertIn(meta.ref, info["/Subject"])
        self.assertEqual(info["/Author"], "Acme Pvt Ltd")

    def test_table_pdf_paginates_with_repeated_header_and_stamp(self):
        meta = _meta(title="Rows", subject="", records=300)
        cols = [("a", "Employee", "text"), ("b", "Amount", "money")]
        rows = [[f"Employee number {i}", i * 1234.5] for i in range(300)]
        out = build_table_pdf(meta, cols, rows, totals={"b": 1.0})
        text, pages = _pdf_text(out)
        self.assertGreater(pages, 2)
        self.assertEqual(text.count("Page %d of %d" % (pages, pages)), 1)
        self.assertGreaterEqual(text.count("Employee"), pages)  # header repeats
        self.assertIn(meta.ref, text)

    def test_rupee_and_empty_table(self):
        meta = _meta(title="Empty", subject="", records=0)
        out = build_table_pdf(meta, [("a", "Name ₹", "text")], [])
        text, _pages = _pdf_text(out)
        self.assertIn("No records.", text)


@tagged("post_install", "-at_install")
class TestDocuments(HttpCase):
    """Real wkhtmltopdf renders, and the real download / export routes."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref("base.main_company")
        cls.report = cls.env.ref("bpro_payroll.action_report_bpro_payslip",
                                 raise_if_not_found=False)

    def _payslip(self):
        struct = self.env.ref("bpro_payroll.structure_india_ctc")
        employee = self.env["hr.employee"].create({
            "name": "Ravi Kumar Stamp", "company_id": self.company.id})
        contract = self.env["hr.contract"].create({
            "name": "Stamp contract", "employee_id": employee.id, "wage": 20000,
            "ctc_annual": 240000.0, "basic_percent": 50.0, "hra_percent": 40.0,
            "struct_id": struct.id, "date_start": date(2026, 1, 1), "state": "open"})
        slip = self.env["hr.payslip"].create({
            "employee_id": employee.id, "contract_id": contract.id, "struct_id": struct.id,
            "date_from": date(2026, 9, 1), "date_to": date(2026, 9, 30), "name": "Stamp slip"})
        slip.compute_sheet()
        return slip

    def test_payslip_pdf_is_stamped_and_logged(self):
        if not self.report:
            self.skipTest("bpro_payroll not installed")
        slip = self._payslip()
        Log = self.env["bpro.report.log"]
        before = Log.search_count([])
        pdf, ext = self.report.with_context(force_report_rendering=True)._render_qweb_pdf(
            self.report.report_name, [slip.id])
        self.assertEqual(ext, "pdf")
        text, pages = _pdf_text(pdf)
        log = Log.search([], order="id desc", limit=1)
        self.assertEqual(Log.search_count([]), before + 1)
        self.assertIn(log.ref, text)
        self.assertIn("Page 1 of %d" % pages, text)
        self.assertIn("Ravi Kumar Stamp", text)
        self.assertEqual(log.kind, "document")
        self.assertEqual(log.fmt, "pdf")
        self.assertEqual(log.res_model, "hr.payslip")
        self.assertEqual(log.sha256, hashlib.sha256(pdf).hexdigest())
        self.assertIn("Payslip", log.file_name)
        self.assertIn("Ravi_Kumar_Stamp_Sep-2026", log.file_name)

    def test_stamping_can_be_switched_off(self):
        if not self.report:
            self.skipTest("bpro_payroll not installed")
        slip = self._payslip()
        before = self.env["bpro.report.log"].search_count([])
        pdf, _ext = self.report.with_context(
            force_report_rendering=True, bpro_no_stamp=True)._render_qweb_pdf(
            self.report.report_name, [slip.id])
        text, _pages = _pdf_text(pdf)
        self.assertNotIn("Verify against the bpro Report Register", text)
        self.assertEqual(self.env["bpro.report.log"].search_count([]), before)

    def test_download_route_uses_professional_file_name(self):
        if not self.report:
            self.skipTest("bpro_payroll not installed")
        slip = self._payslip()
        self.authenticate("admin", "admin")
        url = "/report/pdf/%s/%s" % (self.report.report_name, slip.id)
        # Real wkhtmltopdf calls back into this (single-threaded) test
        # server for its CSS/JS and would deadlock it - Odoo's own HTTP
        # tests never render PDFs for the same reason. The stamping and
        # naming under test sit *after* wkhtmltopdf, so stand it in.
        from odoo.addons.base.models.ir_actions_report import IrActionsReport
        with patch.object(IrActionsReport, "_run_wkhtmltopdf",
                          return_value=_blank_pdf("Payslip body for Ravi Kumar Stamp")):
            res = self.url_open("/report/download", data={
                "data": json.dumps([url, "qweb-pdf"]),
                "context": json.dumps({"force_report_rendering": True}),
                "csrf_token": http_csrf(self)})
        self.assertEqual(res.status_code, 200)
        disp = res.headers["Content-Disposition"]
        self.assertIn("Payslip", disp)
        self.assertIn("BPR-", disp)
        self.assertIn(".pdf", disp)
        log = self.env["bpro.report.log"].search([], order="id desc", limit=1)
        self.assertIn(log.ref, disp)
        text, _pages = _pdf_text(res.content)
        self.assertIn(log.ref, text)

    def test_list_export_xlsx_named_logged_and_has_details_sheet(self):
        self.authenticate("admin", "admin")
        partners = self.env["res.partner"].search([], limit=5)
        res = self.url_open("/web/export/xlsx", data={
            "data": json.dumps({
                "model": "res.partner", "ids": partners.ids, "domain": [],
                "import_compat": False, "context": {},
                "fields": [{"name": "name", "label": "Name"}]}),
            "csrf_token": http_csrf(self)})
        self.assertEqual(res.status_code, 200)
        disp = res.headers["Content-Disposition"]
        self.assertIn("BPR-", disp)
        self.assertIn(".xlsx", disp)
        self.assertIn("Contact_export", disp)
        wb = openpyxl.load_workbook(BytesIO(res.content))
        self.assertEqual(wb.sheetnames[-1], "Document details")
        # the data sheet is untouched: header + one row per record
        data = wb[wb.sheetnames[0]]
        self.assertEqual(data["A1"].value, "Name")
        self.assertEqual(data.max_row, 1 + len(partners))
        details = {r[0].value: r[1].value for r in wb["Document details"].iter_rows(min_row=4) if r[0].value}
        log = self.env["bpro.report.log"].search([("kind", "=", "export")], order="id desc", limit=1)
        self.assertEqual(details["Reference"], log.ref)
        self.assertEqual(log.sha256, hashlib.sha256(res.content).hexdigest())
        self.assertEqual(log.record_count, len(partners))
        self.assertIn(log.ref, disp)

    def test_list_export_csv_is_named_and_logged_but_content_unchanged(self):
        self.authenticate("admin", "admin")
        partners = self.env["res.partner"].search([], limit=3)
        res = self.url_open("/web/export/csv", data={
            "data": json.dumps({
                "model": "res.partner", "ids": partners.ids, "domain": [],
                "import_compat": False, "context": {},
                "fields": [{"name": "name", "label": "Name"}]}),
            "csrf_token": http_csrf(self)})
        self.assertEqual(res.status_code, 200)
        self.assertIn("BPR-", res.headers["Content-Disposition"])
        self.assertIn(".csv", res.headers["Content-Disposition"])
        rows = list(csv.reader(StringIO(res.content.decode("utf-8-sig"))))
        self.assertEqual(rows[0], ["Name"])
        self.assertEqual(len(rows), 1 + len(partners))


def _blank_pdf(text):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(100, 700, text)
    c.showPage()
    c.save()
    return buf.getvalue()


def http_csrf(case):
    """A valid CSRF token for the authenticated test session (the
    HttpCase itself exposes the .env / .session csrf_token() needs)."""
    from odoo.http import Request
    return Request.csrf_token(case)
