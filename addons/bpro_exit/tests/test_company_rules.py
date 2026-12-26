from datetime import date, timedelta

from odoo.tests.common import TransactionCase


class TestExitClearanceCompanyRules(TransactionCase):
    """Exit clearance lines belong to one company's separation. A client
    company's HR may see and edit its own company's lines only; the super
    admin keeps every company."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env["res.company"].create({"name": "Exit Rule Co A"})
        cls.company_b = cls.env["res.company"].create({"name": "Exit Rule Co B"})
        internal = cls.env.ref("base.group_user")

        def _user(login, companies, group):
            return cls.env["res.users"].create({
                "name": login, "login": login, "email": f"{login}@example.com",
                "company_id": companies[0].id,
                "company_ids": [(6, 0, companies.ids)],
                "groups_id": [(6, 0, (group | internal).ids)],
            })

        cls.hr_a = _user("exit_rule_hr_a", cls.company_a,
                         cls.env.ref("bpro_base.group_client_hr"))
        cls.super_admin = _user("exit_rule_super", cls.company_a | cls.company_b,
                                cls.env.ref("bpro_base.group_super_admin"))
        cls.lines_a = cls._clearance(cls.company_a, "Exit Rule Emp A")
        cls.lines_b = cls._clearance(cls.company_b, "Exit Rule Emp B")

    @classmethod
    def _clearance(cls, company, name):
        employee = cls.env["hr.employee"].create({"name": name, "company_id": company.id})
        cls.env["hr.contract"].create({
            "name": f"{name} contract", "employee_id": employee.id,
            "company_id": company.id, "wage": 20000, "ctc_annual": 240000.0,
            "basic_percent": 50.0, "hra_percent": 40.0,
            "date_start": date.today() - timedelta(days=800), "state": "open",
        })
        exit_request = cls.env["bpro.exit.request"].create({
            "employee_id": employee.id, "reason": "test",
        })
        exit_request.action_submit()
        exit_request.action_accept()
        assert exit_request.clearance_line_ids, "accept should create clearance lines"
        return exit_request.clearance_line_ids

    def _visible(self, user):
        both = self.lines_a | self.lines_b
        return self.env["bpro.exit.clearance.line"].with_user(user).search([("id", "in", both.ids)])

    def test_client_hr_sees_only_own_company_clearance_lines(self):
        self.assertEqual(self._visible(self.hr_a), self.lines_a)

    def test_super_admin_sees_every_company_clearance_line(self):
        self.assertEqual(self._visible(self.super_admin), self.lines_a | self.lines_b)
