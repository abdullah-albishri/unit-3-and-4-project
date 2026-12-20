"""Forms for logging in, signing up, joining by invitation and managing the team."""

from urllib.parse import urlsplit

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User

from .models import Department, Employee, Invitation
from .uploads import clean_image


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
        # Email is a global identity: it cannot create accounts in two companies.
        if User.objects.filter(username__iexact=email).exists() or User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("هذا البريد مسجّل مسبقًا في شركة. استخدم بريدًا آخر أو سجّل الدخول.")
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

        if User.objects.filter(username__iexact=email).exists() or User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("هذا البريد مرتبط بحساب شركة مسبقًا.")

        if Invitation.objects.filter(email__iexact=email, accepted=False).exists():
            raise forms.ValidationError("هذا البريد لديه دعوة معلّقة لشركة. استخدم الدعوة الموجودة أولًا.")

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
        fields = ["role", "department", "job_title", "phone", "leave_balance"]
        widgets = {"phone": forms.TextInput(attrs={"dir": "ltr", "inputmode": "tel"})}

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = company.departments.all()
        self.fields["department"].empty_label = "بدون قسم"


class DepartmentForm(forms.ModelForm):
    """Create or edit a department and choose who works in it. The view sets company."""

    members = forms.ModelMultipleChoiceField(
        label="موظفو القسم",
        queryset=Employee.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="الموظف ينتمي لقسم واحد: اختياره هنا ينقله من قسمه الحالي.",
    )

    class Meta:
        model = Department
        fields = ["name", "description", "manager"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company

        members = self.fields["members"]
        members.queryset = company.employees.select_related("user", "department").order_by("user__first_name")
        members.label_from_instance = lambda e: (
            f"{e.display_name}" + (f" (حالياً في {e.department.name})" if e.department_id and e.department_id != self.instance.pk else "")
        )
        if self.instance.pk:
            members.initial = list(self.instance.employees.values_list("pk", flat=True))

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

    def save(self, commit=True):
        department = super().save(commit=commit)
        if commit:
            self.save_members()
        return department

    def save_members(self):
        """Move the chosen employees into this department, and the unchecked ones out of it."""
        chosen = [e.pk for e in self.cleaned_data.get("members", [])]
        # update() skips Employee.save(), which is fine: the role groups don't change here
        self.company.employees.filter(department=self.instance).exclude(pk__in=chosen).update(department=None)
        self.company.employees.filter(pk__in=chosen).update(department=self.instance)


class PhotoForm(forms.Form):
    """A new profile photo."""

    photo = forms.FileField(label="الصورة الشخصية")

    def clean_photo(self):
        return clean_image(self.cleaned_data["photo"])


def social_field(label, domain):
    return forms.URLField(
        label=label, required=False, max_length=200, assume_scheme="https",
        widget=forms.URLInput(attrs={"dir": "ltr", "placeholder": f"https://{domain}/..."}),
    )


# Each link must go to its own site, so an icon never opens something unexpected
SOCIAL_DOMAINS = {
    "linkedin": ("linkedin.com",),
    "twitter": ("x.com", "twitter.com"),
    "instagram": ("instagram.com",),
    "facebook": ("facebook.com", "fb.com"),
}


class ProfileForm(forms.ModelForm):
    """What every employee can change about themselves."""

    first_name = forms.CharField(label="الاسم الأول", max_length=150)
    last_name = forms.CharField(label="اسم العائلة", max_length=150, required=False)
    linkedin = social_field("لينكدإن", "linkedin.com")
    twitter = social_field("إكس (تويتر)", "x.com")
    instagram = social_field("إنستقرام", "instagram.com")
    facebook = social_field("فيسبوك", "facebook.com")

    class Meta:
        model = Employee
        fields = ["phone", "bio", "linkedin", "twitter", "instagram", "facebook"]
        widgets = {
            "phone": forms.TextInput(attrs={"dir": "ltr", "inputmode": "tel", "placeholder": "05xxxxxxxx"}),
            "bio": forms.Textarea(attrs={"rows": 4, "placeholder": "عرّف زملاءك عليك: وش تشتغل عليه، خبراتك، وكيف يتواصلون معك."}),
        }

    field_order = ["first_name", "last_name", "phone", "bio"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].initial = self.instance.user.first_name
        self.fields["last_name"].initial = self.instance.user.last_name

    def clean(self):
        cleaned = super().clean()
        for name, domains in SOCIAL_DOMAINS.items():
            url = cleaned.get(name)
            if not url:
                continue
            parts = urlsplit(url)
            host = parts.hostname or ""
            if parts.scheme not in ("http", "https") or not any(host == d or host.endswith("." + d) for d in domains):
                self.add_error(name, f"الرابط لازم يكون من {domains[0]}")
        return cleaned

    def save(self, commit=True):
        employee = super().save(commit=False)
        user = employee.user
        user.first_name = self.cleaned_data["first_name"].strip()
        user.last_name = self.cleaned_data["last_name"].strip()
        if commit:
            user.save(update_fields=["first_name", "last_name"])
            employee.save()
        return employee
