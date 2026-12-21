# devHive — Internal Communication Platform for Companies

> devHive helps employees at small companies send their requests to HR, IT and their manager, then follow them and discuss them in one place, instead of in emails that get lost with no idea where things stand.

Final project for the Python Web Development bootcamp (Django SaaS).

---

## Team

| Name | What they built |
|---|---|
| **Abdullah Alharbi** | Project settings, companies and accounts, company sign-up and login, invitations, team and departments, employee profiles, plans and Moyasar payments, projects and tasks, announcements, notifications, attachments in chat and tasks, admin customization, demo data |
| **Saleh Alshegeha** | Request, leave and status-history models, the approval workflow and leave balance rules, request pages and role-based dashboard, monthly review / resignation / training requests, chat and its AI helpers, payment recovery, the devHive theme with dark mode and RTL |

---

## The Problem

At small companies, employee requests travel through email and WhatsApp:
- An employee sends a leave request and has no idea where it is: with the manager? With HR?
- Device and account issues get buried in messages, with no clear owner.
- A manager approves a leave without knowing someone else on the team is off the same days.
- Questions and answers about a request are scattered across several places.

## The Solution

A SaaS platform where a company signs up and invites its employees. Every conversation starts as a request with an owner, a status and a current assignee, and the discussion happens inside the request itself. Employees can also message each other directly, and an AI assistant summarizes long chats and suggests replies.

---

## Roles

| Role | Permissions |
|---|---|
| **Manager** | Approves or rejects their team's requests, invites employees, posts announcements, creates projects and assigns tasks |
| **HR** | Gives final approval on leave after the manager, issues certificates, invites employees, manages the team and leave balances, posts announcements |
| **IT** | Picks up IT tickets and updates their status until resolved, posts announcements |
| **Staff** | Submits and tracks requests, replies in comments, messages colleagues |

Managers, HR and IT are employees too, so they can do everything staff can, plus their role's permissions.

---

## Features

- [x] Company sign-up (creates the company and the manager account in one step)
- [x] Joining a company through a unique invitation link per employee
- [x] Log in / log out, with a home page whose content changes by role
- [x] Leave requests: Staff → Manager → HR, with the balance deducted after HR approval
- [x] IT tickets: New → In progress → Resolved → confirmed by the employee or reopened
- [x] Certificate requests: HR uploads the file and the employee downloads it from the same request
- [x] Monthly review, resignation and training requests: Staff → Manager → HR
- [x] New requests open in a window without leaving the page
- [x] Comments inside every request
- [x] Full history of every status change
- [x] Company announcements, with pinning, department targeting and read tracking
- [x] Direct and group messaging between employees of the same company, updated live
- [x] File and photo attachments in chat and tasks, only downloadable by people with access
- [x] Projects and tasks: the manager assigns tasks, follows progress on a board, and sees each employee's workload
- [x] Departments page: each department's manager, members, projects and announcements
- [x] Employee profiles: photo, contact details, social links, job title, department and current tasks
- [x] Notifications in the app (the bell) and by email for tasks, requests and (optionally) announcements
- [x] **"Summarize conversation":** a short summary of a chat, plus suggested replies
- [x] Manager warning when a leave overlaps with teammates' leaves
- [x] Subscriptions and payments with Moyasar (test mode)
- [x] Light/dark mode that persists across pages
- [x] Responsive design for phone, tablet and desktop
- [x] Customized Django Admin (columns, search, filters)

---

## Business Rules

- An employee cannot have two overlapping leaves.
- An employee cannot request more days than their balance, and the balance is deducted only after HR approval.
- A manager cannot approve their own request; it goes straight to HR.
- Statuses move in order; a request cannot jump from "New" to "Approved".
- Rejection requires a written reason.
- Every status change is recorded: who changed it, from which status to which, and when.

## Data Isolation Between Companies

Each user belongs to exactly one company (`Employee.user` is a `OneToOneField`), and every query is filtered by the logged-in user's company:

- Employees never choose their company; they join through an invitation tied to it.
- `company` is never a form field; the view sets it from `request.user.employee.company`.
- Choice fields in forms (such as the assignee) only list employees of the same company.
- Opening another company's record by URL returns 404.
- The AI only receives data from the user's own company, and private conversations only when a participant asks for it.

---

## Leave Request Flow

<img width="403" height="317" alt="State diagram of a leave request: pending manager, pending HR, then approved, rejected or cancelled" src="https://github.com/user-attachments/assets/a54c8bb3-ebda-4a2f-9a3f-ec9f63fcc981" />

---

## Wireframes

Page layouts for the main screens. Names and numbers in them are sample data.

**Dashboard**

<img src="docs/wireframes/dashboard.jpg" alt="Wireframe of the dashboard page" />

| My tasks | Projects |
|---|---|
| <img src="docs/wireframes/my-tasks.jpg" alt="Wireframe of the my tasks page" /> | <img src="docs/wireframes/projects.jpg" alt="Wireframe of the projects page" /> |
| **My requests** | **Team** |
| <img src="docs/wireframes/my-requests.jpg" alt="Wireframe of the my requests page" /> | <img src="docs/wireframes/team.jpg" alt="Wireframe of the team page" /> |
| **Chat** | **Announcements** |
| <img src="docs/wireframes/chat.jpg" alt="Wireframe of the chat page" /> | <img src="docs/wireframes/announcements.jpg" alt="Wireframe of the announcements page" /> |
| **Notifications** | **Subscription** |
| <img src="docs/wireframes/notifications.jpg" alt="Wireframe of the notifications page" /> | <img src="docs/wireframes/billing.jpg" alt="Wireframe of the subscription page" /> |

---

## Setup

You need **Python 3.11 or newer** and Git. The project uses SQLite, so there is no database to install.

**1. Clone the project**

```
git clone https://github.com/abdullah-albishri/unit-3-and-4-project.git
cd unit-3-and-4-project
```

**2. Create a virtual environment, install the packages and copy the settings file**

Windows (PowerShell):

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

If PowerShell refuses to run the activate script, run `Set-ExecutionPolicy -Scope Process Bypass` first, then activate again.

macOS / Linux:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

**3. Set `SECRET_KEY`** (required; the site does not start while it is empty)

Generate a key, then paste it after `SECRET_KEY=` in `.env`:

```
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Everything else in `.env` is optional and can stay as it is:

| Variable | If left empty |
|---|---|
| `MOYASAR_PUBLISHABLE_KEY`, `MOYASAR_SECRET_KEY` | The plans page opens, but paying is turned off |
| `AI_API_KEY` | Chat summaries and suggested replies use simple built-in text instead of AI |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Emails are printed in the terminal |

**4. Create the database, load the demo data and run**

```
python manage.py migrate
python manage.py seed_demo
python manage.py createsuperuser
python manage.py runserver
```

Open http://127.0.0.1:8000/ for the site and http://127.0.0.1:8000/admin/ for the admin. `createsuperuser` is only needed for the admin.

**Run the tests**

```
python manage.py test
```

---

## Demo Accounts

`python manage.py seed_demo` creates two companies with employees, requests, projects, chats and announcements. Every account uses the password `Diwan@2026`.

| Company | Email | Role |
|---|---|---|
| نخبة التقنية | `manager@nukhba.test` | Manager |
| نخبة التقنية | `hr@nukhba.test` | HR |
| نخبة التقنية | `it@nukhba.test` | IT |
| نخبة التقنية | `sara@nukhba.test`, `mohammed@nukhba.test`, `reem@nukhba.test` | Staff |
| شركة الأفق | `manager@ufuq.test` | Manager |
| شركة الأفق | `lama@ufuq.test` | Staff |

- `python manage.py seed_demo --reset` deletes these two companies and creates them again.
- `python manage.py seed_demo --password "YourPassword"` uses a different password.

These accounts are for local testing only.

## How Roles and Permissions Work

- Whoever signs up a company becomes its **Manager**. Everyone else gets the role chosen in their invitation, and a Manager or HR can change it later from the team page.
- Manager, HR and IT each match a Django **Group**. `ROLE_PERMISSIONS` in `accounts/models.py` lists the permissions of each group, and saving an employee puts the user in the right group automatically. Staff has no group.
- Views check these permissions with `has_perm`, and request actions are checked again inside `Request.perform()`.

---

## Known Limitations

- **"Describe your issue"** (AI picks the request type and writes the title) is not finished: its page only says "coming soon" and nothing links to it.
- Chat updates by asking the server every few seconds, not with WebSockets.
- Payments work in Moyasar test mode, and subscriptions are renewed by hand; there is no automatic charge.
- Leave days are calendar days, so weekends and holidays are counted.
- Nobody can approve their own request, so a company needs a second HR employee to approve the first one's leave.
- Approving a resignation records the decision only; it does not close the employee's account.
- The project is set up for local use (SQLite and the Django development server) and is not deployed.

## Use of AI Tools

AI tools were used while building this project, as the instructor allowed, to help with writing and debugging code, tests and documentation.
