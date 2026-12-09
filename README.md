# Group Allocation system by Team Kangaroo

A group allocation system developed for the Small Group Project assignment of the Software Engineering Group Project module at King's College London.

## Team members

The members of the team are, in alphabetical order:

- Acelya Oksuz
- Harry Allen
- Maylin Kottarathil
- Ssuhaan Jaiin
- Vivash Pitroda

## Deployment

The system has been deployed on [python anywhere](https://harryallen.pythonanywhere.com/)

## Getting started

```
python3.12 -m venv venv
source venv/bin/activate          # On Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed             # Adds sample users, profiles and demo projects
python manage.py runserver
```

Then open <http://127.0.0.1:8000/> and log in as `janedoe` (a superuser) or
`johndoe` (a member of staff). Both have the password `Allocation123`.

Students can create their own account from the home page. Student accounts can
view and update only their own profile.

Empty, undecodable, or first name/last name/email (for registrations file) or email/c-score (for marks file) column-missing files are rejected. Missing gender, ethnicity columns or a blank value is read as not provided. Students are matched by email address ignoring case and surrounding spaces. If a student isn’t in a marks file but is in the registrations file, they are still saved as a user. If a student isn’t in a registration file but is in a marks file, they are ignored.

During import, a row is skipped, with its reason in `SaveResult.skipped`, and the rest of
the file is still saved, if its email:

- belongs to a staff or superuser account (not `User.is_student`), which a cohort file must never change, or
- is not used by any account yet, but is already another account's username,
  which would clash with the new student's username.

Skipped rows are listed on the upload page with their row number and reason.

Superusers and staff can create projects from the Projects page, where they choose the project's name and allocation rules. Students only see the projects they have been added to, and only students can be added as project members. A project detail page lists its assigned users; only its creator or a superuser can change its name, manage its members, assign or regenerate teams, or delete it. Team assignments are stored per project and follow that project's allocation settings. Only the creator, superusers and project members can view project details; members see only their own team's roster, while the creator and superusers can see every team. Cohort import is restricted to superusers and staff, and a project's teams can be exported as CSV by its creator or a superuser.

Each project's allocation settings set the team size and, for gender, ethnicity, workload, commitment and C-score, whether a rule must be met, should be met where possible (in priority order), or is ignored. Team cards are green when every rule is met, amber when a soft rule is missed, red when a hard rule is broken and grey when missing answers mean the team could still pass or fail a rule. The gender rule is about a student being the only one of their disclosed gender, so students who have not given a gender are not counted, and only a team where nobody has given a gender is shown as not fully checked. A Warnings box groups the problems by rule. Staff can move students between teams and place late students, and a project's creator or a superuser can import students into it from a CSV file.

Generated teams use unique adjective-animal combinations.

To try the student view, log in as any of the sample users created by `seed`
(for example `alice.ahmed`) with the password `Allocation123`.

The seed command creates 100 sample students with varied profile data, including
gender, ethnicity, workload, commitment and C-scores (with some answers left
blank), plus three projects in different states: an allocated group project, a
second project with different allocation rules, and an unallocated project.
Run `python manage.py unseed` to delete all users and their associated projects
and teams.

## Tests

Run all tests with `python manage.py test`. You can also run a part of them,
for example `python manage.py test allocations.tests.views`.

The project lifecycle integration test exercises project creation, member
assignment, team allocation, member visibility, CSV export and project deletion.
Run it with `python manage.py test allocations.tests.test_project_workflow`.

[Coverage.py](https://coverage.readthedocs.io/) measures which parts of the
code the tests run. Its settings are in `.coveragerc`.

```
coverage run manage.py test       # Run the tests while measuring coverage
coverage report                   # Show the coverage of each file
coverage html                     # Write a detailed report to htmlcov/
```

Open `htmlcov/index.html` in a browser to see exactly which lines and
branches are not tested. The report leaves out code that is not ours or that
is not worth testing, such as the virtual environment, migrations, settings
and the tests themselves.
