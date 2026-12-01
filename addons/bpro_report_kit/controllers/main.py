import hashlib
import json
import logging
import operator

from odoo import http
from odoo.http import content_disposition, request
from odoo.addons.web.controllers.export import (
    CSVExport, ExcelExport, ExportXlsxWriter, GroupExportXlsxWriter,
)
from odoo.addons.web.controllers.report import ReportController

from ..tools import fmt as fmt_tools
from ..tools import xlsx as xlsx_tools

_logger = logging.getLogger(__name__)


class BproReportController(ReportController):
    """Give downloaded PDFs the professional, traceable file name.

    The reference is allocated while the PDF is rendered (so it can be
    printed inside it); the render hands the finished name over on the
    request, and it replaces Odoo's generic "Payslip.pdf" here.
    """

    @http.route()
    def report_download(self, data, context=None, token=None, readonly=True):
        response = super().report_download(
            data, context=context, token=token, readonly=readonly)
        info = getattr(request, "bpro_report_last", None)
        headers = getattr(response, "headers", None)
        if info and headers is not None:
            headers.set("Content-Disposition", content_disposition(info["file_name"]))
        return response


# ---- list exports (Export button on any list view) -----------------------

class _DetailsWriterMixin:
    """Adds the print set-up and a "Document details" sheet (with the
    barcode) to Odoo's own export workbook, leaving the data sheet
    exactly as Odoo writes it so exports stay re-importable."""

    def close(self):
        meta = getattr(request, "bpro_export_meta", None)
        if meta is not None:
            try:
                meta.records = self.worksheet.dim_rowmax or 0
                xlsx_tools.set_properties(self.workbook, meta)
                xlsx_tools.setup_print(self.worksheet, meta, header_row=0,
                                       landscape=len(self.columns_headers) > 6)
                xlsx_tools.add_details_sheet(self.workbook, meta)
            except Exception:
                _logger.exception("bpro_report_kit: export details sheet failed")
        super().close()


class _BproExportXlsxWriter(_DetailsWriterMixin, ExportXlsxWriter):
    pass


class _BproGroupExportXlsxWriter(_DetailsWriterMixin, GroupExportXlsxWriter):
    pass


def _issue_export(self_ctrl, data, fmt_, extension):
    """Allocate the reference + name for one list export."""
    params = json.loads(data)
    model = params.get("model")
    description = (request.env["ir.model"]._get(model).name
                   if model in request.env else model)
    grouped = bool(params.get("groupby")) and not params.get("import_compat")
    ids = params.get("ids") or []
    parameters = [("Model", f"{description} ({model})"),
                  ("Selection", f"{len(ids)} selected record(s)" if ids else "Current list filter"),
                  ("Layout", "Grouped" if grouped else "Flat")]
    if params.get("import_compat"):
        parameters.append(("Mode", "Import-compatible"))
    log, meta = request.env["bpro.report.log"].issue(
        f"{description} export", fmt_, "export", subject="Grouped" if grouped else "",
        parameters=parameters, res_model=model, res_ids=ids, ext=extension)
    request.bpro_export_log = log
    request.bpro_export_meta = meta if fmt_ == "xlsx" else None
    request.bpro_export_name = meta.file_name


def _finish_export(response, fmt_, content_type):
    log = getattr(request, "bpro_export_log", None)
    name = getattr(request, "bpro_export_name", None)
    if log is None or not hasattr(response, "headers"):
        return response
    body = response.get_data()
    meta = getattr(request, "bpro_export_meta", None)
    log.sudo().write({
        "record_count": (meta.records if meta else 0) or log.record_count,
        "sha256": hashlib.sha256(body).hexdigest(),
    })
    response.headers.set("Content-Disposition", content_disposition(name))
    return response


class BproExcelExport(ExcelExport):

    def base(self, data):
        _issue_export(self, data, "xlsx", "xlsx")
        return _finish_export(super().base(data), "xlsx", self.content_type)

    def from_group_data(self, fields, columns_headers, groups):
        with _BproGroupExportXlsxWriter(fields, columns_headers, groups.count) as writer:
            x, y = 1, 0
            for group_name, group in groups.children.items():
                x, y = writer.write_group(x, y, group_name, group)
        return writer.value

    def from_data(self, fields, columns_headers, rows):
        with _BproExportXlsxWriter(fields, columns_headers, len(rows)) as writer:
            for row_index, row in enumerate(rows):
                for cell_index, cell_value in enumerate(row):
                    writer.write_cell(row_index + 1, cell_index, cell_value)
        return writer.value


class BproCSVExport(CSVExport):

    def base(self, data):
        _issue_export(self, data, "csv", "csv")
        return _finish_export(super().base(data), "csv", self.content_type)
