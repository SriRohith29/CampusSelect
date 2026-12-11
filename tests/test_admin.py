import unittest

from sqlalchemy import text

from campushire import _upgrade_admin_moderation_schema, create_app
from campushire.extensions import db
from campushire.models import (
    Company,
    CompanyApprovalStatus,
    Job,
    JobReport,
    JobReportStatus,
    JobType,
    Student,
    User,
    UserRole,
    WorkMode,
)


class AdminPanelTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": False,
            }
        )
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()
            admin = User(email="admin@example.test", role=UserRole.ADMIN)
            admin.set_password("admin-password")
            pending_recruiter = User(email="pending@example.test", role=UserRole.RECRUITER)
            pending_recruiter.set_password("recruiter-password")
            pending_recruiter.company = Company(
                name="Pending Labs",
                approval_status=CompanyApprovalStatus.PENDING,
            )
            reject_recruiter = User(email="reject@example.test", role=UserRole.RECRUITER)
            reject_recruiter.set_password("recruiter-password")
            reject_recruiter.company = Company(
                name="Reject Labs",
                approval_status=CompanyApprovalStatus.PENDING,
            )
            verified_recruiter = User(email="verified@example.test", role=UserRole.RECRUITER)
            verified_recruiter.set_password("recruiter-password")
            verified_recruiter.company = Company(
                name="Verified Labs",
                is_verified=True,
                approval_status=CompanyApprovalStatus.APPROVED,
            )
            student_one = User(email="student-one@example.test", role=UserRole.STUDENT)
            student_one.set_password("student-password")
            student_one.student = Student(full_name="Student One")
            student_two = User(email="student-two@example.test", role=UserRole.STUDENT)
            student_two.set_password("student-password")
            student_two.student = Student(full_name="Student Two")
            blocked_student = User(
                email="blocked@example.test",
                role=UserRole.STUDENT,
                is_active=False,
            )
            blocked_student.set_password("student-password")
            blocked_student.student = Student(full_name="Blocked Student")

            reported_job = Job(
                company=verified_recruiter.company,
                title="Reported Internship",
                description="An active listing with reports.",
                job_type=JobType.INTERNSHIP,
                work_mode=WorkMode.REMOTE,
            )
            removal_job = Job(
                company=verified_recruiter.company,
                title="Listing for Removal",
                description="An active listing that should be removed.",
                job_type=JobType.INTERNSHIP,
                work_mode=WorkMode.HYBRID,
            )
            db.session.add_all(
                [
                    admin,
                    pending_recruiter,
                    reject_recruiter,
                    verified_recruiter,
                    student_one,
                    student_two,
                    blocked_student,
                ]
            )
            db.session.commit()
            self.pending_company_id = pending_recruiter.company.id
            self.rejected_company_id = reject_recruiter.company.id
            self.verified_company_id = verified_recruiter.company.id
            self.admin_id = admin.id
            self.student_one_id = student_one.student.id
            self.student_two_id = student_two.student.id
            self.blocked_user_id = blocked_student.id
            self.reported_job_id = reported_job.id
            self.removal_job_id = removal_job.id
            db.session.add_all(
                [
                    JobReport(
                        job_id=self.reported_job_id,
                        student_id=self.student_one_id,
                        reason="scam",
                        details="The employer requested a registration fee.",
                    ),
                    JobReport(
                        job_id=self.reported_job_id,
                        student_id=self.student_two_id,
                        reason="misleading",
                    ),
                    JobReport(
                        job_id=self.removal_job_id,
                        student_id=self.student_one_id,
                        reason="other",
                        details="This listing appears to be fraudulent.",
                    ),
                ]
            )
            db.session.commit()
        self.login_admin()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    def login_admin(self):
        return self.client.post(
            "/auth/login",
            data={"email": "admin@example.test", "password": "admin-password"},
        )

    def test_dashboard_counts_and_moderation_queues_use_real_data(self):
        response = self.client.get("/auth/admin")
        self.assertEqual(response.status_code, 200)
        page = response.data.decode()
        self.assertRegex(page, r"Pending approvals</p>\s*<strong>2</strong>")
        self.assertRegex(page, r"Reported listings</p>\s*<strong>2</strong>")
        self.assertRegex(page, r"Verified companies</p>\s*<strong>1</strong>")
        self.assertRegex(page, r"Active students</p>\s*<strong>2</strong>")
        self.assertIn("Pending Labs", page)
        self.assertIn("Reported Internship", page)
        self.assertIn("Listing for Removal", page)
        self.assertIn("blocked@example.test", page)
        self.assertNotIn("admin@example.test</h3>", page)

    def test_company_approval_and_rejection_are_persisted(self):
        approved = self.client.post(
            f"/auth/admin/companies/{self.pending_company_id}/review",
            data={"decision": "approve"},
        )
        self.assertEqual(approved.status_code, 302)
        rejected = self.client.post(
            f"/auth/admin/companies/{self.rejected_company_id}/review",
            data={"decision": "reject"},
        )
        self.assertEqual(rejected.status_code, 302)
        with self.app.app_context():
            approved_company = db.session.get(Company, self.pending_company_id)
            rejected_company = db.session.get(Company, self.rejected_company_id)
            self.assertTrue(approved_company.is_verified)
            self.assertEqual(
                approved_company.approval_status,
                CompanyApprovalStatus.APPROVED,
            )
            self.assertFalse(rejected_company.is_verified)
            self.assertEqual(
                rejected_company.approval_status,
                CompanyApprovalStatus.REJECTED,
            )
        self.assertEqual(
            self.client.post(
                f"/auth/admin/companies/{self.pending_company_id}/review",
                data={"decision": "reject"},
            ).status_code,
            404,
        )

    def test_report_dismissal_and_listing_removal_are_distinct(self):
        dismissed = self.client.post(
            f"/auth/admin/reports/{self.reported_job_id}/action",
            data={"action": "dismiss"},
        )
        self.assertEqual(dismissed.status_code, 302)
        removed = self.client.post(
            f"/auth/admin/reports/{self.removal_job_id}/action",
            data={"action": "remove"},
        )
        self.assertEqual(removed.status_code, 302)
        with self.app.app_context():
            first_job = db.session.get(Job, self.reported_job_id)
            removed_job = db.session.get(Job, self.removal_job_id)
            first_reports = db.session.scalars(
                db.select(JobReport).where(JobReport.job_id == self.reported_job_id)
            ).all()
            removal_reports = db.session.scalars(
                db.select(JobReport).where(JobReport.job_id == self.removal_job_id)
            ).all()
            self.assertTrue(first_job.is_active)
            self.assertTrue(
                all(report.status is JobReportStatus.DISMISSED for report in first_reports)
            )
            self.assertFalse(removed_job.is_active)
            self.assertTrue(
                all(report.status is JobReportStatus.REMOVED for report in removal_reports)
            )
        self.assertEqual(
            self.client.post(
                f"/auth/admin/reports/{self.reported_job_id}/action",
                data={"action": "dismiss"},
            ).status_code,
            404,
        )

    def test_user_blocking_prevents_login_and_unblock_restores_it(self):
        blocked = self.client.post(
            f"/auth/admin/users/{self.blocked_user_id}/action",
            data={"action": "block"},
        )
        self.assertEqual(blocked.status_code, 302)
        login_client = self.app.test_client()
        disabled_login = login_client.post(
            "/auth/login",
            data={"email": "blocked@example.test", "password": "student-password"},
        )
        self.assertEqual(disabled_login.status_code, 200)
        self.assertIn(b"currently disabled", disabled_login.data)

        unblocked = self.client.post(
            f"/auth/admin/users/{self.blocked_user_id}/action",
            data={"action": "unblock"},
        )
        self.assertEqual(unblocked.status_code, 302)
        restored_login = login_client.post(
            "/auth/login",
            data={"email": "blocked@example.test", "password": "student-password"},
        )
        self.assertEqual(restored_login.status_code, 302)
        self.assertEqual(restored_login.headers["Location"], "/auth/student")

        self.assertEqual(
            self.client.post(
                f"/auth/admin/users/{self.admin_id}/action",
                data={"action": "block"},
            ).status_code,
            404,
        )

    def test_only_admins_can_open_or_submit_moderation_actions(self):
        self.client.post("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "student-one@example.test", "password": "student-password"},
        )
        self.assertEqual(self.client.get("/auth/admin").status_code, 403)
        self.assertEqual(
            self.client.post(
                f"/auth/admin/users/{self.blocked_user_id}/action",
                data={"action": "unblock"},
            ).status_code,
            403,
        )

        self.client.post("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "verified@example.test", "password": "recruiter-password"},
        )
        self.assertEqual(self.client.get("/auth/admin").status_code, 403)

    def test_company_moderation_posts_require_csrf(self):
        self.app.config["WTF_CSRF_ENABLED"] = True
        response = self.client.post(
            f"/auth/admin/companies/{self.pending_company_id}/review",
            data={"decision": "approve"},
        )
        self.assertEqual(response.status_code, 400)
        with self.app.app_context():
            company = db.session.get(Company, self.pending_company_id)
            self.assertEqual(company.approval_status, CompanyApprovalStatus.PENDING)
            self.assertFalse(company.is_verified)

    def test_user_search_can_find_accounts_outside_the_recent_list(self):
        with self.app.app_context():
            older_user = User(
                email="older-account@example.test",
                role=UserRole.STUDENT,
                student=Student(full_name="Older Account"),
            )
            older_user.set_password("student-password")
            db.session.add(older_user)
            db.session.commit()
        response = self.client.get("/auth/admin?user_search=older-account")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"older-account@example.test", response.data)


class AdminModerationMigrationTests(unittest.TestCase):
    def test_schema_upgrade_preserves_existing_approvals_and_opens_reports(self):
        app = create_app(
            {
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            }
        )
        with app.app_context():
            with db.engine.begin() as connection:
                connection.execute(
                    text(
                        "CREATE TABLE company "
                        "(id INTEGER PRIMARY KEY, is_verified BOOLEAN NOT NULL DEFAULT 0)"
                    )
                )
                connection.execute(
                    text(
                        "INSERT INTO company (id, is_verified) VALUES (1, TRUE), (2, FALSE)"
                    )
                )
                connection.execute(
                    text(
                        "CREATE TABLE job_report "
                        "(id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL, reason VARCHAR(40) NOT NULL)"
                    )
                )
                connection.execute(
                    text(
                        "INSERT INTO job_report (id, job_id, reason) "
                        "VALUES (1, 10, 'scam')"
                    )
                )

            _upgrade_admin_moderation_schema()

            companies = db.session.execute(
                text("SELECT id, approval_status FROM company ORDER BY id")
            ).all()
            reports = db.session.execute(
                text("SELECT id, status FROM job_report")
            ).all()
            self.assertEqual(
                [(row.id, row.approval_status) for row in companies],
                [(1, "approved"), (2, "pending")],
            )
            self.assertEqual([(row.id, row.status) for row in reports], [(1, "open")])
            db.session.remove()
            db.engine.dispose()


if __name__ == "__main__":
    unittest.main()
