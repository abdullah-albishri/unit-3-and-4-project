from django import forms
from django.contrib.auth import get_user_model


class MessageForm(forms.Form):
    text = forms.CharField(max_length=4000)

    def clean_text(self):
        text = self.cleaned_data["text"].strip()
        if not text:
            raise forms.ValidationError("الرسالة فاضية.")
        return text


class GroupForm(forms.Form):
    name = forms.CharField(label="اسم المجموعة", max_length=150)
    participants = forms.ModelMultipleChoiceField(
        label="الأعضاء", queryset=get_user_model().objects.none(), widget=forms.CheckboxSelectMultiple
    )

    def __init__(self, *args, company, me, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["participants"]
        field.queryset = (
            get_user_model().objects.filter(employee__company=company, is_active=True)
            .exclude(pk=me.pk).select_related("employee").order_by("first_name")
        )
        field.label_from_instance = lambda u: u.get_full_name() or u.email
