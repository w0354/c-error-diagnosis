-- Run once in the Supabase SQL Editor.
create table if not exists public.redo_attempts (
    id uuid primary key default gen_random_uuid(),
    record_uuid uuid not null references public.records(id) on delete cascade,
    owner_code text not null,
    mode text not null check (mode in ('original', 'practice')),
    submitted_code text not null,
    compiler_status text,
    verdict text not null,
    reason text,
    suggestion text,
    created_at timestamptz not null default now()
);

create index if not exists redo_attempts_record_created_idx
    on public.redo_attempts (record_uuid, created_at desc);

alter table public.redo_attempts enable row level security;
