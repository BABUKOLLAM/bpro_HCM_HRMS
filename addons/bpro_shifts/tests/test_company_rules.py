from odoo.tests.common import TransactionCase


class TestShiftCompanyRules(TransactionCase):
    """Shift assignments name another company's employees and their
    working calendar. Client HR and HODs see their own company only; the
    super admin keeps every company."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env["res.company"].create({"name": "Shift Rule Co A"})
        cls.company_b = cls.env["res.company"].create({"name": "Shift Rule Co B"})
        internal = cls.env.ref("base.group_user")

        def _user(login, companies, group):
            return cls.env["res.users"].create({
                "name": login, "login": login, "email": f"{login}@example.com",
                "company_id": companies[0].id,
                "company_ids": [(6, 0, companies.ids)],
                "groups_id": [(6, 0, (group | internal).ids)],
            })

        cls.hr_a = _user("shift_rule_hr_a", cls.company_a,
                         cls.env.ref("bpro_base.group_client_hr"))
        cls.hod_a = _user("shift_rule_hod_a", cls.company_a,
                          cls.env.ref("bpro_base.group_hod"))
        cls.super_admin = _user("shift_rule_super", cls.company_a | cls.company_b,
                                cls.env.ref("bpro_base.group_super_admin"))
        shift = cls.env.ref("bpro_shifts.calendar_shift_a")
        cls.assign_a = cls._assignment(cls.company_a, "Shift Rule Emp A", shift)
        cls.assign_b = cls._assignment(cls.company_b, "Shift Rule Emp B", shift)

    @classmethod
    def _assignment(cls, company, name, shift):
        employee = cls.env["hr.employee"].create({
            "name": name, "company_id": company.id, "tz": "Asia/Kolkata",
        })
        return cls.env["bpro.shift.assignment"].create({
            "employee_id": employee.id, "calendar_id": shift.id,
        })

    def _visible(self, user):
        both = self.assign_a | self.assign_b
        return self.env["bpro.shift.assignment"].with_user(user).search([("id", "in", both.ids)])

    def test_client_hr_sees_only_own_company_assignments(self):
        self.assertEqual(self._visible(self.hr_a), self.assign_a)

    def test_hod_sees_only_own_company_assignments(self):
        self.assertEqual(self._visible(self.hod_a), self.assign_a)

    def test_super_admin_sees_every_company_assignment(self):
        self.assertEqual(self._visible(self.super_admin), self.assign_a | self.assign_b)
