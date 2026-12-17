# todo-api

A JSON REST API for to-do lists, built with **Flask** and **PostgreSQL**.

Each user has their own lists, and each list holds elements (tasks) that can be
checked or unchecked. Authentication uses **server-side sessions**: the browser
only holds a random token in an `HttpOnly` cookie, and the database stores its
SHA-256 hash.

## Features

- Sign up, log in, log out, and "who am I"
- Lists: create, read, rename, delete
- Elements: create, read, edit (name, content, checked state), delete
- Every user only ever sees and changes **their own** data
- Every error, including Flask's own 404/405/500, is returned as JSON:
  `{"error": "..."}`

## Requirements

- Python 3.11+ (developed on 3.14)
- PostgreSQL

## Installation

```sh
git clone https://github.com/dised82/todo_api.git todo-api
cd todo-api
python -m venv venv
venv/bin/pip install -r requirements.txt
```

## Database

The SQL scripts live in `app/data/` and are run as the `postgres` superuser with
`run_db.sh`. Run them **in this order**:

```sh
sh app/data/run_db.sh app/data/role.sql   # 1. the todo_conn role, with access to this database only
sh app/data/run_db.sh app/data/db.sql     # 2. the to_do database, its tables and the privileges
```

> ⚠️ `db.sql` starts with `drop database if exists to_do`: running it again
> **deletes all the data**.

Before running `role.sql`, choose your own password for the `todo_conn` role,
then use the same one in `DATABASE_URL` (see below).

### Tables

| Table | Content |
| --- | --- |
| `users` | `id`, `name`, `username` (unique, max 25), `password_hash` (argon2), `created_at` |
| `list` | `id`, `name`, `user_id` |
| `element` | `id`, `list_id`, `user_id`, `name`, `content`, `state` (checked or not) |
| `session` | `token_hash` (SHA-256), `user_id`, `created_at`, `last_seen`, `expire_at` |

Deleting a user deletes their lists, elements and sessions (`on delete cascade`).

## Configuration

The settings live in `app/config.py`. They can be overridden with environment variables:

| Variable | Use |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection string, e.g. `postgresql://todo_conn:<password>@localhost:5432/to_do` |
| `SECRET_KEY` | Flask secret key (not used by the sessions, which are server-side) |

Session settings (in `config`):

| Setting | Default | Meaning |
| --- | --- | --- |
| `SESSION_LIFETIME` | 7 days | absolute lifetime of a session |
| `SESSION_IDLE_TIMEOUT` | 1 day | a session unused for this long is closed |
| `AUTH_COOKIE_NAME` | `todo_session` | name of the session cookie |
| `SESSION_COOKIE_SECURE` | `False` (`True` in `prod_config`) | cookie only sent over HTTPS |

To use the production settings: `create_app(prod_config)`.

## Running

```sh
venv/bin/python run.py
```

The API listens on `http://127.0.0.1:5000`. `app.run()` is Flask's
**development** server; use a WSGI server (for example gunicorn) in production.

## API

All bodies are JSON. Routes marked 🔒 need the session cookie set by `/auth/login`.

### Authentication

| Method | Route | Body | Success |
| --- | --- | --- | --- |
| `POST` | `/auth/signup` | `{"username", "password"}` | `201` + the user |
| `POST` | `/auth/login` | `{"username", "password"}` | `200` + the user + session cookie |
| `GET` | `/auth/me` 🔒 | — | `200` + the user |
| `POST` | `/auth/logout` | — | `200`, session deleted and cookie cleared |

Rules: the username is 1 to 25 characters, the password at least 8 characters.

### Lists 🔒

| Method | Route | Body | Success |
| --- | --- | --- | --- |
| `GET` | `/lists` | — | `200` + my lists |
| `POST` | `/lists` | `{"name"}` | `201` + the list |
| `GET` | `/lists/<id>` | — | `200` + the list with its `elements` |
| `PATCH` | `/lists/<id>` | `{"name"}` | `200` + the list |
| `DELETE` | `/lists/<id>` | — | `200` + the deleted list (its elements go too) |

A list name is 1 to 255 characters. Two lists may have the same name.

### Elements 🔒

| Method | Route | Body | Success |
| --- | --- | --- | --- |
| `POST` | `/lists/<id>/elements` | `{"name", "content"?}` | `201` + the element |
| `GET` | `/lists/<id>/elements/<element_id>` | — | `200` + the element |
| `PATCH` | `/lists/<id>/elements/<element_id>` | any of `{"name", "content", "state"}` | `200` + the element |
| `DELETE` | `/lists/<id>/elements/<element_id>` | — | `200` + the deleted element |

`content` defaults to the name. `state` must be a JSON boolean (`true` / `false`).
Any other field sent to `PATCH` (`id`, `list_id`, `user_id`…) is ignored.

`GET /` returns the list of all routes.

### Errors

| Code | When |
| --- | --- |
| `400` | invalid input (`{"error": "name is required"}`…) |
| `401` | not logged in, or wrong username / password |
| `404` | unknown route, or a list / element that does not exist **or is not yours** |
| `405` | wrong HTTP method (the `Allow` header lists the right ones) |
| `409` | username already taken |
| `500` | server error, with no internal details (they go to the logs) |

### Example with curl

```sh
# sign up, then log in (the cookie is saved in cookies.txt)
curl -X POST localhost:5000/auth/signup -H 'Content-Type: application/json' \
     -d '{"username": "dox", "password": "a-long-password"}'
curl -X POST localhost:5000/auth/login -H 'Content-Type: application/json' \
     -d '{"username": "dox", "password": "a-long-password"}' -c cookies.txt

# create a list, add an element, check it
curl -X POST localhost:5000/lists -b cookies.txt \
     -H 'Content-Type: application/json' -d '{"name": "groceries"}'
curl -X POST localhost:5000/lists/1/elements -b cookies.txt \
     -H 'Content-Type: application/json' -d '{"name": "milk"}'
curl -X PATCH localhost:5000/lists/1/elements/1 -b cookies.txt \
     -H 'Content-Type: application/json' -d '{"state": true}'

# read the list, then log out
curl localhost:5000/lists/1 -b cookies.txt
curl -X POST localhost:5000/auth/logout -b cookies.txt -c cookies.txt
```

## Security

- Passwords are hashed with **argon2**; the hash never leaves the server.
- The session token is random (`secrets.token_urlsafe`); only its SHA-256 hash
  is stored, so a database leak does not give usable cookies.
- Sessions expire after `SESSION_LIFETIME`, or after `SESSION_IDLE_TIMEOUT`
  without use. Logging out deletes the session in the database, so a copied
  cookie stops working.
- The cookie is `HttpOnly` (JavaScript cannot read it), `SameSite=Lax`, and
  `Secure` in production.
- Every query on lists and elements filters on the logged-in user's id; someone
  else's data answers `404`, so ids cannot be probed.
- All input is validated before reaching the database; SQL is built with
  `psycopg.sql` (no string formatting).

## Tests

The tests use the real database (each test creates temporary users and deletes them).

```sh
venv/bin/python -m unittest -v
```

## Project structure

```
app/
├── __init__.py        create_app(): config, error handlers, blueprints
├── config.py          settings (dev / prod) and database URL
├── data/
│   ├── conn.py        Connexion: get_x, get_all, post, patch, delete
│   ├── db.py          connection pool and transactions
│   ├── models.py      dataclasses: user, do_list, element
│   ├── role.sql       database role
│   ├── db.sql         database and tables
│   └── run_db.sh      runs a .sql file as postgres
├── routes/
│   ├── auth.py        /auth/*
│   ├── lists.py       /lists/* (lists and elements)
│   ├── routes.py      / (list of routes)
│   └── errors.py      errors → JSON
└── tools/
    ├── auth.py        session cookie + login_required
    ├── conn_inst.py   the shared database connection
    ├── errors.py      AppError and its subclasses (400, 401, 404, 409)
    ├── funcs.py       business logic and validation
    └── session.py     server-side sessions
tests/                 unittest suite
run.py                 development server
```
