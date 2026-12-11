import unittest
from datetime import date, timedelta

from campushire import create_app
from campushire.extensions import db
from campushire.models import Application, Company, Job, JobType, Student, User, UserRole, WorkMode


class RecruiterManagementTests(unittest.TestCase):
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
            recruiter = User(email="recruiter@example.test", role=UserRole.RECRUITER)
            recruiter.set_password("recruiter-password")
            recruiter.company = Company(
                name="Northstar Labs",
                website="https://northstar.example.test",
                industry="Technology",
                location="Bengaluru",
                is_verified=True,
            )
            other_recruiter = User(email="other-recruiter@example.test", role=UserRole.RECRUITER)
            other_recruiter.set_password("other-recruiter-password")
            other_recruiter.company = Company(name="Other Company", is_verified=True)
            unapproved_recruiter = User(
                email="unapproved@example.test",
                role=UserRole.RECRUITER,
            )
            unapproved_recruiter.set_password("unapproved-password")
            unapproved_recruiter.company = Company(name="Pending Company", is_verified=False)
            student = User(email="student@example.test", role=UserRole.STUDENT)
            student.set_password("student-password")
            student.student = Student(full_name="Jordan Lee")
            own_job = Job(
                company=recruiter.company,
                title="Own Open Role",
                description="Build useful software.",
                job_type=JobType.INTERNSHIP,
                work_mode=WorkMode.HYBRID,
                deadline=date.today() + timedelta(days=10),
            )
            other_job = Job(
                company=other_recruiter.company,
                title="Other Company's Role",
                description="This role belongs to another recruiter.",
                job_type=JobType.FULL_TIME,
                work_mode=WorkMode.REMOTE,
            )
            db.session.add_all([recruiter, other_recruiter, unapproved_recruiter, student])
            db.session.commit()
            self.recruiter_id = recruiter.id
            self.other_recruiter_id = other_recruiter.id
            self.unapproved_recruiter_id = unapproved_recruiter.id
            self.student_id = student.student.id
            self.company_id = recruiter.company.id
            self.own_job_id = own_job.id
            self.other_job_id = other_job.id
        self.login_recruiter()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    def login_recruiter(self):
        return self.client.post(
            "/auth/login",
            data={"email": "recruiter@example.test", "password": "recruiter-password"},
        )

    def test_company_profile_edits_details_without_changing_approval(self):
        response = self.client.get("/auth/company/profile")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Northstar Labs", response.data)
        self.assertIn(b"Approved company", response.data)

        updated = self.client.post(
            "/auth/company/profile",
            data={
                "name": "Northstar Technologies",
                "website": "https://northstar.example.test/company",
                "industry": "Software",
                "location": "Pune",
                "description": "We build developer tools.",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Company profile updated.", updated.data)
        with self.app.app_context():
            company = db.session.get(Company, self.company_id)
            self.assertEqual(company.name, "Northstar Technologies")
            self.assertEqual(company.location, "Pune")
            self.assertEqual(company.description, "We build developer tools.")
            self.assertTrue(company.is_verified)

    def test_approved_recruiter_can_create_edit_and_close_own_jobs(self):
        created = self.client.post(
            "/auth/jobs/new",
            data={
                "title": "Product Design Intern",
                "job_type": "internship",
                "work_mode": "remote",
                "location": "Remote",
                "compensation": "₹30,000/month",
                "skills": "Figma, Research",
                "deadline": (date.today() + timedelta(days=30)).isoformat(),
                "eligibility": "2027 graduates.",
                "description": "Work with product and research teams.",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Job published.", created.data)
        with self.app.app_context():
            created_job = db.session.execute(
                db.select(Job).where(Job.title == "Product Design Intern")
            ).scalar_one()
            created_job_id = created_job.id
            self.assertEqual(created_job.company_id, self.company_id)
            self.assertEqual(created_job.job_type, JobType.INTERNSHIP)
            self.assertEqual(created_job.work_mode, WorkMode.REMOTE)
            self.assertEqual(created_job.eligibility, "2027 graduates.")
            self.assertTrue(created_job.is_active)

        edit_page = self.client.get(f"/auth/jobs/{created_job_id}/edit")
        self.assertEqual(edit_page.status_code, 200)
        self.assertIn(b"Product Design Intern", edit_page.data)
        edited = self.client.post(
            f"/auth/jobs/{created_job_id}/edit",
            data={
                "title": "Product Design Co-op",
                "job_type": "full-time",
                "work_mode": "hybrid",
                "location": "Bengaluru",
                "compensation": "",
                "skills": "Figma, Accessibility",
                "deadline": "",
                "eligibility": "",
                "description": "Updated role description.",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Job updated.", edited.data)
        closed = self.client.post(
            f"/auth/jobs/{created_job_id}/close",
            follow_redirects=True,
        )
        self.assertIn(b"Job closed.", closed.data)
        with self.app.app_context():
            job = db.session.get(Job, created_job_id)
            self.assertEqual(job.title, "Product Design Co-op")
            self.assertEqual(job.work_mode, WorkMode.HYBRID)
            self.assertFalse(job.is_active)
        dashboard = self.client.get("/auth/recruiter")
        self.assertIn(b"Closed postings", dashboard.data)
        self.assertIn(b"Product Design Co-op", dashboard.data)

    def test_unapproved_recruiter_cannot_publish(self):
        self.client.post("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "unapproved@example.test", "password": "unapproved-password"},
        )
        new_page = self.client.get("/auth/jobs/new")
        self.assertEqual(new_page.status_code, 200)
        self.assertIn(b"Company approval required", new_page.data)
        self.assertIn(b"disabled", new_page.data)

        profile_update = self.client.post(
            "/auth/company/profile",
            data={
                "name": "Pending Company",
                "website": "",
                "industry": "",
                "location": "",
                "description": "",
                "is_verified": "1",
            },
        )
        self.assertEqual(profile_update.status_code, 302)
        rejected = self.client.post(
            "/auth/jobs/new",
            data={
                "title": "Unapproved Listing",
                "description": "This must not be published.",
                "job_type": "internship",
                "work_mode": "remote",
            },
        )
        self.assertEqual(rejected.status_code, 403)
        with self.app.app_context():
            pending_company = db.session.get(Company, self.company_id)
            self.assertTrue(pending_company.is_verified)
            unapproved_company = db.session.execute(
                db.select(Company).where(Company.name == "Pending Company")
            ).scalar_one()
            self.assertFalse(unapproved_company.is_verified)
            self.assertIsNone(
                db.session.execute(
                    db.select(Job).where(Job.title == "Unapproved Listing")
                ).scalar_one_or_none()
            )

    def test_recruiter_dashboard_and_job_controls_are_company_scoped(self):
        with self.app.app_context():
            db.session.add_all(
                [
                    Application(student_id=self.student_id, job_id=self.own_job_id),
                    Application(student_id=self.student_id, job_id=self.other_job_id),
                ]
            )
            db.session.commit()
        dashboard = self.client.get("/auth/recruiter")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Own Open Role", dashboard.data)
        self.assertNotIn(b"Other Company&#39;s Role", dashboard.data)
        self.assertIn(b"Total applications", dashboard.data)
        self.assertIn(b"1 applicant", dashboard.data)

        self.assertEqual(
            self.client.get(f"/auth/jobs/{self.other_job_id}/edit").status_code,
            404,
        )
        self.assertEqual(
            self.client.post(f"/auth/jobs/{self.other_job_id}/edit", data={}).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(f"/auth/jobs/{self.other_job_id}/close", data={}).status_code,
            404,
        )
        with self.app.app_context():
            other_job = db.session.get(Job, self.other_job_id)
            self.assertTrue(other_job.is_active)
            self.assertEqual(other_job.title, "Other Company's Role")

    def test_non_recruiter_cannot_manage_company_or_jobs(self):
        self.client.post("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "student@example.test", "password": "student-password"},
        )
        self.assertEqual(self.client.get("/auth/recruiter").status_code, 403)
        self.assertEqual(self.client.get("/auth/company/profile").status_code, 403)
        self.assertEqual(self.client.post("/auth/jobs/new", data={}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
