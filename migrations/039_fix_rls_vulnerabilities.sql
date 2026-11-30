-- 1. Enable RLS on backend-only tables (no policies = deny for anon/authenticated;
--    service_role bypasses RLS, so the backend keeps working)
ALTER TABLE schoolpay.platform_users    ENABLE ROW LEVEL SECURITY;
ALTER TABLE schoolpay.platform_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE schoolpay.scheduler_locks   ENABLE ROW LEVEL SECURITY;

-- 2. Make the views respect the caller's permissions
ALTER VIEW schoolpay.v_class_collection_summary SET (security_invoker = true);
ALTER VIEW schoolpay.v_class_summary            SET (security_invoker = true);
ALTER VIEW schoolpay.v_daily_collection         SET (security_invoker = true);
ALTER VIEW schoolpay.v_platform_overview        SET (security_invoker = true);
ALTER VIEW schoolpay.v_school_term_dashboard    SET (security_invoker = true);
ALTER VIEW schoolpay.v_student_fee_status       SET (security_invoker = true);

-- 3. Defence in depth: remove direct access for the public-facing roles
REVOKE ALL ON schoolpay.platform_users, schoolpay.platform_settings,
              schoolpay.scheduler_locks,
              schoolpay.v_class_collection_summary, schoolpay.v_class_summary,
              schoolpay.v_daily_collection, schoolpay.v_platform_overview,
              schoolpay.v_school_term_dashboard, schoolpay.v_student_fee_status
FROM anon, authenticated;