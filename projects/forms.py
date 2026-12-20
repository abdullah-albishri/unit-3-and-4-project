from django import forms
from django.contrib.auth import get_user_model

from accounts.attachments import AttachmentsField

from .models import Project, Task


def company_users(company):
    return get_user_model().objects.filter(employee__company=company, is_active=True).order_by(
        "first_name", "last_name"
    )


def person_label(user):
    employee = getattr(user, "employee", None)
    name = user.get_full_name() or user.email
    if employee and employee.job_title:
        return f"{name} — {employee.job_title}"
    if employee:
        return f"{name} — {employee.get_role_display()}"
    return name


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ["name", "description", "department", "owner", "members", "status", "start_date", "due_date"]
        widgets = {
            "start_date": DateInput(),
            "due_date": DateInput(),
            "members": forms.CheckboxSelectMultiple,
            "description": forms.Textarea(attrs={"rows": 4}),
        }
        help_texts = {
            "owner": "يقدر يضيف المهام ويوزعها داخل هذا المشروع.",
            "members": "اللي يشوفون المشروع. أي شخص تكلّفه بمهمة ينضاف تلقائياً.",
        }

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        users = company_users(company).select_related("employee")
        self.fields["department"].queryset = company.departments.all()
        self.fields["department"].empty_label = "كل الشركة"
        self.fields["owner"].queryset = users
        self.fields["owner"].empty_label = "أنا"
        self.fields["owner"].label_from_instance = person_label
        self.fields["members"].queryset = users
        self.fields["members"].label_from_instance = person_label

    def clean(self):
        data = super().clean()
        start, due = data.get("start_date"), data.get("due_date")
        if start and due and due < start:
            self.add_error("due_date", "الموعد النهائي لازم يكون بعد البداية.")
        return data


class TaskForm(forms.ModelForm):
    files = AttachmentsField(label="إضافة مرفقات")

    class Meta:
        model = Task
        fields = ["title", "description", "assignee", "priority", "due_date", "status"]
        widgets = {"due_date": DateInput(), "description": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        users = company_users(project.company).select_related("employee")
        self.fields["assignee"].queryset = users
        self.fields["assignee"].label_from_instance = person_label
        self.fields["assignee"].empty_label = "بدون تكليف للحين"
        if self.instance.pk is None:
            # New tasks always start at "todo"
            del self.fields["status"]


class TaskStatusForm(forms.Form):
    status = forms.ChoiceField(label="الحالة")

    def __init__(self, *args, choices, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status"].choices = choices


class TaskCommentForm(forms.Form):
    text = forms.CharField(label="تعليق", required=False, widget=forms.Textarea(attrs={"rows": 3, "placeholder": "اكتب تحديث أو سؤال…"}))

    files = AttachmentsField()

    def clean(self):
        data = super().clean()
        data["text"] = data.get("text", "").strip()
        if not self.errors and not data["text"] and not data.get("files"):
            raise forms.ValidationError("التعليق فاضي.")
        return data
