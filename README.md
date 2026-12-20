# devHive — Internal Communication Platform for Companies

> devHive helps employees at small companies send their requests to HR, IT and their manager, then follow them and discuss them in one place, instead of in emails that get lost with no idea where things stand.

Final project for the Python Web Development bootcamp (Django SaaS).

---

## Team

| Name | name|
|---|---|
| Abdullah Alharbi | Saleh Alshegeha

---

## The Problem

At small companies, employee requests travel through email and WhatsApp:
- An employee sends a leave request and has no idea where it is: with the manager? With HR?
- Device and account issues get buried in messages, with no clear owner.
- A manager approves a leave without knowing someone else on the team is off the same days.
- Questions and answers about a request are scattered across several places.

## The Solution

A SaaS platform where a company signs up and invites its employees. Every conversation starts as a request with an owner, a status and a current assignee, and the discussion happens inside the request itself. Employees can also message each other directly, and an AI assistant organizes new requests and summarizes long discussions.

---

## Roles

| Role | Permissions |
|---|---|
| **Manager** | Approves or rejects their team's requests, invites employees, posts announcements, creates projects and assigns tasks |
| **HR** | Gives final approval on leave after the manager, issues certificates, manages leave balances |
| **IT** | Picks up IT tickets and updates their status until resolved |
| **Staff** | Submits and tracks requests, replies in comments, messages colleagues |

Managers, HR and IT are employees too, so they can do everything staff can, plus their role's permissions.

---

## Features

- [ ] Company sign-up (creates the company and the manager account in one step)
- [ ] Joining a company through a unique invitation link per employee
- [ ] Log in / log out, with each role redirected to its own home page
- [ ] Leave requests: Staff → Manager → HR, with the balance deducted after HR approval
- [ ] IT tickets: New → In progress → Resolved → confirmed by the employee or reopened
- [ ] Certificate requests: HR uploads the file and the employee downloads it from the same request
- [ ] Comments inside every request
- [ ] Full history of every status change
- [ ] Company announcements, with pinning, department targeting and read tracking
- [ ] Direct and group messaging between employees of the same company, updated live
- [ ] Projects and tasks: the manager assigns tasks, follows progress on a board, and sees each employee's workload
- [ ] Departments page: each department's manager, members, projects and announcements
- [ ] Employee profiles: email, phone, job title, department and current work
- [ ] Notifications in the app (the bell) and by email for tasks, requests and announcements
- [ ] **"Describe your issue":** the employee writes in their own words, and AI picks the request type, department and priority, and writes the title
- [ ] **"Summarize conversation":** a 3-point summary of any long discussion
- [ ] Manager warning when a leave overlaps with teammates' leaves
- [ ] Subscriptions and payments with Moyasar (test mode)
- [ ] Light/dark mode that persists across pages
- [ ] Responsive design for phone, tablet and desktop
- [ ] Customized Django Admin (columns, search, filters)

> Tick each box ✅ as you finish the feature.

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


- <img width="403" height="317" alt="image" src="https://github.com/user-attachments/assets/a54c8bb3-ebda-4a2f-9a3f-ec9f63fcc981" />
