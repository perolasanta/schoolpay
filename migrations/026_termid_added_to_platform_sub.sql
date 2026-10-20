ALTER TABLE schoolpay.platform_subscriptions
ADD COLUMN term_id uuid;

ALTER TABLE schoolpay.platform_subscriptions
ADD CONSTRAINT platform_subscriptions_term_fk
FOREIGN KEY (term_id)
REFERENCES schoolpay.terms(id)
ON DELETE SET NULL;


-- ADDING THIS INDEX CAUSES SLOW MIGRATION, SO COMMENTING OUT FOR NOW. CAN ADD LATER IF NEEDED.
-- CREATE INDEX IF NOT EXISTS platform_subscriptions_school_term_idx
-- ON schoolpay.platform_subscriptions (school_id, term_id);
