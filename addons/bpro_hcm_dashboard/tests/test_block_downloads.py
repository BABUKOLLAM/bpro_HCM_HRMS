from datetime import date, timedelta

from odoo.exceptions import UserError
from odoo.tests import HttpCase, TransactionCase, tagged

from ..models.bpro_hcm_dashboard import BLOCKS, FLOW_KPIS, MIME, STOCK_KPIS


class TestBlockWiring(TransactionCase):
    """Cheap guards: a block whose builder is misspelt, or which belongs
    to no period rule, would only fail when a user pressed the button."""

    def test_every_block_has_a_builder_and_a_period_rule(self):
        dashboard = self.env["bpro.hcm.dashboard"]
        for key, (title, method) in BLOCKS.items():
            self.assertTrue(
                hasattr(dashboard, method),
                "block %s names a builder that does not exist: %s" % (key, method))
            self.assertTrue(title.strip(), "block %s has no title" % key)
            self.assertIn(
                key, FLOW_KPIS + STOCK_KPIS,
                "block %s follows neither the From-To nor the as-of rule" % key)

    def test_the_card_fields_exist(self):
        fields_ = self.env["bpro.hcm.dashboard"]._fields
        for key in BLOCKS:
            self.assertIn(key, fields_, "block %s is not a field on the card" % key)


@tagged("post_install", "-at_install")
class TestBlockMatchesCard(TransactionCase):
    """The point of the whole arrangement: the file a user downloads
    lists exactly the records behind the figure printed on the card.

    Each test here compares the block against the KPI computed for the
    same company and the same period. They share one definition in the
    model, so these tests are what stops the two drifting apart if
    someone later edits one of the two call sites."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref("base.main_company")
        cls.struct = cls.env.ref("bpro_payroll.structure_india_ctc")
        cls.today = date.today()
        cls.first = cls.today.replace(day=1)

    def _kpi(self):
        return self.env["bpro.hcm.dashboard"]._get_kpi_data(
            self.company, self.today, self.first)

    def _block(self, key):
        _title, method = BLOCKS[key]
        return getattr(self.env["bpro.hcm.dashboard"], method)(
            self.company, self.first, self.today)

    def _employee_with_contract(self, name, **contract):
        employee = self.env["hr.employee"].create({
            "name": name, "company_id": self.company.id,
        })
        values = {
            "name": "%s contract" % name, "employee_id": employee.id,
            "wage": 20000, "ctc_annual": 240000.0,
            "basic_percent": 50.0, "hra_percent": 40.0,
            "date_start": date(2026, 1, 1), "state": "open",
        }
        values.update(contract)
        return employee, self.env["hr.contract"].create(values)

    def test_gross_payout_file_totals_the_card(self):
        employee, contract = self._employee_with_contract(
            "Block Gross Employee", struct_id=self.struct.id)
        slip = self.env["hr.payslip"].create({
            "employee_id": employee.id, "contract_id": contract.id,
            "struct_id": self.struct.id, "name": "Block gross slip",
            "date_from": self.first, "date_to": self.today,
        })
        slip.compute_sheet()
        slip.write({"state": "done"})

        card = self._kpi()["payroll_mtd_gross"]
        block = self._block("payroll_mtd_gross")
        self.assertIsNotNone(block["totals"], "a block with rows must carry a total")
        self.assertAlmostEqual(block["totals"]["gross"], card, places=2)
        # and the rows add up to that same total, so a reader can check it
        self.assertAlmostEqual(
            sum(row[5] for row in block["rows"]), card, places=2)
        self.assertEqual(len(block["rows"]), 1)
        self.assertEqual(block["rows"][0][0], employee.name)

    def test_pending_payslips_file_lists_exactly_the_pending_ones(self):
        employee, contract = self._employee_with_contract(
            "Block Pending Employee", struct_id=self.struct.id)
        for name in ("Block draft one", "Block draft two"):
            slip = self.env["hr.payslip"].create({
                "employee_id": employee.id, "contract_id": contract.id,
                "struct_id": self.struct.id, "name": name,
                "date_from": self.first, "date_to": self.today,
            })
            slip.compute_sheet()

        card = self._kpi()["payroll_pending_confirmation"]
        self.assertEqual(card, 2)
        self.assertEqual(len(self._block("payroll_pending_confirmation")["rows"]), card)

    def test_open_exits_file_lists_the_open_request(self):
        user = self.env["res.users"].create({
            "name": "Block Exit User", "login": "block-exit@test.example",
            "email": "block-exit@test.example",
        })
        employee, _contract = self._employee_with_contract(
            "Block Exit Employee", date_start=self.today - timedelta(days=6 * 365))
        employee.user_id = user.id
        self.env["bpro.exit.request"].create(
            {"employee_id": employee.id}).action_submit()

        card = self._kpi()["exit_open_requests"]
        rows = self._block("exit_open_requests")["rows"]
        self.assertEqual(card, 1)
        self.assertEqual(len(rows), card)
        self.assertEqual(rows[0][0], employee.name)

    def test_pending_absence_reviews_file_lists_them(self):
        employee = self.env["hr.employee"].create({
            "name": "Block Exception Employee", "company_id": self.company.id,
        })
        self.env["bpro.attendance.exception"].create({
            "employee_id": employee.id, "date": self.today - timedelta(days=1),
        })
        card = self._kpi()["attendance_pending_exceptions"]
        rows = self._block("attendance_pending_exceptions")["rows"]
        self.assertEqual(card, 1)
        self.assertEqual(len(rows), card)
        # "Days pending" is counted to To, not to the real today
        self.assertEqual(rows[0][3], 1)

    def test_el_liability_file_totals_the_card(self):
        employee, _contract = self._employee_with_contract(
            "Block EL Employee", date_start=self.today)
        el_type = self.env.ref("bpro_leave.leave_type_earned")
        self.env["hr.leave.allocation"].create({
            "name": "Block EL alloc", "employee_id": employee.id,
            "holiday_status_id": el_type.id, "number_of_days": 13,
            "state": "confirm",
        }).action_approve()

        card = self._kpi()["el_liability"]
        block = self._block("el_liability")
        # 13 days x 10000 / 26 = 5000, the s79(11) basis bpro_exit uses
        self.assertAlmostEqual(card, 5000.0, places=2)
        self.assertAlmostEqual(block["totals"]["liab"], card, places=2)
        self.assertAlmostEqual(sum(row[4] for row in block["rows"]), card, places=2)

    def test_attrition_summary_agrees_with_the_card(self):
        card = self._kpi()
        summary = dict(self._block("attrition_rate_pct")["summary"])
        self.assertEqual(summary["Headcount as of To"], card["headcount"])
        self.assertEqual(
            summary["Attrition rate"], "%.2f%%" % card["attrition_rate_pct"])

    def test_a_stock_block_ignores_from_and_a_flow_block_does_not(self):
        employee, contract = self._employee_with_contract(
            "Block Period Employee", struct_id=self.struct.id)
        slip = self.env["hr.payslip"].create({
            "employee_id": employee.id, "contract_id": contract.id,
            "struct_id": self.struct.id, "name": "Block period slip",
            "date_from": self.first, "date_to": self.today,
        })
        slip.compute_sheet()
        slip.write({"state": "done"})
        dashboard = self.env["bpro.hcm.dashboard"]

        # A range that ends before the slip's period starts excludes it;
        # the same narrowing must not touch a stock block.
        earlier = self.first - timedelta(days=40)
        flow = dashboard._block_payroll_gross(self.company, earlier, earlier)
        self.assertEqual(flow["rows"], [])
        self.assertIsNone(flow["totals"], "an empty table should not print a lone 0")
        wide = dashboard._block_payroll_gross(self.company, self.first, self.today)
        self.assertEqual(len(wide["rows"]), 1)

        stock_from_narrow = dashboard._block_payroll_pending(
            self.company, self.today, self.today)
        stock_from_wide = dashboard._block_payroll_pending(
            self.company, earlier, self.today)
        self.assertEqual(stock_from_narrow["rows"], stock_from_wide["rows"])


@tagged("post_install", "-at_install")
class TestBlockRendering(TransactionCase):
    """Rendering a block produces a real file, named by the kit, with a
    Report Register entry sealed to the bytes that were handed out."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref("base.main_company")
        cls.today = date.today()
        cls.first = cls.today.replace(day=1)

    def test_rendering_logs_the_file_and_seals_its_hash(self):
        Log = self.env["bpro.report.log"]
        before = Log.search_count([])
        name, content, mime = self.env["bpro.hcm.dashboard"].render_block(
            "el_liability", "xlsx", self.first, self.today)
        self.assertEqual(mime, MIME["xlsx"])
        self.assertTrue(content)
        self.assertTrue(name.endswith(".xlsx"), name)
        self.assertEqual(Log.search_count([]), before + 1)
        log = Log.search([], order="id desc", limit=1)
        self.assertEqual(log.file_name, name)
        self.assertTrue(log.sha256, "the file left without its hash recorded")

    def test_both_formats_render(self):
        for fmt_ in ("pdf", "xlsx"):
            _name, content, mime = self.env["bpro.hcm.dashboard"].render_block(
                "exit_open_requests", fmt_, self.first, self.today)
            self.assertEqual(mime, MIME[fmt_])
            self.assertTrue(content, "%s came back empty" % fmt_)

    def test_a_flow_block_is_labelled_with_its_range_a_stock_block_with_a_date(self):
        Log = self.env["bpro.report.log"]
        self.env["bpro.hcm.dashboard"].render_block(
            "payroll_mtd_gross", "xlsx", self.first, self.today)
        flow = Log.search([], order="id desc", limit=1)
        self.assertIn(" to ", flow.subject)

        self.env["bpro.hcm.dashboard"].render_block(
            "exit_open_requests", "xlsx", self.first, self.today)
        stock = Log.search([], order="id desc", limit=1)
        self.assertTrue(stock.subject.startswith("As of "), stock.subject)

    def test_nonsense_is_refused_rather_than_guessed(self):
        dashboard = self.env["bpro.hcm.dashboard"]
        with self.assertRaises(UserError):
            dashboard.render_block("no_such_block", "pdf", self.first, self.today)
        with self.assertRaises(UserError):
            dashboard.render_block("el_liability", "docx", self.first, self.today)
        with self.assertRaises(UserError):
            dashboard.render_block("el_liability", "pdf", self.today, self.first - timedelta(days=1))

    def test_a_user_outside_hr_is_refused(self):
        """What the route's 403 rests on. Checked here rather than over
        HTTP so it needs no password fixture."""
        from odoo.exceptions import AccessError
        outsider = self.env["res.users"].create({
            "name": "Block Outsider", "login": "block-outsider@test.example",
            "email": "block-outsider@test.example",
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id])]})
        with self.assertRaises(AccessError):
            self.env["bpro.hcm.dashboard"].with_user(outsider).render_block(
                "el_liability", "xlsx", self.first, self.today)

    def test_no_dates_defaults_to_this_month_to_date(self):
        name, content, _mime = self.env["bpro.hcm.dashboard"].render_block(
            "el_liability", "xlsx")
        self.assertTrue(content)
        self.assertTrue(name.endswith(".xlsx"))


@tagged("post_install", "-at_install")
class TestBlockRoute(HttpCase):
    """The card's buttons go through a URL, so the URL is what is tested:
    the dates it is given, and what it refuses."""

    def setUp(self):
        super().setUp()
        # These blocks are HR's, and the route authorises before it decides
        # whether a block exists - so even the 404 and 400 cases need a user
        # who is allowed in. `admin` carries no bpro group out of the box, so
        # it is granted here; widening the module's own ACL to admit admin
        # would be changing the product to suit the test.
        self.env.ref("base.user_admin").sudo().write({
            "groups_id": [(4, self.env.ref("bpro_base.group_client_hr").id)]})

    def test_the_route_serves_a_named_file_for_the_period_asked_for(self):
        self.authenticate("admin", "admin")
        today = date.today()
        res = self.url_open(
            "/bpro_hcm_dashboard/block/el_liability/xlsx?date_from=%s&date_to=%s"
            % (today.replace(day=1), today))
        self.assertEqual(res.status_code, 200)
        self.assertIn("attachment", res.headers.get("Content-Disposition", ""))
        self.assertIn(".xlsx", res.headers.get("Content-Disposition", ""))
        self.assertEqual(res.headers.get("Cache-Control"), "no-store")
        self.assertTrue(res.content)

    def test_the_old_as_of_link_still_works(self):
        self.authenticate("admin", "admin")
        res = self.url_open(
            "/bpro_hcm_dashboard/block/exit_open_requests/pdf?as_of=%s" % date.today())
        self.assertEqual(res.status_code, 200)
        self.assertIn(".pdf", res.headers.get("Content-Disposition", ""))

    def test_an_unknown_block_is_a_404_and_a_bad_date_a_400(self):
        self.authenticate("admin", "admin")
        self.assertEqual(self.url_open(
            "/bpro_hcm_dashboard/block/not_a_block/pdf").status_code, 404)
        self.assertEqual(self.url_open(
            "/bpro_hcm_dashboard/block/el_liability/pdf?date_to=last-tuesday"
        ).status_code, 400)
