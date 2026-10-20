-- Platform settings for pricing controls
-- NOTE: Adjust schema name if needed.

create table if not exists schoolpay.platform_settings (
  id                   int primary key default 1,
  onboarding_fee_small numeric not null default 75000,
  onboarding_fee_medium numeric not null default 100000,
  onboarding_fee_large numeric not null default 150000,
  sms_unit_price       numeric not null default 15000,
  bank_name            text,
  bank_account_name    text,
  bank_account_number  text,
  paystack_payment_link text,
  updated_at           timestamptz not null default now()
);

insert into schoolpay.platform_settings (id)
values (1)
on conflict (id) do nothing;

alter table if exists schoolpay.schools
  add column if not exists onboarding_fee_paid boolean not null default false;

alter table if exists schoolpay.platform_subscriptions
  add column if not exists onboarding_fee_amount numeric not null default 0,
  add column if not exists includes_onboarding_fee boolean not null default false;
