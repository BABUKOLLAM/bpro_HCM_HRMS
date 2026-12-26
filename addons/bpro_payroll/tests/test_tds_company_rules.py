from datetime import date

from odoo.tests.common import TransactionCase


class TestTdsCompanyRules(TransactionCase):
    """Multi-tenant scoping for TDS declarations and Form 16. Both models
    hold an employee's declared investments, rent and annual tax, so a
    client company's HR may read and edit its own company's records and
    never another client company's; the super admin keeps every company."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env["res.company"].create({"name": "TDS Test Co A"})
        cls.company_b = cls.env["res.company"].create({"name": "TDS Test Co B"})
        internal_user = cls.env.ref("base.group_user")

        def _user(login, companies, group):
            return cls.env["res.users"].create({
                "name": login,
                "login": login,
                "email": f"{login}@example.com",
                "company_id": companies[0].id,
                "company_ids": [(6, 0, companies.ids)],
                "groups_id": [(6, 0, (group | internal_user).ids)],
            })

        cls.hr_a = _user(
            "bpro_tds_hr_a", cls.company_a, cls.env.ref("bpro_base.group_client_hr"),
        )
        cls.super_admin = _user(
            "bpro_tds_super", cls.company_a | cls.company_b,
            cls.env.ref("bpro_base.group_super_admin"),
        )
        cls.contract_a = cls._make_contract(cls.company_a, "TDS Employee A")
        cls.contract_b = cls._make_contract(cls.company_b, "TDS Employee B")

    @classmethod
    def _make_contract(cls, company, name):
        employee = cls.env["hr.employee"].create({"name": name, "company_id": company.id})
        return cls.env["hr.contract"].create({
            "name": f"{name} Contract",
            "employee_id": employee.id,
            "company_id": company.id,
            "date_start": date(2026, 4, 1),
            "wage": 0.0,
        })

    def _pair(self, model):
        Model = self.env[model]
        return (
            Model.create({"contract_id": self.contract_a.id, "fy_start_year": 2026}),
            Model.create({"contract_id": self.contract_b.id, "fy_start_year": 2026}),
        )

    def _visible(self, model, records, user):
        return self.env[model].with_user(user).search([("id", "in", records.ids)])

    def test_client_hr_sees_only_own_company_tds_declarations(self):
        own, other = self._pair("bpro.tds.declaration")
        self.assertEqual(self._visible("bpro.tds.declaration", own | other, self.hr_a), own)

    def test_client_hr_sees_only_own_company_form16(self):
        own, other = self._pair("bpro.tds.form16")
        self.assertEqual(self._visible("bpro.tds.form16", own | other, self.hr_a), own)

    def test_super_admin_sees_every_company_tds_records(self):
        own_decl, other_decl = self._pair("bpro.tds.declaration")
        own_f16, other_f16 = self._pair("bpro.tds.form16")
        self.assertEqual(
            self._visible("bpro.tds.declaration", own_decl | other_decl, self.super_admin),
            own_decl | other_decl,
        )
        self.assertEqual(
            self._visible("bpro.tds.form16", own_f16 | other_f16, self.super_admin),
            own_f16 | other_f16,
        )
