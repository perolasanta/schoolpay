-- Repair moved database objects whose SQL bodies still reference bursara.
--
-- Use this after moving the app schema to schoolpay. It fixes stored
-- functions and ordinary views, which are used by the dashboard pages
-- for students, invoices, reports, daily collections, and summaries.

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
        v_fixed_definition := replace(v_definition, 'bursara.', 'schoolpay.');
        v_fixed_definition := replace(v_fixed_definition, 'SET search_path TO bursara, public', 'SET search_path TO schoolpay, public');
        v_fixed_definition := replace(v_fixed_definition, 'SET search_path = bursara, public', 'SET search_path = schoolpay, public');
        v_fixed_definition := replace(v_fixed_definition, 'Bursara Demo School', 'SchoolPay Demo School');
        v_fixed_definition := replace(v_fixed_definition, 'demo@bursara.com.ng', 'demo@schoolpay.com.ng');

        IF v_fixed_definition IS DISTINCT FROM v_definition THEN
            EXECUTE v_fixed_definition;
        END IF;
    END LOOP;
END $$;

DO $$
DECLARE
    r record;
    v_definition text;
    v_fixed_definition text;
BEGIN
    FOR r IN
        SELECT c.oid, c.relname AS view_name
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'schoolpay'
          AND c.relkind = 'v'
        ORDER BY c.relname
    LOOP
        v_definition := pg_get_viewdef(r.oid, true);
        v_fixed_definition := replace(v_definition, 'bursara.', 'schoolpay.');

        IF v_fixed_definition IS DISTINCT FROM v_definition THEN
            EXECUTE format(
                'CREATE OR REPLACE VIEW schoolpay.%I AS %s',
                r.view_name,
                v_fixed_definition
            );
        END IF;
    END LOOP;
END $$;

GRANT SELECT ON ALL TABLES IN SCHEMA schoolpay TO service_role;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA schoolpay TO service_role;

COMMIT;
