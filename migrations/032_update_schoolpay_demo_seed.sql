-- Refresh demo branding and reseed the demo tenant with SchoolPay demo data.
--
-- Run after the schema has been exposed as schoolpay. This updates existing
-- demo schools that were created under the previous product name, then calls
-- the current seed function to rebuild the demo data set.
--
-- Important: functions moved from the old schema can still contain hardcoded
-- bursara.table references inside their SQL/PL/pgSQL body. ALTER FUNCTION SET
-- SCHEMA does not rewrite function text, so fix stored function definitions
-- before any triggers or seed functions run.

BEGIN;

SET search_path TO schoolpay, public;

DO $$
DECLARE
    r record;
    v_definition text;
    v_fixed_definition text;
BEGIN
    FOR r IN
        SELECT p.oid::regprocedure AS function_signature
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'schoolpay'
    LOOP
        v_definition := pg_get_functiondef(r.function_signature);
        v_fixed_definition := v_definition;
        v_fixed_definition := replace(v_fixed_definition, 'bursara.', 'schoolpay.');
        v_fixed_definition := replace(v_fixed_definition, 'SET search_path TO bursara, public', 'SET search_path TO schoolpay, public');
        v_fixed_definition := replace(v_fixed_definition, 'SET search_path = bursara, public', 'SET search_path = schoolpay, public');
        v_fixed_definition := replace(v_fixed_definition, 'Bursara Demo School', 'SchoolPay Demo School');
        v_fixed_definition := replace(v_fixed_definition, 'demo@bursara.com.ng', 'demo@schoolpay.com.ng');

        IF v_fixed_definition IS DISTINCT FROM v_definition THEN
            EXECUTE v_fixed_definition;
        END IF;
    END LOOP;

    PERFORM 'schoolpay.seed_demo_school()'::regprocedure;
EXCEPTION
    WHEN undefined_function THEN
        RAISE EXCEPTION 'schoolpay.seed_demo_school() does not exist. Run migrations/024_demo_seed_function.sql first.';
END $$;

UPDATE schoolpay.schools
SET
    name = 'SchoolPay Demo School',
    subdomain = 'demo',
    email = COALESCE(NULLIF(email, ''), 'demo@schoolpay.com.ng'),
    mode = 'demo'
WHERE mode = 'demo';

SELECT schoolpay.seed_demo_school();

UPDATE schoolpay.schools
SET
    name = 'SchoolPay Demo School',
    subdomain = 'demo',
    email = COALESCE(NULLIF(email, ''), 'demo@schoolpay.com.ng'),
    mode = 'demo'
WHERE mode = 'demo';

COMMIT;



curl -H "Authorization: Bearer YOUR_TOKEN" \
  https://api.schoolpay.com.ng/api/v1/academic/sessions

curl -H "Authorization: Bearer YOUR_TOKEN" \
  https://api.schoolpay.com.ng/api/v1/academic/terms

curl -H "Authorization: Bearer YOUR_TOKEN" \
  https://api.schoolpay.com.ng/api/v1/academic/classes

curl -H "Authorization: Bearer YOUR_TOKEN" \
  https://api.schoolpay.com.ng/api/v1/students/class-summary

curl -H "Authorization: Bearer YOUR_TOKEN" \
  https://api.schoolpay.com.ng/api/v1/fees/invoices/summary

curl -H "Authorization: Bearer YOUR_TOKEN" \
  https://api.schoolpay.com.ng/api/v1/fees/invoices
