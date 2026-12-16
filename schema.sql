-- Run in Supabase SQL Editor only if you want to create the tables manually.
-- Existing public.report table is preserved; this adds the separate claims table.
create table if not exists public.report (
  id bigserial primary key,
  report_type varchar(10) not null check (report_type in ('lost','found')),
  title varchar(120) not null,
  description text not null,
  category varchar(60) default 'Other',
  location varchar(180) not null,
  event_time varchar(80) not null,
  reporter_name varchar(100) not null,
  phone varchar(25) not null,
  image_url varchar(500),
  status varchar(20) default 'pending',
  claim_note text,
  created_at timestamp default now()
);

create table if not exists public.claim (
  id bigserial primary key,
  report_id bigint not null references public.report(id) on delete cascade,
  claimant_name varchar(100) not null,
  claimant_phone varchar(25) not null,
  claim_note text not null,
  status varchar(20) not null default 'pending',
  created_at timestamp default now()
);
