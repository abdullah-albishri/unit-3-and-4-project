from django import forms
from django.contrib.auth import get_user_model
from accounts.attachments import AttachmentsField
from accounts.models import Employee
from .models import Conversation


class NewConversationForm(forms.Form):
    participants = forms.ModelMultipleChoiceField(
        label="اختر الزملاء", queryset=get_user_model().objects.none(),
        widget=forms.CheckboxSelectMultiple,
    )
    name = forms.CharField(label="اسم المجموعة (إذا اخترت أكثر من شخص)", required=False, max_length=150)

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        employee = Employee.objects.get(user=user)
        self.fields["participants"].queryset = get_user_model().objects.filter(
            employee__company=employee.company
        ).exclude(pk=user.pk).order_by("first_name", "last_name", "pk")
        self.fields["participants"].label_from_instance = self._label_user

    @staticmethod
    def _label_user(user):
        employee = user.employee
        name = user.get_full_name() or user.email or user.get_username()
        return f"{name} · {employee.get_role_display()}"

    def clean(self):
        data = super().clean()
        selected = data.get("participants")
        if selected is not None and selected.count() > 1 and not data.get("name", "").strip():
            self.add_error("name", "اكتب اسم للمجموعة.")
        return data


class MessageForm(forms.Form):
    text = forms.CharField(max_length=4000, required=False, widget=forms.TextInput(attrs={"autocomplete": "off"}))

    files = AttachmentsField(id="chat-files", **{"class": "sr-only"})

    def clean(self):
        data = super().clean()
        data["text"] = data.get("text", "").strip()
        if not self.errors and not data["text"] and not data.get("files"):
            raise forms.ValidationError("الرسالة فاضية.")
        return data
