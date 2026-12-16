# Working on Diwan models

The apps already exist in this checkout. Do not run `startapp` again here.
The only settings changes are `"workflow"` and `"chat"` under the partner comment.

## Starting from a fresh clone

These are the requested upstream setup commands. The current checkout uses
`https://github.com/saleh95450/unit-3-and-4-project.git` as origin instead.
If you clone that repository, use `cd unit-3-and-4-project` instead of `cd diwan`.

Windows PowerShell (requires Python installed):

```powershell
git clone https://github.com/abdullah-albishri/diwan.git
cd diwan
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
git checkout -b feature/models
# Only when these apps do not exist yet:
python manage.py startapp workflow
python manage.py startapp chat
```

macOS / Linux:

```bash
git clone https://github.com/abdullah-albishri/diwan.git
cd diwan
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
git checkout -b feature/models
# Only when these apps do not exist yet:
python manage.py startapp workflow
python manage.py startapp chat
```

For this existing Windows checkout, activate `.\.venv\Scripts\Activate.ps1`.
If activation is unavailable, use `.\.venv\Scripts\python.exe` instead of `python`.
Set a local `SECRET_KEY` in `.env` before using authentication; never commit `.env`.

## Migrations and checks

```bash
python manage.py makemigrations workflow chat
python manage.py migrate
python manage.py check
python manage.py test workflow chat
```

## A small shell exercise

Run `python manage.py shell`, then paste the following. Use unique usernames
if you run it again. Reload User objects after role/group changes because Django
caches permission results on User instances; `refresh_from_db()` alone does not
clear these permission caches.

```python
from datetime import date
from django.contrib.auth import get_user_model
from django.db import transaction
from accounts.models import Company, Department, Employee
from workflow.models import Request, LeaveDetails

User = get_user_model()
company = Company.objects.create(name="Diwan shell demo")
department = Department.objects.create(company=company, name="Engineering")
manager = User.objects.create_user(username="demo_manager")
hr = User.objects.create_user(username="demo_hr")
staff = User.objects.create_user(username="demo_staff")
Employee.objects.create(user=manager, company=company, department=department, role="manager")
Employee.objects.create(user=hr, company=company, role="hr")
Employee.objects.create(user=staff, company=company, department=department, role="staff", leave_balance=21)
department.manager = manager
department.save()
manager = User.objects.get(pk=manager.pk)
hr = User.objects.get(pk=hr.pk)
staff = User.objects.get(pk=staff.pk)

# Keep the request and its details together: invalid dates roll back both.
with transaction.atomic():
    request = Request.objects.create(company=company, created_by=staff, type="leave", title="Two days off")
    LeaveDetails.objects.create(request=request, start_date=date(2030, 1, 1), end_date=date(2030, 1, 2))

request.perform("approve", manager)
request.perform("hr_approve", hr)
staff.employee.refresh_from_db()
print(request.status, staff.employee.leave_balance, request.history.count())
# approved 19 3
```

## Saving and sharing the work

The branch must already be `feature/models`. Stage only these paths:

```bash
git add workflow/ config/settings.py
git commit -m "Add request, leave and status history models"
git add chat/
git commit -m "Add chat models"
git push -u origin feature/models
```

Open a Pull Request from `feature/models` to `main` in the repository receiving
the push, so your partner can review it. Do not add generated databases,
environments, private uploads, or unrelated accounts changes.

## شرح مختصر

1. `TRANSITIONS` يربط نوع الطلب وحالته والإجراء بالحالة التالية والصلاحية والملاحظة المطلوبة؛ أي إجراء غير موجود يُرفض.
2. `perform()` يتحقق من المستخدم والملاحظة والملف، ثم ينفّذ التغيير ويسجل من نفّذه، ويضيف تعليقاً عند وجود ملاحظة.
3. `transaction.atomic()` يجعل تحديث الطلب والرصيد والسجل عملية واحدة؛ إذا فشل جزء تُلغى تغييرات قاعدة البيانات كلها.
4. `select_for_update()` يقفل الطلب والموظف أثناء المعاملة في قواعد البيانات الداعمة، لمنع تكرار الموافقة وخصم الرصيد بالتزامن. SQLite المستخدم محلياً لا يطبّق قفل الصفوف هذا؛ اختبار التزامن الفعلي يحتاج قاعدة مثل PostgreSQL.
5. الرصيد يُخصم للإجازة السنوية عند اعتماد HR فقط، لأن موافقة المدير خطوة أولية. الإجازات المرضية والاضطرارية وبدون راتب لا تخصم الرصيد.
6. `can_view()` يتحقق أولاً من الشركة، ثم يسمح لصاحب الطلب والمسؤول أو صاحب الصلاحية المناسبة. واجهات العرض والتنزيل القادمة يجب أن تستدعيه؛ استخدام ORM وحده لا يعزل البيانات تلقائياً.
7. وجود قواعد العمل في النماذج يتيح استخدامها من الواجهات والإدارة والـshell. استخدم `perform()` لتغيير الحالة؛ `QuerySet.update()` وعمليات الإدخال الجماعي تتجاوز طرق النموذج ويجب ألا تستخدم لتغيير الحالات أو تجاوز التحقق.
8. سجل الإنشاء يحسب أول تغيير، ثم موافقة المدير واعتماد HR، فيصبح العدد ثلاثة. الملفات خاصة، لكن نظام التخزين ليس جزءاً من معاملة قاعدة البيانات؛ فشل المعاملة بعد رفع ملف قد يترك ملفاً يحتاج تنظيفاً.

References: [Django row locking](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-for-update),
[Django TextChoices](https://docs.djangoproject.com/en/5.2/ref/models/fields/#enumeration-types).
TextChoices are string enums, so the requested claim about hashing by member
name is incorrect; the transition table still uses explicit string keys.
