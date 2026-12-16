from datetime import date

from odoo.tests.common import TransactionCase


class TestHrLetterCompanyRules(TransactionCase):
    """HR letters carry the employee's CTC, designation and service
    dates. A client company's HR may see its own company's letters only;
    the super admin keeps every company."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env["res.company"].create({"name": "Letter Rule Co A"})
        cls.company_b = cls.env["res.company"].create({"name": "Letter Rule Co B"})
        internal = cls.env.ref("base.group_user")

        def _user(login, companies, group):
            return cls.env["res.users"].create({
                "name": login, "login": login, "email": f"{login}@example.com",
                "company_id": companies[0].id,
                "company_ids": [(6, 0, companies.ids)],
                "groups_id": [(6, 0, (group | internal).ids)],
            })

        cls.hr_a = _user("letter_rule_hr_a", cls.company_a,
                         cls.env.ref("bpro_base.group_client_hr"))
        cls.super_admin = _user("letter_rule_super", cls.company_a | cls.company_b,
                                cls.env.ref("bpro_base.group_super_admin"))
        cls.letter_a = cls._letter(cls.company_a, "Letter Rule Emp A")
        cls.letter_b = cls._letter(cls.company_b, "Letter Rule Emp B")

    @classmethod
    def _letter(cls, company, name):
        employee = cls.env["hr.employee"].create({"name": name, "company_id": company.id})
        cls.env["hr.contract"].create({
            "name": f"{name} contract", "employee_id": employee.id,
            "company_id": company.id, "wage": 20000, "ctc_annual": 240000.0,
            "basic_percent": 50.0, "hra_percent": 40.0,
            "date_start": date(2024, 1, 1), "state": "open",
        })
        return cls.env["bpro.hr.letter"].create({
            "employee_id": employee.id, "letter_type": "salary_certificate",
        })

    def _visible(self, user):
        letters = self.letter_a | self.letter_b
        return self.env["bpro.hr.letter"].with_user(user).search([("id", "in", letters.ids)])

    def test_client_hr_sees_only_own_company_letters(self):
        self.assertEqual(self._visible(self.hr_a), self.letter_a)

    def test_super_admin_sees_every_company_letter(self):
        self.assertEqual(self._visible(self.super_admin), self.letter_a | self.letter_b)
