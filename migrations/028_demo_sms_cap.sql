-- migrations/028_demo_sms_cap.sql
-- Add demo SMS cap tracking for demo schools

ALTER TABLE schoolpay.schools
ADD COLUMN IF NOT EXISTS demo_sms_count integer DEFAULT 0,
ADD COLUMN IF NOT EXISTS demo_sms_cap integer DEFAULT 20;
