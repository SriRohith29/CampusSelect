import unittest
from datetime import date, timedelta

from campushire import create_app
from campushire.extensions import db
from campushire.models import (
    Application,
    ApplicationStatus,
    Company,
    Job,
    SavedJob,
    Student,
    User,
    UserRole,
)


class StudentDashboardTests(unittest.TestCase):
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

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    def create_student(self, email, skills=None, complete_profile=False):
        user = User(email=email, role=UserRole.STUDENT)
        user.set_password("secure-password-123")
        student = Student(
            user=user,
            full_name="Riya Patel",
            skills=skills,
            university="North Campus University" if complete_profile else None,
            major="Computer Science" if complete_profile else None,
            graduation_year=2027 if complete_profile else None,
            bio="Computer science student" if complete_profile else None,
            resume_url="https://example.test/riya-resume" if complete_profile else None,
        )
        db.session.add(user)
        db.session.flush()
        return student

    def add_company(self, name="Acme Labs"):
        user = User(email=f"recruiter-{name.replace(' ', '-')}@example.test", role=UserRole.RECRUITER)
        user.set_password("secure-password-123")
        company = Company(user=user, name=name, is_verified=True)
        db.session.add(user)
        db.session.flush()
        return company

    def sign_in(self, email):
        return self.client.post(
            "/auth/login",
            data={"email": email, "password": "secure-password-123"},
        )

    def test_dashboard_uses_student_data_and_ranks_skill_matches(self):
        today = date.today()
        with self.app.app_context():
            student = self.create_student(
                "riya@example.test", skills="Python, React", complete_profile=True
            )
            other_student = self.create_student("other@example.test", skills="SQL")
            company = self.add_company()
            python_react_job = Job(
                company=company,
                title="Python and React Intern",
                description="Build useful applications with Python and React.",
                location="Bengaluru",
                compensation="₹35,000/month",
                deadline=today + timedelta(days=2),
            )
            quality_job = Job(
                company=company,
                title="Quality Assurance Intern",
                description="Test web products and document issues.",
                deadline=today + timedelta(days=3),
            )
            later_job = Job(
                company=company,
                title="Python Platform Engineer",
                description="Build backend services with Python.",
                deadline=today + timedelta(days=8),
            )
            expired_job = Job(
                company=company,
                title="Closed Python Role",
                description="Python opening whose deadline passed.",
                deadline=today - timedelta(days=1),
            )
            paused_job = Job(
                company=company,
                title="Paused React Role",
                description="React role currently paused.",
                deadline=today + timedelta(days=1),
                is_active=False,
            )
            db.session.add_all(
                [python_react_job, quality_job, later_job, expired_job, paused_job]
            )
            db.session.flush()
            db.session.add_all(
                [
                    Application(
                        student=student,
                        job=quality_job,
                        status=ApplicationStatus.SHORTLISTED,
                    ),
                    Application(student=other_student, job=python_react_job),
                ]
            )
            db.session.add_all(
                [
                    SavedJob(student=student, job=python_react_job),
                    SavedJob(student=other_student, job=quality_job),
                ]
            )
            db.session.commit()

        self.sign_in("riya@example.test")
        response = self.client.get("/auth/student")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Good ", response.data)
        self.assertIn(b"Riya", response.data)
        self.assertIn(b"100%", response.data)
        self.assertIn(b'id="application-count">1', response.data)
        self.assertIn(b'id="shortlisted-count">1', response.data)
        self.assertIn(b'id="saved-count">1', response.data)
        self.assertIn(b"Python and React Intern", response.data)
        self.assertIn(b"100% match", response.data)
        self.assertIn(b"Quality Assurance Intern", response.data)
        self.assertNotIn(b"Closed Python Role", response.data)
        self.assertNotIn(b"Paused React Role", response.data)

    def test_search_is_database_backed_and_escapes_wildcards(self):
        today = date.today()
        with self.app.app_context():
            self.create_student("searcher@example.test", skills="Python")
            company = self.add_company()
            db.session.add(
                Job(
                    company=company,
                    title="Python Intern",
                    description="Build tools with Python.",
                    deadline=today + timedelta(days=4),
                )
            )
            db.session.commit()

        self.sign_in("searcher@example.test")
        response = self.client.get("/auth/student?q=acme")
        self.assertIn(b"Results for", response.data)
        self.assertIn(b"Python Intern", response.data)

        wildcard_response = self.client.get("/auth/student?q=%25")
        self.assertIn(b"No openings found", wildcard_response.data)

    def test_empty_profile_and_job_lists_show_empty_states(self):
        with self.app.app_context():
            self.create_student("empty@example.test")
            db.session.commit()

        self.sign_in("empty@example.test")
        response = self.client.get("/auth/student")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"14%", response.data)
        self.assertIn(b'id="application-count">0', response.data)
        self.assertIn(b'id="saved-count">0', response.data)
        self.assertIn(b"Add skills to get recommendations", response.data)
        self.assertIn(b"No active openings close in the next 7 days", response.data)


if __name__ == "__main__":
    unittest.main()
