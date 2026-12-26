# Student online registration

Date: 2026-12-26. Status: waiting for approval.

## Why

Registrars and school admins type every new student's details by hand. The student or guardian should fill them in instead, and staff should only check and approve.

## Goals

- Each school has its own registration link and form.
- Only that school's admin or registrar can see, edit, approve or reject its applications.
- Approval creates the student record with no retyping.

## Not included

- Returning students (the registrar moves them up a grade as today).
- File uploads, email or text messages, a status page for applicants, online payment.
- Creating logins on approval. Staff add them later from Students.
- A QR code image. The admin copies the link and can use any QR maker.

## Approaches considered

1. **One link per school. Chosen.** Applicants cannot pick the wrong school, and staff do nothing until an application arrives. Anyone with the link can submit, so it needs spam limits.
2. One shared page with a school dropdown. Shows the whole client list and invites wrong choices.
3. One-time links sent by staff. Almost no spam, but staff still handle every student by hand.

## Decided with the owner

| Topic | Decision |
|---|---|
| Link | `enroll.html?school=<school-name>`. Fixed once made, even if the school is renamed. |
| Open or closed | A switch in the school admin's Settings. Off for every school at the start. |
| Applicants | New students and transferees |
| Fields | Full DepEd-style (below) |
| Documents | No uploads. Staff tick what they received. |
| Consent | Under 18: a parent or guardian gives their name and agrees. 18 and over: the student agrees. |
| Student number | The LRN (changed after the first build: it is the student's permanent number). Families get a random 6-digit Enrollment Transaction No. when they send the form, and staff search by it |
| Adding students | Only through the registration form. Add student was removed for the school admin and the registrar. |
| Walk-ins | **Register a walk-in** opens the same form for signed-in staff, even when registration is closed. It still needs consent and approval. |
| Log in | Created on approval. The student number is the log in name, with `-2` added if another school already uses it. The temporary password is the last name and 4 random digits, shown once and changed at first log in. |
| Section | Only the school admin may choose one on approval |
| Rejection | Needs a reason. Deleted after 7 days. |
| Telling the applicant | The school contacts them |
| Viewing details after approval | Everyone in the school who can already see that student |
| Editing details | School admin and registrar only |

"Everyone who can already see that student" keeps today's limits: a cashier sees the school's students, a teacher only students in their classes, a student only themselves, a parent only their own children.

## Form fields

- **Student:** new or transferee, last, first and middle name, name extension, birth date, sex, place of birth, mother tongue, LRN (12 digits, required except for K-1 and K-2). Without one, the transaction number is the student number until staff enter the LRN in Details; the log in name does not change
- **Enrollment:** grade level, strand (Grades 11 and 12 only), previous school
- **Contact:** home address, contact number, email (optional)
- **Family:** father's name and phone, mother's name and phone, guardian's name, relationship and phone. Parents are optional; the guardian is required.
- **Consent:** name of the person agreeing, and a required tick box linked to the privacy notice

Staff checklist: PSA birth certificate, report card (Form 138), certificate of good moral character, ID photo.

## How it works

1. The applicant opens the school's link. The page shows the school's name, or says registration is closed.
2. They submit. The page confirms that it was sent and that the school will contact them.
3. The admin and registrar see it under Enrollment, with a count of pending applications.
4. Staff open it, correct details if needed, tick documents, then approve or reject.
5. Approval creates the student and their details, removes the application, and writes an audit entry. Rejection keeps the reason for 7 days.

## Keeping schools apart

- The school of a new application comes from the link, on the server. It is never a field the applicant can change.
- Every staff request looks up applications by the signed-in user's own school. Another school's application answers "not found", the same as one that does not exist.
- A chosen section must belong to the same school.
- Tests cover School A's admin and registrar trying to list, open, edit, approve and reject School B's applications, and the reverse. They also cover cashier, teacher, student, parent and signed-out users being refused.

## Data

- `School`: `slug` (unique, filled in for existing schools) and `registration_open` (off by default).
- New app `enrollment`, with the usual models, selectors, services, serializers and views.
- `Application`: belongs to a school; the form fields, documents, consent name and time, status Pending or Rejected, reason, who decided and when.
- `StudentDetails`: one per student; the same details, copied on approval. Students added by hand can get one when staff edit them.

## API

- Open to the public: `GET` and `POST /api/v1/enroll/<school>/`
- Admin and registrar: `/api/v1/applications/` (list), `/<id>/` (view, edit), `/<id>/approve/`, `/<id>/reject/`
- Details of an approved student: `/api/v1/students/<id>/details/` (view for all who may see the student, edit for admin and registrar)

## Calls made by the builder

- **Two staff at once:** the application is locked during approval, so it cannot become two students.
- **Duplicates:** staff see a warning when the school already has the same LRN, or the same name and birth date. The public page never says so, because that would reveal who is enrolled.
- **Spam:** a limit per internet address, a hidden trap field, and at most 500 pending applications per school. The limit allows a computer lab sharing one address.
- **Suspended schools** show registration as closed.
- **The 7-day deletion** runs when applications are listed or submitted, because the project has no background jobs. If nobody uses Enrollment for a while, deletion waits until someone does.
- **Pending applications** do not expire.

## Risks

- This collects children's personal data. The privacy notice in `terms.html` is still a draft with blanks and does not mention this form. Finish it and have a lawyer check it before real families use the form.
- Letting cashiers and teachers view addresses, LRNs and parents' phones exposes more than their work needs.
