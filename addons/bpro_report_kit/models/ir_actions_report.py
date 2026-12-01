import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

# Reports from these modules are stamped automatically; anything else is
# left alone unless the system parameter below is set.
STAMPED_MODULE_PREFIXES = ("bpro_", "payroll")
STAMP_ALL_PARAM = "bpro_report_kit.stamp_all"


def _current_request():
    try:
        from odoo.http import request
        return request if getattr(request, "httprequest", None) else None
    except Exception:  # pragma: no cover - outside an HTTP request
        return None


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    bpro_file_title = fields.Char(
        "File title", help="Short title used in the downloaded file name "
        "(defaults to the report name).")

    def _bpro_should_stamp(self):
        self.ensure_one()
        if self.env.context.get("bpro_no_stamp"):
            return False
        if self.report_type != "qweb-pdf":
            return False
        if self.env["ir.config_parameter"].sudo().get_param(STAMP_ALL_PARAM) == "True":
            return True
        xmlid = self.get_external_id().get(self.id, "")
        return xmlid.split(".")[0].startswith(STAMPED_MODULE_PREFIXES)

    def _bpro_subject(self, records):
        """What the document is *about*, for the file name and the stamp."""
        if not records:
            return ""
        if len(records) > 1:
            return f"{len(records)} records"
        rec = records
        if rec._name == "hr.payslip" and rec.employee_id:
            return " ".join(filter(None, [
                rec.employee_id.name,
                rec.date_from and rec.date_from.strftime("%b-%Y")]))
        for field_name in ("employee_id", "candidate_name", "partner_id"):
            if field_name in rec._fields and rec[field_name]:
                value = rec[field_name]
                return value.display_name if hasattr(value, "display_name") else str(value)
        return rec.display_name or ""

    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        content, ext = super()._render_qweb_pdf(report_ref, res_ids=res_ids, data=data)
        report = self._get_report(report_ref)
        if ext != "pdf" or not report._bpro_should_stamp():
            return content, ext
        from ..tools.pdf import stamp_existing_pdf
        ids = [i for i in (res_ids or []) if i]
        records = self.env[report.model].browse(ids).exists() if report.model else self.env["res.users"].browse()
        subject = report._bpro_subject(records)
        title = report.bpro_file_title or report.name
        log, meta = self.env["bpro.report.log"].issue(
            title, "pdf", "document", subject=subject, records=len(ids),
            res_model=report.model, res_ids=ids)
        try:
            stamped = stamp_existing_pdf(content, meta)
        except Exception:
            # A stamping failure must never stop a payslip being issued.
            _logger.exception("bpro_report_kit: could not stamp %s", report.report_name)
            log.sudo().unlink()
            return content, ext
        log.seal(stamped)
        req = _current_request()
        if req is not None:
            req.bpro_report_last = {"file_name": meta.file_name, "ref": meta.ref}
        return stamped, ext
