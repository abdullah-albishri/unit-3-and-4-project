"""Forms for logging in, signing up, joining by invitation and managing the team."""

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User

from .models import Department, Employee, Invitation


class LoginForm(AuthenticationForm):
    """Django's login form, but with the email as the username and Arabic messages."""

    # Users log in with their email (we store the email as the username)
    username = forms.EmailField(
        label="الإيميل",
        widget=forms.EmailInput(attrs={"dir": "ltr", "autofocus": True, "autocomplete": "email"}),
    )
    password = forms.CharField(
        label="كلمة المرور",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    error_messages = {
        "invalid_login": "الإيميل أو كلمة المرور غير صحيحة.",
        "inactive": "هذا الحساب موقوف. تواصل مع مدير شركتك.",
    }

    def clean_username(self):
        # " Ali@Test.com " -> "ali@test.com", to match how it was saved at sign-up
        return self.cleaned_data["username"].strip().lower()


# =============================================================================
# New password (shared by company sign-up and joining by invitation)
# =============================================================================

class NewPasswordMixin(forms.Form):
    """
    Adds full_name, password and password2, and checks that the passwords
    match and pass Django's password validators (settings.AUTH_PASSWORD_VALIDATORS).
    """

    full_name = forms.CharField(
        label="اسمك الكامل", max_length=150, widget=forms.TextInput(attrs={"autocomplete": "name"})
    )
    password = forms.CharField(
        label="كلمة المرور",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="8 أحرف على الأقل، ولا تكون أرقام بس.",
    )
    password2 = forms.CharField(
        label="تأكيد كلمة المرور",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def get_email_for_validation(self, cleaned):
        """The email the new account will use. Subclasses can override this."""
        return cleaned.get("email", "")

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        password2 = cleaned.get("password2")

        if password and password2 and password != password2:
            self.add_error("password2", "كلمتا المرور غير متطابقتين.")

        if password:
            # A temporary unsaved User lets "too similar to your email/name" work
            email = self.get_email_for_validation(cleaned)
            first, _, last = cleaned.get("full_name", "").strip().partition(" ")
            temp_user = User(username=email, email=email, first_name=first, last_name=last)
            try:
                password_validation.validate_password(password, temp_user)
            except forms.ValidationError as error:
                self.add_error("password", error)

        return cleaned


class CompanySignupForm(NewPasswordMixin):
    """Creates a new company and its manager account (see views.register)."""

    company_name = forms.CharField(label="اسم الشركة", max_length=200)
    email = forms.EmailField(
        label="الإيميل", widget=forms.EmailInput(attrs={"dir": "ltr", "autocomplete": "email"})
    )

    # Show the fields in this order on the page
    field_order = ["company_name", "full_name", "email", "password", "password2"]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        # The email is the username, so it must not be taken
        if User.objects.filter(username=email).exists():
            raise forms.ValidationError("هذا الإيميل مسجّل عندنا. جرّب تسجيل الدخول بدلاً من ذلك.")
        return email


class JoinForm(NewPasswordMixin):
    """Accepting an invitation. The email, company and role come from the invitation."""

    def __init__(self, *args, email="", **kwargs):
        super().__init__(*args, **kwargs)
        self.email = email

    def get_email_for_validation(self, cleaned):
        return self.email


# =============================================================================
# Team management
# =============================================================================

class InviteForm(forms.ModelForm):
    """Invite one email to the manager's company. The view sets company and invited_by."""

    class Meta:
        model = Invitation
        fields = ["email", "role", "department"]
        widgets = {"email": forms.EmailInput(attrs={"dir": "ltr"})}

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company
        # Only this company's departments can be picked
        self.fields["department"].queryset = company.departments.all()
        self.fields["department"].empty_label = "بدون قسم"

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(username=email).exists():
            raise forms.ValidationError("هذا الإيميل عنده حساب في ديوان مسبقاً.")

        if self.company.invitations.filter(email=email, accepted=False).exists():
            raise forms.ValidationError("فيه دعوة معلّقة لهذا الإيميل. أعد إرسالها بدل ما تسوي وحدة جديدة.")

        return email

    def clean(self):
        cleaned = super().clean()
        # Pending invitations count as used seats, so this blocks inviting past the limit
        if not self.company.has_free_seat():
            limit = self.company.employee_limit()
            raise forms.ValidationError(
                f"وصلتم للحد الأعلى في باقتكم ({limit} موظفين). رقّوا الباقة عشان تضيفون أكثر."
            )
        return cleaned


class EmployeeUpdateForm(forms.ModelForm):
    """Change an employee's role, department, job title and leave balance."""

    class Meta:
        model = Employee
        fields = ["role", "department", "job_title", "leave_balance"]

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = company.departments.all()
        self.fields["department"].empty_label = "بدون قسم"


class DepartmentForm(forms.ModelForm):
    """Create or edit a department. The view sets company."""

    class Meta:
        model = Department
        fields = ["name", "manager"]

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company

        manager = self.fields["manager"]
        # Only this company's managers can run a department
        manager.queryset = User.objects.filter(
            employee__company=company, employee__role=Employee.Role.MANAGER
        ).order_by("first_name", "last_name")
        manager.label_from_instance = lambda user: user.get_full_name() or user.email
        manager.empty_label = "بدون مدير"

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        # company is not a form field, so Django can't check the (company, name)
        # constraint by itself: check it here, ignoring this department when editing.
        same_name = self.company.departments.filter(name__iexact=name).exclude(pk=self.instance.pk)
        if same_name.exists():
            raise forms.ValidationError("فيه قسم بنفس الاسم.")
        return name
