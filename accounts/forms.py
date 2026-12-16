"""Forms for logging in and signing up a company."""

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User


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


class CompanySignupForm(forms.Form):
    """Creates a new company and its manager account (see views.register)."""

    company_name = forms.CharField(label="اسم الشركة", max_length=200)
    full_name = forms.CharField(
        label="اسمك الكامل", max_length=150, widget=forms.TextInput(attrs={"autocomplete": "name"})
    )
    email = forms.EmailField(
        label="الإيميل", widget=forms.EmailInput(attrs={"dir": "ltr", "autocomplete": "email"})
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

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        # The email is the username, so it must not be taken
        if User.objects.filter(username=email).exists():
            raise forms.ValidationError("هذا الإيميل مسجّل عندنا. جرّب تسجيل الدخول بدلاً من ذلك.")
        return email

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        password2 = cleaned.get("password2")

        if password and password2 and password != password2:
            self.add_error("password2", "كلمتا المرور غير متطابقتين.")

        if password:
            # Run the validators from settings.AUTH_PASSWORD_VALIDATORS.
            # A temporary unsaved User lets "too similar to your email/name" work.
            first, _, last = cleaned.get("full_name", "").strip().partition(" ")
            temp_user = User(username=cleaned.get("email", ""), email=cleaned.get("email", ""),
                             first_name=first, last_name=last)
            try:
                password_validation.validate_password(password, temp_user)
            except forms.ValidationError as error:
                self.add_error("password", error)

        return cleaned
