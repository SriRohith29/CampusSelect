import unittest
from datetime import date, timedelta

from campushire import create_app
from campushire.extensions import db
from campushire.models import (
    Application,
    ApplicationStatusHistory,
    Company,
    Job,
    JobReport,
    JobType,
    SavedJob,
    Student,
    User,
    UserRole,
    WorkMode,
)


class JobDetailsTests(unittest.TestCase):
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
            recruiter = User(email="recruiter@example.test", role=UserRole.RECRUITER)
            recruiter.set_password("unused-password")
            recruiter.company = Company(
                name="Verified Labs",
                location="Bengaluru",
                is_verified=True,
            )
            job = Job(
                company=recruiter.company,
                title="Frontend Engineering Intern",
                description="Build accessible React experiences with the product team.",
                location="Bengaluru",
                job_type=JobType.INTERNSHIP,
                work_mode=WorkMode.HYBRID,
                skills="React, TypeScript, Git",
                compensation="₹35,000/month",
                deadline=date.today() + timedelta(days=5),
            )
            db.session.add_all([student_user, recruiter])
            db.session.commit()
            self.job_id = job.id
        self.client.post(
            "/auth/login",
            data={"email": "student@example.test", "password": "secure-password-123"},
        )

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    def test_details_show_job_content_and_all_actions(self):
        response = self.client.get(f"/auth/jobs/{self.job_id}")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Frontend Engineering Intern", response.data)
        self.assertIn(b"Role description", response.data)
        self.assertIn(b"Required skills", response.data)
        self.assertIn(b"Apply now", response.data)
        self.assertIn(b"Save", response.data)
        self.assertIn(b"Report", response.data)
        self.assertIn(b'id="application-resume-url"', response.data)
        self.assertIn(b'required', response.data)

    def test_application_requires_valid_resume_and_shows_applied_state(self):
        missing_resume = self.client.post(f"/auth/jobs/{self.job_id}/apply", data={})
        self.assertEqual(missing_resume.status_code, 200)
        self.assertIn(b"Add a link to your resume", missing_resume.data)
        with self.app.app_context():
            self.assertEqual(Application.query.count(), 0)

        invalid_resume = self.client.post(
            f"/auth/jobs/{self.job_id}/apply",
            data={"resume_url": "javascript:alert(1)"},
        )
        self.assertEqual(invalid_resume.status_code, 200)
        self.assertIn(b"valid http or https resume link", invalid_resume.data)

        submitted = self.client.post(
            f"/auth/jobs/{self.job_id}/apply",
            data={"resume_url": "https://files.example.test/jordan-resume.pdf"},
        )
        self.assertEqual(submitted.status_code, 302)
        with self.app.app_context():
            application = Application.query.one()
            self.assertEqual(
                application.resume_url,
                "https://files.example.test/jordan-resume.pdf",
            )
            status_event = ApplicationStatusHistory.query.one()
            self.assertEqual(status_event.status, application.status)
            self.assertEqual(status_event.application_id, application.id)
            self.assertEqual(application.student.user.email, "student@example.test")
            self.assertEqual(
                application.student.resume_url,
                "https://files.example.test/jordan-resume.pdf",
            )

        details = self.client.get(f"/auth/jobs/{self.job_id}")
        self.assertIn(b"Applied", details.data)
        self.assertNotIn(b"Apply now", details.data)

        duplicate = self.client.post(
            f"/auth/jobs/{self.job_id}/apply",
            data={"resume_url": "https://files.example.test/another-resume.pdf"},
            follow_redirects=True,
        )
        self.assertIn(b"already applied", duplicate.data)
        with self.app.app_context():
            self.assertEqual(Application.query.count(), 1)

    def test_deadline_is_inclusive_and_closed_jobs_cannot_be_applied_to(self):
        with self.app.app_context():
            job = db.session.get(Job, self.job_id)
            job.deadline = date.today()
            db.session.commit()

        submitted_on_deadline = self.client.post(
            f"/auth/jobs/{self.job_id}/apply",
            data={"resume_url": "https://files.example.test/jordan-resume.pdf"},
        )
        self.assertEqual(submitted_on_deadline.status_code, 302)

        with self.app.app_context():
            job = Job(
                company_id=db.session.get(Job, self.job_id).company_id,
                title="Expired Internship",
                description="This role has closed.",
                deadline=date.today() - timedelta(days=1),
            )
            db.session.add(job)
            db.session.commit()
            closed_job_id = job.id

        closed_details = self.client.get(f"/auth/jobs/{closed_job_id}")
        self.assertIn(b"Closed", closed_details.data)
        self.assertNotIn(b"Apply now", closed_details.data)

        late_application = self.client.post(
            f"/auth/jobs/{closed_job_id}/apply",
            data={"resume_url": "https://files.example.test/jordan-resume.pdf"},
            follow_redirects=True,
        )
        self.assertIn(b"Applications are closed", late_application.data)
        with self.app.app_context():
            self.assertEqual(Application.query.count(), 1)

    def test_save_from_details_returns_to_details_and_toggles(self):
        saved = self.client.post(
            f"/auth/jobs/{self.job_id}/save",
            data={"return_to": "details"},
        )
        self.assertEqual(saved.status_code, 302)
        self.assertEqual(saved.headers["Location"], f"/auth/jobs/{self.job_id}")
        with self.app.app_context():
            self.assertEqual(SavedJob.query.count(), 1)

        details = self.client.get(f"/auth/jobs/{self.job_id}")
        self.assertIn(b"Saved", details.data)

        self.client.post(f"/auth/jobs/{self.job_id}/save", data={"return_to": "details"})
        with self.app.app_context():
            self.assertEqual(SavedJob.query.count(), 0)

    def test_report_is_stored_once_and_acknowledged(self):
        submitted = self.client.post(
            f"/auth/jobs/{self.job_id}/report",
            data={
                "reason": "misleading",
                "details": "The listed location does not match the role.",
            },
        )
        self.assertEqual(submitted.status_code, 302)
        with self.app.app_context():
            report = JobReport.query.one()
            self.assertEqual(report.reason, "misleading")
            self.assertEqual(report.details, "The listed location does not match the role.")

        details = self.client.get(f"/auth/jobs/{self.job_id}")
        self.assertIn(b"Reported", details.data)
        self.assertNotIn(b'data-open-dialog="report-dialog"', details.data)

        duplicate = self.client.post(
            f"/auth/jobs/{self.job_id}/report",
            data={"reason": "other"},
            follow_redirects=True,
        )
        self.assertIn(b"already reported", duplicate.data)
        with self.app.app_context():
            self.assertEqual(JobReport.query.count(), 1)

    def test_unverified_jobs_are_hidden_and_csrf_protects_actions(self):
        with self.app.app_context():
            company = db.session.get(Job, self.job_id).company
            company.is_verified = False
            db.session.commit()

        self.assertEqual(self.client.get(f"/auth/jobs/{self.job_id}").status_code, 404)
        self.assertEqual(self.client.post(f"/auth/jobs/{self.job_id}/apply").status_code, 404)
        self.assertEqual(self.client.post(f"/auth/jobs/{self.job_id}/report").status_code, 404)

        csrf_app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": True,
            }
        )
        csrf_response = csrf_app.test_client().post(
            f"/auth/jobs/{self.job_id}/apply",
            data={"resume_url": "https://files.example.test/resume.pdf"},
        )
        self.assertEqual(csrf_response.status_code, 400)
        with csrf_app.app_context():
            db.engine.dispose()


if __name__ == "__main__":
    unittest.main()
