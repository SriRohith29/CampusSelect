import unittest
from datetime import datetime, timezone

from campushire import create_app
from campushire.extensions import db
from campushire.models import (
    Application,
    ApplicationStatus,
    ApplicationStatusHistory,
    Company,
    Job,
    Student,
    User,
    UserRole,
)


class MyApplicationsTests(unittest.TestCase):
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
            self.student = self.create_student("student@example.test", "Jordan Lee")
            self.other_student = self.create_student(
                "other-student@example.test", "Taylor Kim"
            )
            recruiter = User(email="recruiter@example.test", role=UserRole.RECRUITER)
            recruiter.set_password("unused-password")
            recruiter.company = Company(
                name="Verified Labs",
                location="Bengaluru",
                is_verified=True,
            )
            db.session.add(recruiter)
            db.session.commit()
            self.student_id = self.student.id
            self.other_student_id = self.other_student.id
        self.client.post(
            "/auth/login",
            data={"email": "student@example.test", "password": "secure-password-123"},
        )

    def create_student(self, email, name):
        user = User(email=email, role=UserRole.STUDENT)
        user.set_password("secure-password-123")
        user.student = Student(full_name=name)
        db.session.add(user)
        db.session.flush()
        return user.student

    def create_application(self, student_id, title, status, applied_at, events=()):
        company = Company.query.filter_by(name="Verified Labs").one()
        job = Job(
            company_id=company.id,
            title=title,
            description="A test position.",
        )
        db.session.add(job)
        db.session.flush()
        application = Application(
            student_id=student_id,
            job_id=job.id,
            status=status,
            applied_at=applied_at,
        )
        db.session.add(application)
        db.session.flush()
        for event_status, changed_at, note in events:
            db.session.add(
                ApplicationStatusHistory(
                    application_id=application.id,
                    status=event_status,
                    changed_at=changed_at,
                    note=note,
                )
            )
        db.session.flush()
        return application

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    def test_students_only_see_their_own_applications(self):
        with self.app.app_context():
            own_application = self.create_application(
                self.student_id,
                "Jordan's Frontend Role",
                ApplicationStatus.SUBMITTED,
                datetime(2026, 12, 4, tzinfo=timezone.utc),
            )
            private_application = self.create_application(
                self.other_student_id,
                "Taylor's Private Role",
                ApplicationStatus.INTERVIEW,
                datetime(2026, 12, 5, tzinfo=timezone.utc),
            )
            db.session.commit()
            own_application_id = own_application.id
            private_application_id = private_application.id

        response = self.client.get("/auth/applications")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Jordan&#39;s Frontend Role", response.data)
        self.assertNotIn(b"Taylor&#39;s Private Role", response.data)

        own_selected = self.client.get(f"/auth/applications?selected={own_application_id}")
        self.assertEqual(own_selected.status_code, 200)
        private_selected = self.client.get(
            f"/auth/applications?selected={private_application_id}"
        )
        self.assertEqual(private_selected.status_code, 404)

    def test_status_filters_and_counts_are_scoped_to_current_student(self):
        with self.app.app_context():
            self.create_application(
                self.student_id,
                "Submitted Role",
                ApplicationStatus.SUBMITTED,
                datetime(2026, 12, 4, tzinfo=timezone.utc),
            )
            self.create_application(
                self.student_id,
                "Shortlisted Role",
                ApplicationStatus.SHORTLISTED,
                datetime(2026, 12, 5, tzinfo=timezone.utc),
            )
            self.create_application(
                self.other_student_id,
                "Other Student Shortlist",
                ApplicationStatus.SHORTLISTED,
                datetime(2026, 12, 6, tzinfo=timezone.utc),
            )
            db.session.commit()

        filtered = self.client.get("/auth/applications?status=shortlisted")
        self.assertEqual(filtered.status_code, 200)
        self.assertIn(b"Shortlisted Role", filtered.data)
        self.assertNotIn(b"Submitted Role", filtered.data)
        self.assertNotIn(b"Other Student Shortlist", filtered.data)
        self.assertIn(b"All <span>2</span>", filtered.data)
        self.assertEqual(self.client.get("/auth/applications?status=unknown").status_code, 400)

    def test_timeline_uses_saved_status_dates_in_chronological_order(self):
        with self.app.app_context():
            self.create_application(
                self.student_id,
                "Interview Stage Role",
                ApplicationStatus.INTERVIEW,
                datetime(2026, 12, 4, tzinfo=timezone.utc),
                events=[
                    (
                        ApplicationStatus.SUBMITTED,
                        datetime(2026, 12, 4, tzinfo=timezone.utc),
                        "Application submitted",
                    ),
                    (
                        ApplicationStatus.SHORTLISTED,
                        datetime(2026, 12, 7, tzinfo=timezone.utc),
                        "Profile reviewed",
                    ),
                    (
                        ApplicationStatus.INTERVIEW,
                        datetime(2026, 12, 9, tzinfo=timezone.utc),
                        "Interview scheduled",
                    ),
                ],
            )
            db.session.commit()

        response = self.client.get("/auth/applications")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Status timeline", response.data)
        self.assertIn(b"04 Dec 2026", response.data)
        self.assertIn(b"07 Dec 2026", response.data)
        self.assertIn(b"09 Dec 2026", response.data)
        self.assertLess(
            response.data.index(b"04 Dec 2026"),
            response.data.index(b"07 Dec 2026"),
        )
        self.assertLess(
            response.data.index(b"07 Dec 2026"),
            response.data.index(b"09 Dec 2026"),
        )

    def test_missing_legacy_status_date_is_not_fabricated(self):
        with self.app.app_context():
            self.create_application(
                self.student_id,
                "Legacy Selected Role",
                ApplicationStatus.SELECTED,
                datetime(2026, 12, 4, tzinfo=timezone.utc),
            )
            db.session.commit()

        response = self.client.get("/auth/applications")
        self.assertIn(b"Application submitted", response.data)
        self.assertIn(b"No status change date has been recorded.", response.data)
        self.assertIn(b"Date not recorded", response.data)

    def test_empty_states_and_role_guard(self):
        empty = self.client.get("/auth/applications")
        self.assertIn(b"No applications yet", empty.data)

        with self.app.app_context():
            recruiter = User.query.filter_by(role=UserRole.RECRUITER).one()
            email = recruiter.email
            password = "unused-password"
        self.client.post("/auth/logout")
        self.client.post("/auth/login", data={"email": email, "password": password})
        self.assertEqual(self.client.get("/auth/applications").status_code, 403)


if __name__ == "__main__":
    unittest.main()
