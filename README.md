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


## Deployment (Railway)

Live: **https://YOUR-APP.up.railway.app** <!-- replace with the real link -->

The app runs on [Railway](https://railway.app) with PostgreSQL. The `Procfile` runs, on every deploy:
`migrate` → `collectstatic` → `ensure_superuser` → `gunicorn config.wsgi`.

1. New Project → Deploy from GitHub repo, then add a **PostgreSQL** database to the same project.
2. In the web service **Variables**, set `DATABASE_URL=${{Postgres.DATABASE_URL}}`, `SECRET_KEY`, `DEBUG=False`,
   `DJANGO_SUPERUSER_USERNAME` / `EMAIL` / `PASSWORD`, and the optional keys from `.env.example`.
3. Settings → Networking → **Generate Domain**. The domain is trusted automatically (`RAILWAY_PUBLIC_DOMAIN`).
4. Demo data (optional, safe to run twice): `python manage.py seed_demo`.

Static files are served by WhiteNoise. Uploaded files need a Railway volume (`MEDIA_ROOT`), or they are lost on redeploy.
