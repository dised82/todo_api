-- this file is written for the psql client app for postgres sql do not use it for other clients

\c postgres 

drop database if exists to_do;
create database to_do;

\c to_do

-- grant privileges to the role we created with  the script role.sql
-- for the existing tables :
grant select, insert, update, delete
on all tables in schema public
to todo_conn;

grant usage, select 
on all sequences in schema public
to todo_conn;

-- for the future tables :
alter default privileges in schema public
grant select, insert, update, delete  on tables 
to todo_conn;

alter default privileges in schema public
grant usage, select on sequences
to todo_conn;

create table users(
  id serial primary key,
  name varchar(255),
  username varchar(25) unique,
  password_hash text not null,
  created_at timestamptz default now()
);

create table list(
  id serial primary key,
  name varchar(255),
  user_id integer not null,
  foreign key (user_id) references users(id)
  on delete cascade
);

create table element(
  id serial primary key,
  list_id integer not null,
  user_id integer not null,
  name varchar(255),
  content text,
  state boolean not null default False,
  foreign key (user_id) references users(id)
  on delete cascade,
  foreign key (list_id) references list(id)
  on delete cascade
);

-- this table will store the session as there will be on the seerver side fo more control on the connections 
create table session(
  token_hash varchar primary key,
  user_id integer not null,
  created_at timestamptz default now(),
  last_seen timestamptz default now(),
  expire_at timestamptz not null,
  foreign key (user_id) references users(id)
  on delete cascade
);

create index session_user_id_idx on session(user_id); -- the index is created to improve the performace on disconnction and delete if the table is too big 
