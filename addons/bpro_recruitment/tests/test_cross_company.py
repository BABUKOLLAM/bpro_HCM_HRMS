from .common import RecruitmentTestCommon


class TestRecruitmentCrossCompany(RecruitmentTestCommon):
    """Multi-tenant scoping. Job offers, interview evaluations, joining
    reports and employee assets carry a candidate's PAN, Aadhaar, bank
    details and interview scores, so a client company's HR and
    recruitment roles must reach their own company's records and never
    another client company's. Each test puts one record in this
    fixture's company and one in a second company, then asserts that the
    company's own HR user sees exactly the first."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_b = cls.env["res.company"].create({"name": "Recruitment Test Co B"})
        cls.department_b = cls.env["hr.department"].create({
            "name": "Recruitment Test Dept B", "company_id": cls.company_b.id,
        })
        cls.employee_b = cls.env["hr.employee"].create({
            "name": "Co B Joiner", "company_id": cls.company_b.id,
            "department_id": cls.department_b.id,
        })
        cls.employee_own = cls.env["hr.employee"].create({
            "name": "Own Co Joiner", "company_id": cls.company.id,
            "department_id": cls.department.id,
        })
        cls.super_admin = cls.env["res.users"].create({
            "name": "Recruitment Test Super Admin", "login": "bpro_recruit_super",
            "email": "bpro_recruit_super@example.com",
            "company_id": cls.company.id,
            "company_ids": [(6, 0, [cls.company.id, cls.company_b.id])],
            "groups_id": [(6, 0, (
                cls.env.ref("bpro_base.group_super_admin")
                | cls.env.ref("hr_recruitment.group_hr_recruitment_manager")
                | cls.env.ref("base.group_user")
            ).ids)],
        })

    def _company_b_applicant(self):
        job = self._make_job(department=self.department_b, company_id=self.company_b.id)
        candidate = self.env["hr.candidate"].create({
            "partner_name": "Co B Candidate",
            "email_from": "co_b_candidate@example.com",
            "company_id": self.company_b.id,
        })
        return self.env["hr.applicant"].create({
            "candidate_id": candidate.id,
            "job_id": job.id,
            "company_id": self.company_b.id,
        })

    def _visible(self, model, records, user):
        return self.env[model].with_user(user).search([("id", "in", records.ids)])

    def test_recruitment_roles_do_not_see_another_companys_job_offers(self):
        own_offer = self._make_offer()
        other_offer = self._make_offer(
            applicant=self._company_b_applicant(), company_id=self.company_b.id,
        )
        self.assertEqual(
            self._visible("bpro.job.offer", own_offer | other_offer, self.hr_user),
            own_offer,
        )

    def test_recruitment_roles_do_not_see_another_companys_interview_evaluations(self):
        Evaluation = self.env["bpro.interview.evaluation"]
        own_eval = Evaluation.create({"applicant_id": self._make_applicant().id})
        other_eval = Evaluation.create({"applicant_id": self._company_b_applicant().id})
        self.assertEqual(
            self._visible("bpro.interview.evaluation", own_eval | other_eval, self.hr_user),
            own_eval,
        )

    def test_client_hr_does_not_see_another_companys_joining_reports(self):
        Report = self.env["bpro.joining.report"]
        own_report = Report.create({
            "employee_id": self.employee_own.id, "expected_joining_date": "2026-09-01",
        })
        other_report = Report.create({
            "employee_id": self.employee_b.id, "expected_joining_date": "2026-09-01",
        })
        self.assertEqual(
            self._visible("bpro.joining.report", own_report | other_report, self.hr_user),
            own_report,
        )

    def test_client_hr_does_not_see_another_companys_employee_assets(self):
        Asset = self.env["bpro.employee.asset"]
        own_asset = Asset.create({"employee_id": self.employee_own.id, "name": "Laptop Own"})
        other_asset = Asset.create({"employee_id": self.employee_b.id, "name": "Laptop Co B"})
        self.assertEqual(
            self._visible("bpro.employee.asset", own_asset | other_asset, self.hr_user),
            own_asset,
        )

    def test_super_admin_still_sees_every_company(self):
        own_offer = self._make_offer()
        other_offer = self._make_offer(
            applicant=self._company_b_applicant(), company_id=self.company_b.id,
        )
        Report = self.env["bpro.joining.report"]
        own_report = Report.create({
            "employee_id": self.employee_own.id, "expected_joining_date": "2026-09-01",
        })
        other_report = Report.create({
            "employee_id": self.employee_b.id, "expected_joining_date": "2026-09-01",
        })
        Asset = self.env["bpro.employee.asset"]
        own_asset = Asset.create({"employee_id": self.employee_own.id, "name": "Laptop Own"})
        other_asset = Asset.create({"employee_id": self.employee_b.id, "name": "Laptop Co B"})
        self.assertEqual(
            self._visible("bpro.job.offer", own_offer | other_offer, self.super_admin),
            own_offer | other_offer,
        )
        self.assertEqual(
            self._visible("bpro.joining.report", own_report | other_report, self.super_admin),
            own_report | other_report,
        )
        self.assertEqual(
            self._visible("bpro.employee.asset", own_asset | other_asset, self.super_admin),
            own_asset | other_asset,
        )
