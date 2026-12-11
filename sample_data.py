import secrets
from datetime import date, timedelta

import click

from .extensions import db
from .models import Company, CompanyApprovalStatus, Job, JobType, User, UserRole, WorkMode


def seed_sample_data():
    today = date.today()
    sample_companies = [
        {
            "name": "Northstar Payments",
            "email": "sample-recruiter-northstar@example.test",
            "industry": "Financial technology",
            "location": "Bengaluru",
            "jobs": [
                {
                    "title": "Frontend Engineering Intern",
                    "description": "Build accessible payment experiences with React, TypeScript, and Tailwind CSS.",
                    "location": "Bengaluru",
                    "job_type": JobType.INTERNSHIP,
                    "work_mode": WorkMode.HYBRID,
                    "skills": "React, TypeScript, Tailwind CSS",
                    "compensation": "₹35,000/month",
                    "deadline": today + timedelta(days=12),
                },
                {
                    "title": "Associate Product Engineer",
                    "description": "Ship product features using Node.js, SQL, and REST APIs.",
                    "location": "Chennai",
                    "job_type": JobType.FULL_TIME,
                    "work_mode": WorkMode.ON_SITE,
                    "skills": "Node.js, SQL, REST APIs",
                    "compensation": "₹9.5 LPA",
                    "deadline": today + timedelta(days=18),
                },
                {
                    "title": "Data Science Intern",
                    "description": "Explore transaction data with Python, Pandas, and machine learning.",
                    "location": "Remote",
                    "job_type": JobType.INTERNSHIP,
                    "work_mode": WorkMode.REMOTE,
                    "skills": "Python, Pandas, Machine Learning",
                    "compensation": "₹40,000/month",
                    "deadline": today + timedelta(days=5),
                },
            ],
        },
        {
            "name": "Brightpath Software",
            "email": "sample-recruiter-brightpath@example.test",
            "industry": "Software",
            "location": "Pune",
            "jobs": [
                {
                    "title": "Python Backend Intern",
                    "description": "Help build reliable services with Python, Flask, and PostgreSQL.",
                    "location": "Remote",
                    "job_type": JobType.INTERNSHIP,
                    "work_mode": WorkMode.REMOTE,
                    "skills": "Python, Flask, PostgreSQL",
                    "compensation": "₹32,000/month",
                    "deadline": today + timedelta(days=2),
                },
                {
                    "title": "QA Automation Engineer",
                    "description": "Create browser tests with Playwright, Python, and CI/CD tooling.",
                    "location": "Pune",
                    "job_type": JobType.FULL_TIME,
                    "work_mode": WorkMode.HYBRID,
                    "skills": "Playwright, Python, CI/CD",
                    "compensation": "₹7.5 LPA",
                    "deadline": today + timedelta(days=21),
                },
                {
                    "title": "Cloud Platform Engineer",
                    "description": "Operate production services using AWS, Kubernetes, and Python.",
                    "location": "Hyderabad",
                    "job_type": JobType.FULL_TIME,
                    "work_mode": WorkMode.ON_SITE,
                    "skills": "AWS, Kubernetes, Python",
                    "compensation": "₹12 LPA",
                    "deadline": today + timedelta(days=8),
                },
            ],
        },
        {
            "name": "Orbit Design Studio",
            "email": "sample-recruiter-orbit@example.test",
            "industry": "Product design",
            "location": "Mumbai",
            "jobs": [
                {
                    "title": "Product Design Intern",
                    "description": "Prototype clear product flows with Figma, research, and usability testing.",
                    "location": "Mumbai",
                    "job_type": JobType.INTERNSHIP,
                    "work_mode": WorkMode.HYBRID,
                    "skills": "Figma, Prototyping, User Research",
                    "compensation": "₹30,000/month",
                    "deadline": today + timedelta(days=4),
                },
                {
                    "title": "UX Research Intern",
                    "description": "Plan interviews and synthesize user research into product insights.",
                    "location": "Remote",
                    "job_type": JobType.INTERNSHIP,
                    "work_mode": WorkMode.REMOTE,
                    "skills": "User Research, Interviews, Prototyping",
                    "compensation": "₹28,000/month",
                    "deadline": None,
                },
            ],
        },
    ]

    seeded_jobs = 0
    for company_data in sample_companies:
        user = db.session.execute(
            db.select(User).filter_by(email=company_data["email"])
        ).scalar_one_or_none()
        if user is None:
            user = User(email=company_data["email"], role=UserRole.RECRUITER)
            user.set_password(secrets.token_urlsafe(32))
            user.company = Company(
                name=company_data["name"],
                industry=company_data["industry"],
                location=company_data["location"],
                is_verified=True,
                approval_status=CompanyApprovalStatus.APPROVED,
            )
            db.session.add(user)
            db.session.flush()
        elif (
            user.role is not UserRole.RECRUITER
            or user.company is None
            or user.company.name != company_data["name"]
        ):
            raise click.ClickException(
                f"Sample recruiter account conflicts with existing data: {company_data['email']}"
            )

        company = user.company
        company.is_verified = True
        company.approval_status = CompanyApprovalStatus.APPROVED
        for job_data in company_data["jobs"]:
            job = db.session.execute(
                db.select(Job).filter_by(company_id=company.id, title=job_data["title"])
            ).scalar_one_or_none()
            if job is None:
                job = Job(company=company, title=job_data["title"])
                db.session.add(job)
            for field, value in job_data.items():
                setattr(job, field, value)
            job.is_active = True
            seeded_jobs += 1

    db.session.commit()
    return seeded_jobs
