import unittest
from datetime import date, timedelta

from campushire import create_app
from campushire.extensions import db
from campushire.models import Company, Job, JobType, SavedJob, Student, User, UserRole, WorkMode


class JobSearchTests(unittest.TestCase):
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
            student_user = User(email="student@example.test", role=UserRole.STUDENT)
            student_user.set_password("secure-password-123")
            student_user.student = Student(full_name="Jordan Lee")
            db.session.add(student_user)
            db.session.commit()
        self.client.post(
            "/auth/login",
            data={"email": "student@example.test", "password": "secure-password-123"},
        )

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    def add_company(self, name, approved=True):
        user = User(email=f"{name.lower().replace(' ', '-')}@example.test", role=UserRole.RECRUITER)
        user.set_password("unused-sample-password")
        company = Company(user=user, name=name, is_verified=approved, location="Bengaluru")
        db.session.add(user)
        db.session.flush()
        return company

    def add_job(
        self,
        company,
        title,
        *,
        description="Build useful products.",
        job_type=JobType.INTERNSHIP,
        work_mode=WorkMode.REMOTE,
        skills="Python",
        compensation="₹35,000/month",
        deadline=None,
        is_active=True,
    ):
        job = Job(
            company=company,
            title=title,
            description=description,
            job_type=job_type,
            work_mode=work_mode,
            skills=skills,
            compensation=compensation,
            deadline=deadline,
            is_active=is_active,
        )
        db.session.add(job)
        return job

    def test_only_open_jobs_from_verified_companies_and_filtering(self):
        today = date.today()
        with self.app.app_context():
            company = self.add_company("Verified Labs")
            pending_company = self.add_company("Pending Labs", approved=False)
            self.add_job(
                company,
                "Frontend Intern",
                description="Build with React and TypeScript.",
                work_mode=WorkMode.HYBRID,
                skills="React, TypeScript",
                deadline=today + timedelta(days=5),
            )
            self.add_job(
                company,
                "Remote Data Internship",
                description="Analyze datasets with Python.",
                work_mode=WorkMode.REMOTE,
                skills="Python, SQL",
                deadline=today + timedelta(days=2),
            )
            self.add_job(
                company,
                "On-site Product Engineer",
                job_type=JobType.FULL_TIME,
                work_mode=WorkMode.ON_SITE,
                skills="Node.js, SQL",
                compensation="₹9.5 LPA",
            )
            self.add_job(
                company,
                "Expired Internship",
                deadline=today - timedelta(days=1),
            )
            self.add_job(company, "Inactive Internship", is_active=False)
            self.add_job(pending_company, "Unapproved Secret Role")
            db.session.commit()

        response = self.client.get("/auth/jobs")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Frontend Intern", response.data)
        self.assertIn(b"Remote Data Internship", response.data)
        self.assertIn(b"On-site Product Engineer", response.data)
        self.assertNotIn(b"Expired Internship", response.data)
        self.assertNotIn(b"Inactive Internship", response.data)
        self.assertNotIn(b"Unapproved Secret Role", response.data)

        filtered = self.client.get(
            "/auth/jobs?filters_applied=1&job_type=internship&work_mode=remote"
        )
        self.assertIn(b"Remote Data Internship", filtered.data)
        self.assertNotIn(b"Frontend Intern", filtered.data)
        self.assertNotIn(b"On-site Product Engineer", filtered.data)

        searched = self.client.get("/auth/jobs?q=typescript")
        self.assertIn(b"Frontend Intern", searched.data)
        self.assertNotIn(b"Remote Data Internship", searched.data)

    def test_sorting_and_pagination_preserve_open_job_filters(self):
        today = date.today()
        with self.app.app_context():
            company = self.add_company("Sort Labs")
            self.add_job(
                company,
                "Staff Engineer",
                job_type=JobType.FULL_TIME,
                compensation="₹9.5 LPA",
                deadline=today + timedelta(days=9),
            )
            self.add_job(
                company,
                "Backend Internship",
                compensation="₹35,000/month",
                deadline=today + timedelta(days=4),
            )
            self.add_job(
                company,
                "Closing Today",
                compensation="₹25,000/month",
                deadline=today,
            )
            self.add_job(company, "No Deadline Role", deadline=None)
            for number in range(4):
                self.add_job(company, f"Sample Role {number}", deadline=today + timedelta(days=12))
            self.add_job(company, "Closed Role", deadline=today - timedelta(days=1))
            db.session.commit()

        pay_sorted = self.client.get("/auth/jobs?sort=pay")
        self.assertLess(pay_sorted.data.index(b"Staff Engineer"), pay_sorted.data.index(b"Backend Internship"))

        closing_sorted = self.client.get("/auth/jobs?sort=closing")
        self.assertIn(b"Closing Today", closing_sorted.data)
        closing_page_two = self.client.get("/auth/jobs?sort=closing&page=2")
        self.assertIn(b"No Deadline Role", closing_page_two.data)

        first_page = self.client.get("/auth/jobs")
        self.assertIn(b"Showing 1", first_page.data)
        self.assertIn(b"of 8 open jobs", first_page.data)
        self.assertIn(b"Next", first_page.data)

        second_page = self.client.get("/auth/jobs?page=2")
        self.assertIn(b"Showing 7", second_page.data)
        self.assertEqual(second_page.data.count(b'class="search-job-card"'), 2)

    def test_save_button_toggles_saved_job_and_rejects_closed_or_unapproved_jobs(self):
        today = date.today()
        with self.app.app_context():
            company = self.add_company("Save Labs")
            pending_company = self.add_company("Unverified Labs", approved=False)
            open_job = self.add_job(company, "Open Python Intern", deadline=today + timedelta(days=3))
            expired_job = self.add_job(company, "Expired Python Intern", deadline=today - timedelta(days=1))
            hidden_job = self.add_job(pending_company, "Unapproved Python Intern")
            db.session.commit()
            open_job_id = open_job.id
            expired_job_id = expired_job.id
            hidden_job_id = hidden_job.id

        saved = self.client.post(
            f"/auth/jobs/{open_job_id}/save",
            data={
                "q": "Python",
                "sort": "closing",
                "page": "1",
                "filters_applied": "1",
                "job_type": "internship",
                "work_mode": "remote",
            },
        )
        self.assertEqual(saved.status_code, 302)
        self.assertIn("filters_applied=1", saved.headers["Location"])
        self.assertIn("q=Python", saved.headers["Location"])
        with self.app.app_context():
            self.assertEqual(SavedJob.query.count(), 1)

        listing = self.client.get("/auth/jobs")
        self.assertIn(b"Remove Open Python Intern from saved jobs", listing.data)
        self.client.post(f"/auth/jobs/{open_job_id}/save", data={})
        with self.app.app_context():
            self.assertEqual(SavedJob.query.count(), 0)

        self.app.config["WTF_CSRF_ENABLED"] = True
        csrf_rejected = self.client.post(f"/auth/jobs/{open_job_id}/save", data={})
        self.assertEqual(csrf_rejected.status_code, 400)
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.assertEqual(self.client.post(f"/auth/jobs/{expired_job_id}/save").status_code, 404)
        self.assertEqual(self.client.post(f"/auth/jobs/{hidden_job_id}/save").status_code, 404)

    def test_no_results_state_and_sample_data_command(self):
        no_results = self.client.get("/auth/jobs?q=no-such-opening")
        self.assertIn(b"No matching jobs found", no_results.data)

        runner = self.app.test_cli_runner()
        first_seed = runner.invoke(args=["seed-sample-data"])
        self.assertEqual(first_seed.exit_code, 0, first_seed.output)
        second_seed = runner.invoke(args=["seed-sample-data"])
        self.assertEqual(second_seed.exit_code, 0, second_seed.output)

        with self.app.app_context():
            self.assertEqual(Company.query.filter_by(is_verified=True).count(), 3)
            self.assertEqual(Job.query.count(), 8)
            self.assertEqual(Job.query.filter_by(is_active=True).count(), 8)
            self.assertEqual(User.query.filter_by(role=UserRole.RECRUITER).count(), 3)


if __name__ == "__main__":
    unittest.main()
