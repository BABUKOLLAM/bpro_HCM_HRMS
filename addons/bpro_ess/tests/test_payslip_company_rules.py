from datetime import date

from odoo.tests.common import TransactionCase


class TestPayslipLineCompanyRules(TransactionCase):
    """hr.payslip has a global company rule, but its lines and worked
    days did not, so a payroll officer of one client company could read
    every other company's salary components with a plain search on
    hr.payslip.line. Lines and worked days now follow their slip's
    company."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env["res.company"].create({"name": "Slip Rule Co A"})
        cls.company_b = cls.env["res.company"].create({"name": "Slip Rule Co B"})
        internal = cls.env.ref("base.group_user")
        officer = cls.env.ref("payroll.group_payroll_user")
        cls.officer_a = cls.env["res.users"].create({
            "name": "slip_rule_officer_a", "login": "slip_rule_officer_a",
            "email": "slip_rule_officer_a@example.com",
            "company_id": cls.company_a.id,
            "company_ids": [(6, 0, cls.company_a.ids)],
            "groups_id": [(6, 0, (officer | internal).ids)],
        })
        cls.slip_a = cls._slip(cls.company_a, "Slip Rule Emp A")
        cls.slip_b = cls._slip(cls.company_b, "Slip Rule Emp B")

    @classmethod
    def _slip(cls, company, name):
        struct = cls.env.ref("bpro_payroll.structure_india_ctc")
        employee = cls.env["hr.employee"].create({"name": name, "company_id": company.id})
        contract = cls.env["hr.contract"].create({
            "name": f"{name} contract", "employee_id": employee.id,
            "company_id": company.id, "wage": 20000, "ctc_annual": 240000.0,
            "basic_percent": 50.0, "hra_percent": 40.0, "struct_id": struct.id,
            "date_start": date(2026, 1, 1), "state": "open",
        })
        slip = cls.env["hr.payslip"].create({
            "employee_id": employee.id, "contract_id": contract.id,
            "struct_id": struct.id, "company_id": company.id,
            "date_from": date(2026, 7, 1), "date_to": date(2026, 7, 31),
            "name": f"{name} slip",
        })
        slip.compute_sheet()
        assert slip.line_ids, "compute_sheet should create payslip lines"
        cls.env["hr.payslip.worked_days"].create({
            "payslip_id": slip.id, "contract_id": contract.id,
            "name": "Normal working days", "code": "WORK100",
            "number_of_days": 22, "number_of_hours": 176,
        })
        return slip

    def test_officer_reads_only_own_company_payslip_lines(self):
        Line = self.env["hr.payslip.line"].with_user(self.officer_a)
        visible = Line.search([("slip_id", "in", (self.slip_a | self.slip_b).ids)])
        self.assertEqual(visible.slip_id, self.slip_a)

    def test_officer_reads_only_own_company_worked_days(self):
        WorkedDays = self.env["hr.payslip.worked_days"].with_user(self.officer_a)
        visible = WorkedDays.search(
            [("payslip_id", "in", (self.slip_a | self.slip_b).ids)]
        )
        self.assertEqual(visible.payslip_id, self.slip_a)
