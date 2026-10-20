ALTER TABLE schoolpay.platform_subscriptions
DROP CONSTRAINT IF EXISTS platform_subscriptions_status_check;

ALTER TABLE schoolpay.platform_subscriptions
ADD CONSTRAINT platform_subscriptions_status_check
CHECK ((status = ANY (ARRAY['pending'::text, 'paid'::text, 'overdue'::text, 'waived'::text, 'suspended'::text])));
