# Attendance System for SK IT Centre#

A desktop attendance management system for **SK IT Centre**, built as part of the *Software Analysis and Design* course of IUBAT. The system works alongside the centre's existing fingerprint machine so employees can see their own attendance and the admin can manage and report on everyone's records.

> **Status:** Requirements and analysis phase

---

## Table of Contents

- [Project Background](#project-background)
- [Goals](#goals)
- [Stakeholders and User Roles](#stakeholders-and-user-roles)
- [Functional Requirements](#functional-requirements)
- [Non-Functional Requirements](#non-functional-requirements)
- [Constraints and Assumptions](#constraints-and-assumptions)
- [Open Issues to Clarify](#open-issues-to-clarify)
- [Planned Deliverables](#planned-deliverables)
- [Repository Structure](#repository-structure)
- [Getting Started](#getting-started)
- [Author](#author)

---

## Project Background

| Item | Detail |
|---|---|
| Client | SK IT Centre (US-based property preservation services) |
| Client representative | Tanzera Bashar, HR and Admin Manager |
| Size | 80+ people (employees, instructors, admin staff) |
| Operating hours | 7:30 PM to 4:30 AM |
| Current process | Fingerprint machine; reports compiled manually in Excel (about 2 hours per report) |
| Requirements source | Requirements Elicitation Questionnaire, dated 04/11/26 |

**Current problems:** employees cannot check their own attendance and timing each day, and report preparation is manual and slow.

## Goals

- Help employees be more sincere about their timing and attendance.
- Let employees view their own attendance records at any time.
- Cut down the roughly 2 hours of manual Excel report preparation.
- Reuse the existing fingerprint hardware, so no extra budget is needed.

## Stakeholders and User Roles

| Role | Permissions |
|---|---|
| **Employee** (primary user) | View **only their own** attendance records; submit leave requests; receive notifications |
| **Admin** (HR and Admin) | View all employees' records; approve/reject leave requests; generate and export reports; administer and maintain the system |

Instructors and other staff are tracked the same way as employees.

## Functional Requirements

| ID | Requirement |
|---|---|
| FR-01 | Capture attendance through the **fingerprint device and the software** |
| FR-02 | Integrate with the existing **fingerprint database** |
| FR-03 | Record attendance **per day**, with **check-in and check-out times** |
| FR-04 | Track attendance for employees, instructors, and staff |
| FR-05 | Mark each day as **Late** or **Absent**, and show this status in the software |
| FR-06 | Employees can **submit leave requests** through the system |
| FR-07 | Admin has final authority to approve changes and leave requests |
| FR-08 | Employees can view only their own records; admin can view all |
| FR-09 | Submitted attendance records are **not editable** |
| FR-10 | **Daily** and **monthly** reports, **per employee** |
| FR-11 | Export reports to **Excel** |
| FR-12 | Dashboard showing attendance summaries with the **monthly report** |
| FR-13 | Send **notifications to employees** (e.g., for absences) |

**Out of scope (per questionnaire):** parent/guardian notifications, student/course/batch management, and a minimum attendance percentage rule.

## Non-Functional Requirements

| Category | Requirement |
|---|---|
| Platform | Desktop application |
| Concurrency | 50+ concurrent users at peak |
| Performance | Minimum response time when recording attendance and generating reports |
| Availability | Full availability during operating hours (7:30 PM to 4:30 AM) |
| Offline support | Not required |
| Security | Fingerprint-based authentication |
| Data retention | Records kept for **1 year** |
| Language | English |
| Usability | No formal user training will be available, so the interface must be self-explanatory |

## Constraints and Assumptions

- **Budget:** none, because the fingerprint hardware is already in place.
- **Timeline:** system operational within **2 months**.
- **Existing infrastructure:** fingerprint machine, computers, internet connection.
- **Legal/privacy policies:** none specified.
- **Technology restrictions:** none specified.

## Open Issues to Clarify

These points came up while reading the questionnaire and should be confirmed with the client:

1. **Edits vs. approval:** records are not editable (Q22), yet the admin has authority to approve changes to records (Q13). Clarify how corrections, such as a missed fingerprint scan, should be handled.
2. **Security:** the client asked for "just fingerprint" (Q34), but the system also needs separate Admin and Employee access. Confirm how users log in to the software.
3. **Overnight shifts:** operating hours cross midnight (7:30 PM to 4:30 AM), so "per day" attendance needs a clear rule for which date a shift belongs to.
4. **Late and absent rules:** the grace period and the cutoff for "Late" and "Absent" are not defined, and excused leave is not categorized.
5. **Backups:** backup frequency was not specified (only the 1-year retention).
6. **Follow-up contact:** the closing questions (additional requirements and the review contact) were left blank.

## Planned Deliverables

- [ ] Requirements elicitation questionnaire (completed)
- [ ] Software Requirements Specification (SRS)
- [ ] Use case diagram and use case descriptions
- [ ] Activity / sequence diagrams
- [ ] Class diagram
- [ ] ER diagram / database design
- [ ] UI wireframes
- [ ] Implementation
- [ ] Testing

## Repository Structure

```
.
├── docs/
│   └── SK_IT_Centre_Requirements_Questionnaire.pdf
├── diagrams/
├── src/
└── README.md
```

> Adjust this to match your actual folders as the project grows.

## Getting Started

```bash
# Clone the repository
git clone https://github.com/<your-username>/<repo-name>.git
cd <repo-name>
```

Setup and run instructions will be added once the implementation stack is finalized.

## Author

**Nur-A-Jannat Shuchi** (Student ID: 24203005)
**Saymon Hasan** (Student ID: 24203250)
**Tasnim zaman** (Student ID: 24203283)
**Farhana akter Puspa** (Student ID: 24203310)
BSc in Computer Science and Engineering, IUBAT, Dhaka, Bangladesh
Course: Software Analysis and Design (Lab 02)

*Requirements gathered from the questionnaire answered by Tanzera Bashar, HR and Admin Manager, SK IT Centre. Used for academic purposes only.*
