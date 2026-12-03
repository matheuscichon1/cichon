-- Schema otimizado para o plano gratuito do Supabase (PostgreSQL - até 500 MB)
-- Execute este script no SQL Editor do seu projeto Supabase.

create extension if not exists "pgcrypto";

create table if not exists public.review_batches (
    id uuid primary key default gen_random_uuid(),
    created_at timestamptz not null default now(),
    source text not null default 'xml' check (source in ('xml', 'json', 'sample')),
    total_files integer not null default 0,
    approved_count integer not null default 0,
    warning_count integer not null default 0,
    rejected_count integer not null default 0,
    total_issues integer not null default 0
);

create table if not exists public.review_reports (
    id uuid primary key default gen_random_uuid(),
    batch_id uuid not null references public.review_batches(id) on delete cascade,
    created_at timestamptz not null default now(),
    filename text not null,
    document_type text not null,
    status text not null check (status in ('aprovada', 'aprovada_com_alertas', 'reprovada')),
    emitter_document text,
    total_value text,
    issues_count integer not null default 0,
    report_json jsonb not null
);

create index if not exists idx_review_batches_created_at on public.review_batches (created_at desc);
create index if not exists idx_review_reports_batch_id on public.review_reports (batch_id);

-- Row Level Security (RLS)
alter table public.review_batches enable row level security;
alter table public.review_reports enable row level security;

-- Política básica para uso com service_role ou chave anon em ambiente controlado
create policy "Permitir leitura e escrita autenticada em review_batches"
    on public.review_batches
    for all
    using (true)
    with check (true);

create policy "Permitir leitura e escrita autenticada em review_reports"
    on public.review_reports
    for all
    using (true)
    with check (true);
