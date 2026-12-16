from odoo import fields, http
from odoo.exceptions import AccessError, UserError
from odoo.http import content_disposition, request


class BproHcmDashboardController(http.Controller):
    """Serves one dashboard block as a file.

    The dates arrive as query parameters rather than being re-derived
    here, so the file covers exactly the period the user was looking at
    when they pressed the button. A user who cannot read the underlying
    records gets 403 - the same answer the dashboard gives by showing 0.
    """

    @http.route("/bpro_hcm_dashboard/block/<string:key>/<string:fmt>",
                type="http", auth="user", methods=["GET"])
    def download_block(self, key, fmt, date_from=None, date_to=None, as_of=None, **_kw):
        # ``as_of`` is accepted as the old name for ``date_to`` so a
        # bookmarked or e-mailed link from before the From-To period
        # still works.
        try:
            start = fields.Date.to_date(date_from) if date_from else None
            end = fields.Date.to_date(date_to or as_of) if (date_to or as_of) else None
        except (ValueError, TypeError):
            return request.make_response("Bad date", status=400)
        try:
            name, content, mime = request.env["bpro.hcm.dashboard"].render_block(
                key, fmt, start, end)
        except AccessError:
            return request.make_response("Not allowed", status=403)
        except UserError:
            return request.make_response("Unknown block", status=404)
        return request.make_response(content, headers=[
            ("Content-Type", mime),
            ("Content-Disposition", content_disposition(name)),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
        ])
