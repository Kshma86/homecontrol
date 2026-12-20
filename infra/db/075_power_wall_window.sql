begin;
set local lock_timeout='3s';
alter table hc.power_wall_policy add column if not exists scheduler_mode text not null default 'random' check (scheduler_mode in ('random','window'));
commit;
