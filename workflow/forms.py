from datetime import date

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from accounts.models import Employee

from .models import LeaveDetails, Request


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


class LeaveForm(forms.Form):
    leave_type = forms.ChoiceField(label="نوع الإجازة", choices=LeaveDetails.LeaveType.choices)
    start_date = forms.DateField(label="من", widget=forms.DateInput(attrs={"type": "date"}))
    end_date = forms.DateField(label="إلى", widget=forms.DateInput(attrs={"type": "date"}))
    description = forms.CharField(label="ملاحظة لمديرك", required=False, widget=forms.Textarea)

    def __init__(self, *args, user, exclude_request_id=None, **kwargs):
        self.user = user
        self.exclude_request_id = exclude_request_id
        super().__init__(*args, **kwargs)
        today = timezone.localdate().isoformat()
        self.fields["start_date"].widget.attrs["min"] = today
        self.fields["end_date"].widget.attrs["min"] = today

    def clean(self):
        data = super().clean()
        start, end = data.get("start_date"), data.get("end_date")
        if not start or not end:
            return data
        if end < start:
            self.add_error("end_date", "تاريخ النهاية يجب ألا يسبق تاريخ البداية.")
            return data
        if start < timezone.localdate():
            self.add_error("start_date", "ما ينفع تطلب إجازة بتاريخ فات.")
            return data
        overlaps = LeaveDetails.active_overlaps(self.user, start, end, self.exclude_request_id)
        if overlaps.exists():
            other = overlaps.first()
            self.add_error("start_date", f"عندك إجازة ثانية من {other.start_date:%d/%m} إلى {other.end_date:%d/%m} تتداخل مع هالتواريخ.")
        leave_type = data.get("leave_type")
        if leave_type == LeaveDetails.LeaveType.ANNUAL:
            employee = Employee.objects.get(user=self.user)
            days = (end - start).days + 1
            pending = LeaveDetails.objects.filter(
                request__created_by=self.user,
                request__status__in=[Request.Status.PENDING_MANAGER, Request.Status.PENDING_HR],
                leave_type=LeaveDetails.LeaveType.ANNUAL,
            ).exclude(request_id=self.exclude_request_id)
            reserved = sum(item.days() for item in pending)
            available = employee.leave_balance - reserved
            if days > available:
                self.add_error("end_date", f"طلبت {days} أيام، والمتاح لك {available} يوم (رصيدك {employee.leave_balance}، منها {reserved} محجوزة لطلبات معلّقة).")
        return data


class ITRequestForm(forms.ModelForm):
    title = forms.CharField(label="وش المشكلة باختصار؟", max_length=150)
    description = forms.CharField(label="التفاصيل", required=False, widget=forms.Textarea)
    priority = forms.ChoiceField(label="الأولوية", choices=Request.Priority.choices)
    attachment = forms.FileField(label="صورة أو ملف (اختياري)", required=False)

    class Meta:
        model = Request
        fields = ["title", "description", "priority", "attachment"]

    def clean_attachment(self):
        file = self.cleaned_data.get("attachment")
        if file and file.size > getattr(settings, "MAX_UPLOAD_SIZE", 5 * 1024 * 1024):
            raise ValidationError("حجم الملف أكبر من 5 ميجا.")
        return file


class CertificateForm(forms.Form):
    kind = forms.ChoiceField(label="نوع الشهادة", choices=[("تعريف بالراتب", "تعريف بالراتب"), ("تعريف بدون راتب", "تعريف بدون راتب"), ("شهادة خبرة", "شهادة خبرة")])
    addressed_to = forms.CharField(label="موجهة إلى", initial="إلى من يهمه الأمر", max_length=150)
    description = forms.CharField(label="ملاحظات", required=False, widget=forms.Textarea)

    def title(self):
        return f"{self.cleaned_data['kind']} — {self.cleaned_data['addressed_to']}"


class MonthlyReviewForm(forms.Form):
    month = forms.DateField(label=_("شهر التقييم"), widget=forms.DateInput(attrs={"type": "month"}, format="%Y-%m"), input_formats=["%Y-%m"])
    achievements = forms.CharField(label=_("أبرز إنجازاتك هذا الشهر"), widget=forms.Textarea)
    challenges = forms.CharField(label=_("التحديات أو الدعم المطلوب"), required=False, widget=forms.Textarea)
    goals = forms.CharField(label=_("أهداف الشهر القادم"), widget=forms.Textarea)


class ResignationForm(forms.Form):
    last_day = forms.DateField(label=_("آخر يوم عمل مقترح"), widget=forms.DateInput(attrs={"type": "date"}))
    reason = forms.CharField(label=_("سبب الاستقالة"), widget=forms.Textarea)
    handover = forms.CharField(label=_("خطة تسليم المهام"), required=False, widget=forms.Textarea)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["last_day"].widget.attrs["min"] = timezone.localdate().isoformat()

    def clean_last_day(self):
        value = self.cleaned_data["last_day"]
        if value < timezone.localdate():
            raise ValidationError(_("آخر يوم عمل يجب أن يكون اليوم أو في تاريخ مستقبلي."))
        return value


class TrainingForm(forms.Form):
    course = forms.CharField(label=_("اسم الدورة أو المهارة"), max_length=150)
    provider = forms.CharField(label=_("الجهة المقدمة"), max_length=150, required=False)
    preferred_date = forms.DateField(label=_("التاريخ المقترح"), required=False, widget=forms.DateInput(attrs={"type": "date"}))
    goal = forms.CharField(label=_("كيف ستفيدك وتفيد الفريق؟"), widget=forms.Textarea)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["preferred_date"].widget.attrs["min"] = timezone.localdate().isoformat()

    def clean_preferred_date(self):
        value = self.cleaned_data.get("preferred_date")
        if value and value < timezone.localdate():
            raise ValidationError(_("اختر تاريخاً قادماً."))
        return value


class CommentForm(forms.Form):
    text = forms.CharField(label="اكتب تعليقك", widget=forms.Textarea)

    def clean_text(self):
        text = self.cleaned_data["text"].strip()
        if not text:
            raise ValidationError("التعليق فاضي.")
        return text


class ActionForm(forms.Form):
    action = forms.CharField(widget=forms.HiddenInput)
    note = forms.CharField(label="ملاحظة", required=False, widget=forms.Textarea)
    file = forms.FileField(label="ملف الشهادة", required=False)

    def clean_file(self):
        file = self.cleaned_data.get("file")
        if file and file.size > getattr(settings, "MAX_UPLOAD_SIZE", 5 * 1024 * 1024):
            raise ValidationError("حجم الملف أكبر من 5 ميجا.")
        return file
