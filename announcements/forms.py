from django import forms

from .models import Announcement


class AnnouncementForm(forms.ModelForm):
    notify_email = forms.BooleanField(
        label="أرسل الإعلان على إيميلات الموظفين كمان", required=False, initial=True
    )

    class Meta:
        model = Announcement
        fields = ["title", "body", "department", "pinned"]
        widgets = {"body": forms.Textarea(attrs={"rows": 7})}

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = company.departments.all()
        self.fields["department"].empty_label = "كل الشركة"
        if self.instance.pk:
            # Editing never re-sends emails
            del self.fields["notify_email"]
