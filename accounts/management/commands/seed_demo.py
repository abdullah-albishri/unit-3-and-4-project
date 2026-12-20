"""
Fill the database with two demo companies, so the project can be tried and presented.

    python manage.py seed_demo
    python manage.py seed_demo --reset            # delete the demo data first
    python manage.py seed_demo --password Abc@123
"""

from datetime import timedelta

from django.apps import apps
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import (
    Company,
    Department,
    Employee,
    Plan,
    ensure_default_plans,
    ensure_role_groups,
)
from chat.models import Conversation, Message
from projects.models import Project, Task, TaskComment
from workflow.models import Comment, LeaveDetails, Request
from workflow.views import create_request

NUKHBA = "نخبة التقنية"
UFUQ = "شركة الأفق"

# Every demo user, so --reset can find and delete them
DEMO_EMAILS = [
    "manager@nukhba.test",
    "hr@nukhba.test",
    "it@nukhba.test",
    "sara@nukhba.test",
    "mohammed@nukhba.test",
    "reem@nukhba.test",
    "manager@ufuq.test",
    "lama@ufuq.test",
]


class Command(BaseCommand):
    help = "ينشئ بيانات تجريبية: شركتين وموظفين وطلبات ومحادثات."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="Diwan@2026", help="كلمة المرور لكل الحسابات التجريبية")
        parser.add_argument("--reset", action="store_true", help="يحذف البيانات التجريبية القديمة أول")

    def handle(self, *args, **options):
        password = options["password"]

        # Everything or nothing: if any step fails, no half-built demo stays behind
        with transaction.atomic():
            if options["reset"]:
                self.delete_demo_data()
            elif self.demo_exists():
                self.stdout.write(self.style.WARNING(
                    "البيانات التجريبية موجودة. استخدم --reset عشان تحذفها وتنشئها من جديد."
                ))
                return

            ensure_role_groups()
            ensure_default_plans()
            self.create_nukhba(password)
            self.create_ufuq(password)

        self.stdout.write(self.style.SUCCESS(f"تم إنشاء البيانات التجريبية. كلمة المرور لكل الحسابات: {password}"))
        for email in DEMO_EMAILS:
            self.stdout.write(f"  - {email}")

    # -------------------------------------------------------------------------
    # Reset
    # -------------------------------------------------------------------------

    def demo_exists(self):
        return (
            Company.objects.filter(name__in=[NUKHBA, UFUQ]).exists()
            or User.objects.filter(username__in=DEMO_EMAILS).exists()
        )

    def delete_demo_data(self):
        # Deleting a company deletes its employees, requests, chats... (CASCADE)
        Company.objects.filter(name__in=[NUKHBA, UFUQ]).delete()
        User.objects.filter(username__in=DEMO_EMAILS).delete()
        self.stdout.write("حذفنا البيانات التجريبية القديمة.")

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    def add_employee(self, company, email, full_name, role, password,
                     department=None, job_title="", leave_balance=21, phone="", bio=""):
        """Create the user and the employee, and return the user fresh from the database."""
        first, _, last = full_name.partition(" ")
        user = User.objects.create_user(
            username=email, email=email, password=password, first_name=first, last_name=last
        )
        Employee.objects.create(
            user=user,
            company=company,
            role=role,
            department=department,
            job_title=job_title,
            leave_balance=leave_balance,
            phone=phone,
            bio=bio,
        )
        # Reload: the user object caches permissions, and Employee.save() has just
        # added a group. A fresh object makes has_perm() in perform() see it.
        return User.objects.get(pk=user.pk)

    def add_leave(self, user, start, days, description=""):
        """A leave request with its dates, created the same way the website does it."""
        end = start + timedelta(days=days - 1)
        title = f"إجازة سنوية · {days} أيام ({start:%d/%m} – {end:%d/%m})"
        request = create_request(user, Request.Type.LEAVE, title, description)
        LeaveDetails.objects.create(
            request=request, start_date=start, end_date=end, leave_type=LeaveDetails.LeaveType.ANNUAL
        )
        return request

    def add_announcement(self, company, author, title, body, pinned=False):
        # The announcements app may not have its model yet: skip instead of crashing
        try:
            Announcement = apps.get_model("announcements", "Announcement")
        except LookupError:
            self.stdout.write(self.style.WARNING(f"تخطينا الإعلان «{title}»: موديل الإعلانات مو موجود للحين."))
            return
        Announcement.objects.create(company=company, author=author, title=title, body=body, pinned=pinned)

    def add_conversation(self, company, participants, messages, name=""):
        """messages: list of (sender, text) in order."""
        conversation = Conversation.objects.create(company=company, is_group=bool(name), name=name)
        conversation.participants.add(*participants)
        for sender, text in messages:
            Message.objects.create(conversation=conversation, sender=sender, text=text)

    # -------------------------------------------------------------------------
    # Company 1: Nukhba (paid plan, full demo)
    # -------------------------------------------------------------------------

    def create_nukhba(self, password):
        today = timezone.localdate()
        company = Company.objects.create(
            name=NUKHBA,
            plan=Plan.objects.order_by("price").first(),  # the cheapest plan
            subscription_ends=today + timedelta(days=30),
        )
        marketing = Department.objects.create(
            company=company, name="التسويق", description="الحملات الإعلانية، المحتوى، وحسابات التواصل الاجتماعي.")
        tech = Department.objects.create(
            company=company, name="التقنية", description="الأجهزة والشبكات والأنظمة الداخلية.")
        hr_dept = Department.objects.create(
            company=company, name="الموارد البشرية", description="التوظيف، الإجازات، وشؤون الموظفين.")

        khalid = self.add_employee(company, "manager@nukhba.test", "خالد الشمري", "manager", password,
                                   marketing, "مدير التسويق", phone="0551234567",
                                   bio="أدير فريق التسويق من 2021. أفضّل التواصل على devHive قبل الجوال.")
        marketing.manager = khalid
        marketing.save(update_fields=["manager"])

        nora = self.add_employee(company, "hr@nukhba.test", "نورة السبيعي", "hr", password, hr_dept,
                                 "أخصائية موارد بشرية", phone="0559876543")
        faisal = self.add_employee(company, "it@nukhba.test", "فيصل الزهراني", "it", password, tech,
                                   "مهندس دعم فني", phone="0541112233")
        sara = self.add_employee(company, "sara@nukhba.test", "سارة العتيبي", "staff", password,
                                 marketing, "مصممة جرافيك", leave_balance=18, phone="0532223344",
                                 bio="مصممة هوية بصرية وحملات رقمية.")
        mohammed = self.add_employee(company, "mohammed@nukhba.test", "محمد القحطاني", "staff", password,
                                     marketing, "أخصائي تسويق رقمي", phone="0503334455")
        reem = self.add_employee(company, "reem@nukhba.test", "ريم الدوسري", "staff", password,
                                 marketing, "كاتبة محتوى")

        # Requests: a week from today, so the dates are always in the future
        start = today + timedelta(days=7)

        # Mohammed: 2 days, approved by the manager then HR
        leave = self.add_leave(mohammed, start, days=2)
        leave.perform("approve", khalid)
        leave.refresh_from_db()  # perform() checks the status we hold is still current
        leave.perform("hr_approve", nora)

        # Sara: 3 days overlapping Mohammed's, waiting for the manager (shows the team warning)
        leave = self.add_leave(
            sara, start + timedelta(days=1), days=3,
            description="عندي ظرف عائلي. سلّمت حملة يناير لريم وهي متابعة معي.",
        )
        Comment.objects.create(request=leave, author=khalid, text="ريم عندها صلاحية النشر على الحسابات؟")
        Comment.objects.create(request=leave, author=sara, text="إيه، طلبتها من IT وانضافت لها اليوم.")

        # Sara: IT ticket taken by Faisal, who asks her a question
        ticket = create_request(sara, Request.Type.IT, "اللابتوب ما يتصل بالواي فاي", priority="high")
        ticket.perform("take", faisal)
        ticket.refresh_from_db()
        ticket.perform("ask", faisal, "وش نوع الجهاز؟ وهل المشكلة في كل الشبكات؟")

        # Reem: a new IT ticket nobody took yet
        create_request(reem, Request.Type.IT, "طلب صلاحية النشر على حسابات الشركة")

        # Sara: a certificate waiting for HR
        create_request(sara, Request.Type.CERTIFICATE, "تعريف بالراتب — إلى من يهمه الأمر")

        # Announcements
        self.add_announcement(company, nora, "تحديث سياسة الإجازات",
                              "الإجازات السنوية تُطلب قبل أسبوعين على الأقل من خلال devHive.", pinned=True)
        self.add_announcement(company, faisal, "تحديث كلمات المرور قبل الخميس",
                              "بيوصلكم تنبيه عند الدخول لأجهزتكم.")

        # Projects and tasks handed out by the manager
        campaign = Project.objects.create(
            company=company, name="حملة يناير الإعلانية", department=marketing, owner=khalid,
            description="إطلاق حملة بداية السنة على كل المنصات: تصاميم، محتوى، وإعلانات ممولة.",
            start_date=today - timedelta(days=10), due_date=today + timedelta(days=14),
        )
        campaign.members.add(khalid, sara, mohammed, reem)
        for title, person, status, priority, due in [
            ("تصميم بوسترات الحملة", sara, "done", "high", -3),
            ("كتابة نصوص الإعلانات", reem, "review", "normal", 1),
            ("إعداد الإعلانات الممولة على سناب", mohammed, "in_progress", "high", 3),
            ("تقرير أداء الأسبوع الأول", mohammed, "todo", "normal", 12),
            ("فيديو قصير للحملة", sara, "in_progress", "urgent", -1),
            ("جدولة منشورات تويتر", reem, "todo", "low", 6),
        ]:
            Task.objects.create(project=campaign, title=title, assignee=person, created_by=khalid,
                                status=status, priority=priority, due_date=today + timedelta(days=due))
        task = campaign.tasks.get(title="كتابة نصوص الإعلانات")
        TaskComment.objects.create(task=task, author=reem, text="خلصت المسودة الأولى، أرسلتها للمراجعة.")

        website = Project.objects.create(
            company=company, name="تحديث موقع الشركة", owner=khalid,
            description="صفحة رئيسية جديدة وتحسين السرعة.", due_date=today + timedelta(days=30),
        )
        Task.objects.create(project=website, title="ترحيل الاستضافة", assignee=faisal, created_by=khalid,
                            priority="high", due_date=today + timedelta(days=9))
        Task.objects.create(project=website, title="محتوى صفحة من نحن", assignee=reem, created_by=khalid,
                            due_date=today + timedelta(days=15))

        # Chats
        self.add_conversation(company, [khalid, sara], [
            (khalid, "سارة، عرض حملة يناير لازم يكون جاهز قبل الأحد. وين وصلتي؟"),
            (sara, "التصاميم خلصت، باقي أرقام الميزانية من المالية. أرسلت لهم أمس."),
            (khalid, "طيب، وش الخطة لو تأخرت المالية؟"),
        ])
        self.add_conversation(company, [khalid, sara, mohammed, reem], [
            (mohammed, "صباح الخير يا فريق، اجتماع التسويق بكرة الساعة 10 بدل 9."),
        ], name="فريق التسويق")

    # -------------------------------------------------------------------------
    # Company 2: Ufuq (free plan, to test that companies can't see each other)
    # -------------------------------------------------------------------------

    def create_ufuq(self, password):
        company = Company.objects.create(name=UFUQ)
        self.add_employee(company, "manager@ufuq.test", "عمر الحربي", "manager", password)
        lama = self.add_employee(company, "lama@ufuq.test", "لمى الغامدي", "staff", password)
        create_request(lama, Request.Type.IT, "الطابعة ما تطبع")
