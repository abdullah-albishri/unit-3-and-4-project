from django import forms

from .models import Request


class RequestFilterForm(forms.Form):
    q = forms.CharField(label="بحث", required=False)
    status = forms.ChoiceField(label="الحالة", required=False, choices=[("", "كل الحالات"), ("open", "مفتوحة"), ("done", "منتهية")])
    type = forms.ChoiceField(label="النوع", required=False, choices=[("", "كل الأنواع"), *Request.Type.choices])


def apply_filters(request, queryset):
    form = RequestFilterForm(request.GET)
    if form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            queryset = queryset.filter(title__icontains=data["q"])
        if data["status"] == "open":
            queryset = queryset.filter(status__in=Request.OPEN_STATUSES)
        elif data["status"] == "done":
            queryset = queryset.exclude(status__in=Request.OPEN_STATUSES)
        if data["type"]:
            queryset = queryset.filter(type=data["type"])
    return queryset, form
