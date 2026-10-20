-- migrations/016_demo_notification_routing.sql

ALTER TABLE schoolpay.schools
    ADD COLUMN IF NOT EXISTS demo_notification_phone TEXT DEFAULT NULL;
