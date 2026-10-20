-- Create a lightweight, TTL-based lock to prevent multi-worker schedulers
-- from running the same job concurrently.

create table if not exists schoolpay.scheduler_locks (
    lock_name text primary key,
    locked_until timestamptz not null,
    locked_by text not null,
    updated_at timestamptz not null default now()
);

create or replace function schoolpay.acquire_scheduler_lock(
    p_lock_name text,
    p_ttl_seconds int,
    p_owner text
) returns boolean
language plpgsql
as $$
declare
    now_ts timestamptz := now();
    rows int;
begin
    insert into schoolpay.scheduler_locks (lock_name, locked_until, locked_by, updated_at)
    values (
        p_lock_name,
        now_ts + make_interval(secs => p_ttl_seconds),
        p_owner,
        now_ts
    )
    on conflict (lock_name) do update
        set locked_until = excluded.locked_until,
            locked_by = excluded.locked_by,
            updated_at = excluded.updated_at
        where schoolpay.scheduler_locks.locked_until < now();

    get diagnostics rows = row_count;
    return rows = 1;
end;
$$;

grant execute on function schoolpay.acquire_scheduler_lock(text, int, text) to service_role;
