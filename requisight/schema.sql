create extension if not exists vector;

create table if not exists accounts (
    login text primary key,
    name text not null,
    about jsonb not null default '{}',
    read_at timestamptz not null default now()
);

create table if not exists files (
    login text not null references accounts on delete cascade,
    number integer not null,
    repo text not null,
    version text not null,
    path text not null,
    body text not null,
    primary key (login, number)
);

create table if not exists fragments (
    login text not null references accounts on delete cascade,
    number integer not null,
    file integer not null,
    first integer not null,
    last integer not null,
    signs jsonb not null,
    vector halfvec(384) not null,
    primary key (login, number)
);

create table if not exists reports (
    mark text primary key,
    login text not null references accounts on delete cascade,
    events jsonb not null
);

create table if not exists visits (
    day date not null,
    visitor text not null,
    number integer not null,
    primary key (day, visitor)
);

create table if not exists spending (
    day date primary key,
    neurons double precision not null
);
