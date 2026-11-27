-- Optional reference schema for Supabase SQL Editor.
-- The Flask app creates this table automatically on startup.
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
