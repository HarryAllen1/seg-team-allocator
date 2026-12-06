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

The system has been deployed at [_insert url here_](*url*)

### Deploying to Cloudflare Containers

The Django app runs in a Cloudflare Container behind a Worker. Container filesystems
are ephemeral, so production uses PostgreSQL through `DATABASE_URL`; local
development continues to use SQLite. Cloudflare Containers currently require a
Workers Paid plan, and Workers, Durable Objects, and container usage can all be
billed.

1. Install Docker and a Node.js version supported by `cf` (currently 22.23+,
   24.22+, or 26.12+), then run `npm install`.
2. Sign in with `npx cf auth login`.
3. Create a PostgreSQL database with a provider that accepts direct connections.
   The database must be reachable from the container.
4. Copy `.env.production.example` to `.env.production`. Generate a key with
   `python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"`
   and set it as `DJANGO_SECRET_KEY`. Also set the database provider's
   `DATABASE_URL` and the actual Worker hostname in `DJANGO_ALLOWED_HOSTS` and
   `DJANGO_CSRF_TRUSTED_ORIGINS`. Include `container` in the allowed hosts.
5. Deploy with `npx cf deploy --secrets-file .env.production`.

The secrets file is ignored by Git. Do not commit it or use the sample accounts
and passwords on a public deployment. The container applies database migrations
when it starts. Container requests require Internet access to reach PostgreSQL;
the Worker routes the app to one container instance. Existing records in a local
`db.sqlite3` are not copied automatically; migrate any data you need separately.

For local development, the existing SQLite-based setup is unchanged. Set
`DJANGO_DEBUG=False` only when all production settings and secrets are present.

## Getting started

```
python3.12 -m venv venv
source venv/bin/activate          # On Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed             # Adds sample users
python manage.py runserver
```

Then open <http://127.0.0.1:8000/> and log in as `janedoe` (a superuser) or
`johndoe` (a member of staff). Both have the password `Allocation123`.

Students can create their own account from the home page. Student accounts can
view and update only their own profile; cohort import and allocation export are
restricted to superusers and staff.

Superusers and staff can create projects from the Projects page. Students only 
see the projects they have been added to, and only students can be added as project 
members.A project detail page lists its assigned users; only its creator can change 
its name, manage its members, assign or regenerate teams, or delete it. Team 
assignments are stored per project and use the existing allocation algorithm. Only 
the creator and project members can view project details; members see only their own 
team's roster, while the creator can see every team. User and cohort data remain global.

To try the student view, log in as any of the sample users created by `seed`
(for example `alice.ahmed`) with the password `Allocation123`.

Run `python manage.py unseed` to delete all users again.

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
