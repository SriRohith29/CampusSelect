from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateField,
    FileField,
    IntegerField,
    PasswordField,
    RadioField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.fields.choices import SelectChoice
from wtforms.validators import (
    DataRequired,
    EqualTo,
    Length,
    NumberRange,
    Optional,
    Regexp,
    URL,
)


class LoginForm(FlaskForm):
    email = StringField(
        "Email",
        validators=[
            DataRequired(message="Enter your email address."),
            Length(max=255),
            Regexp(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", message="Enter a valid email address."),
        ],
        render_kw={"type": "email"},
    )
    password = PasswordField("Password", validators=[DataRequired(message="Enter your password.")])
    submit = SubmitField("Sign in")


class RegistrationForm(FlaskForm):
    role = RadioField(
        "I am registering as",
        choices=[SelectChoice("student", "Student"), SelectChoice("recruiter", "Recruiter")],
        validators=[DataRequired(message="Choose Student or Recruiter.")],
        default="student",
    )
    full_name = StringField(
        "Full name",
        validators=[DataRequired(message="Enter your name."), Length(max=200)],
    )
    email = StringField(
        "Email",
        validators=[
            DataRequired(message="Enter your email address."),
            Length(max=255),
            Regexp(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", message="Enter a valid email address."),
        ],
        render_kw={"type": "email"},
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Create a password."),
            Length(min=8, max=128, message="Use a password between 8 and 128 characters."),
        ],
    )
    terms = BooleanField(
        "I agree to the Terms of Service and Privacy Policy.",
        validators=[DataRequired(message="You must accept the Terms of Service and Privacy Policy.")],
    )
    submit = SubmitField("Create account")


class JobApplicationForm(FlaskForm):
    resume_url = StringField(
        "Resume link",
        validators=[
            Optional(),
            Length(max=2048, message="Resume links must be 2048 characters or fewer."),
            URL(
                schemes=["http", "https"],
                message="Enter a valid http or https resume link.",
            ),
        ],
        render_kw={"type": "url", "autocomplete": "url"},
    )
    submit = SubmitField("Submit application")


class JobReportForm(FlaskForm):
    reason = SelectField(
        "Reason for reporting",
        choices=[
            SelectChoice("misleading", "Misleading or inaccurate information"),
            SelectChoice("scam", "Suspicious or fraudulent"),
            SelectChoice("discriminatory", "Discriminatory or inappropriate"),
            SelectChoice("duplicate", "Duplicate listing"),
            SelectChoice("other", "Other"),
        ],
        validators=[DataRequired(message="Choose a reason for reporting this job.")],
    )
    details = TextAreaField(
        "Additional details",
        validators=[Length(max=2000, message="Details must be 2000 characters or fewer.")],
    )
    submit = SubmitField("Submit report")


class StudentProfileForm(FlaskForm):
    full_name = StringField(
        "Full name",
        validators=[DataRequired(message="Enter your name."), Length(max=160)],
    )
    university = StringField("University", validators=[Optional(), Length(max=200)])
    major = StringField("Major", validators=[Optional(), Length(max=160)])
    graduation_year = IntegerField(
        "Graduation year",
        validators=[Optional(), NumberRange(min=1950, max=2100)],
    )
    bio = TextAreaField("About me", validators=[Optional(), Length(max=2000)])
    skills = TextAreaField(
        "Skills",
        validators=[Optional(), Length(max=2000)],
        description="Separate skills with commas.",
    )
    resume_url = StringField(
        "Resume link for applications",
        validators=[
            Optional(),
            Length(max=2048),
            URL(schemes=["http", "https"], message="Enter a valid http or https link."),
        ],
        render_kw={"type": "url"},
    )


class StudentProjectForm(FlaskForm):
    title = StringField(
        "Project name",
        validators=[DataRequired(message="Enter a project name."), Length(max=160)],
    )
    description = TextAreaField("Description", validators=[Optional(), Length(max=2000)])
    technologies = StringField("Technologies", validators=[Optional(), Length(max=250)])
    project_url = StringField(
        "Project link",
        validators=[
            Optional(),
            Length(max=2048),
            URL(schemes=["http", "https"], message="Enter a valid http or https link."),
        ],
        render_kw={"type": "url"},
    )


class StudentLinkForm(FlaskForm):
    label = StringField(
        "Link name",
        validators=[DataRequired(message="Enter a name for this link."), Length(max=80)],
    )
    url = StringField(
        "URL",
        validators=[
            DataRequired(message="Enter a link URL."),
            Length(max=2048),
            URL(schemes=["http", "https"], message="Enter a valid http or https link."),
        ],
        render_kw={"type": "url"},
    )


class PasswordChangeForm(FlaskForm):
    current_password = PasswordField(
        "Current password",
        validators=[DataRequired(message="Enter your current password.")],
    )
    new_password = PasswordField(
        "New password",
        validators=[
            DataRequired(message="Enter a new password."),
            Length(min=8, max=128, message="Use a password between 8 and 128 characters."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[
            DataRequired(message="Confirm your new password."),
            EqualTo("new_password", message="The new passwords do not match."),
        ],
    )


class DeleteAccountForm(FlaskForm):
    current_password = PasswordField(
        "Current password",
        validators=[DataRequired(message="Enter your current password to delete your account.")],
    )
    confirmation = StringField(
        "Type DELETE to confirm",
        validators=[DataRequired(message='Type "DELETE" to confirm account deletion.')],
    )


class ResumeUploadForm(FlaskForm):
    resume = FileField("PDF resume")


class CompanyProfileForm(FlaskForm):
    name = StringField(
        "Company name",
        validators=[DataRequired(message="Enter the company name."), Length(max=200)],
    )
    website = StringField(
        "Company website",
        validators=[
            Optional(),
            Length(max=2048),
            URL(schemes=["http", "https"], message="Enter a valid http or https website."),
        ],
        render_kw={"type": "url"},
    )
    industry = StringField("Industry", validators=[Optional(), Length(max=160)])
    location = StringField("Headquarters", validators=[Optional(), Length(max=200)])
    description = TextAreaField("About the company", validators=[Optional(), Length(max=3000)])


class JobForm(FlaskForm):
    title = StringField(
        "Job title",
        validators=[DataRequired(message="Enter a job title."), Length(max=200)],
    )
    job_type = SelectField(
        "Type",
        choices=[
            SelectChoice("internship", "Internship"),
            SelectChoice("full-time", "Full-time"),
        ],
        validators=[DataRequired(message="Choose a job type.")],
        default="internship",
    )
    work_mode = SelectField(
        "Work mode",
        choices=[
            SelectChoice("hybrid", "Hybrid"),
            SelectChoice("remote", "Remote"),
            SelectChoice("on-site", "On-site"),
        ],
        validators=[DataRequired(message="Choose a work mode.")],
        default="hybrid",
    )
    location = StringField("Location", validators=[Optional(), Length(max=200)])
    compensation = StringField("Pay (Stipend / CTC)", validators=[Optional(), Length(max=120)])
    skills = StringField("Required skills", validators=[Optional(), Length(max=1000)])
    deadline = DateField("Application deadline", validators=[Optional()], format="%Y-%m-%d")
    eligibility = TextAreaField("Eligibility", validators=[Optional(), Length(max=2000)])
    description = TextAreaField(
        "Description",
        validators=[
            DataRequired(message="Describe the role."),
            Length(max=20000, message="Description must be 20000 characters or fewer."),
        ],
    )


class ApplicationStatusForm(FlaskForm):
    status = SelectField(
        "Application status",
        choices=[
            SelectChoice("submitted", "Applied"),
            SelectChoice("reviewing", "In review"),
            SelectChoice("shortlisted", "Shortlisted"),
            SelectChoice("interview", "Interview"),
            SelectChoice("selected", "Selected"),
            SelectChoice("rejected", "Rejected"),
        ],
        validators=[DataRequired(message="Choose an application status.")],
    )


class AdminCompanyReviewForm(FlaskForm):
    decision = SelectField(
        "Company decision",
        choices=[
            SelectChoice("approve", "Approve"),
            SelectChoice("reject", "Reject"),
        ],
        validators=[DataRequired(message="Choose a company decision.")],
    )


class AdminReportActionForm(FlaskForm):
    action = SelectField(
        "Report action",
        choices=[
            SelectChoice("dismiss", "Dismiss"),
            SelectChoice("remove", "Remove listing"),
        ],
        validators=[DataRequired(message="Choose a report action.")],
    )


class AdminUserActionForm(FlaskForm):
    action = SelectField(
        "User action",
        choices=[
            SelectChoice("block", "Block"),
            SelectChoice("unblock", "Unblock"),
        ],
        validators=[DataRequired(message="Choose a user action.")],
    )
