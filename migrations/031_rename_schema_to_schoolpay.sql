-- Rename the previous application schema back to schoolpay.
--
-- Safety model:
-- - Moves objects in-place; it does not copy data or drop the old schema.
-- - Aborts if both schemas contain objects, because merging two live schemas
--   would be ambiguous and could break references.
-- - Recreates the invoice payment trigger function after the move because
--   PL/pgSQL function bodies are not rewritten by ALTER FUNCTION SET SCHEMA.
--
-- Before running:
-- 1. Deploy code configured with DB_SCHEMA=schoolpay.
-- 2. In Supabase API settings, expose/use the schoolpay schema.
-- 3. Keep the old schema exposed only during the deployment window if needed.

BEGIN;

DO $$
DECLARE
  old_schema constant text := 'bursara';
  new_schema constant text := 'schoolpay';
  old_object_count integer;
  new_object_count integer;
  r record;
BEGIN
  CREATE SCHEMA IF NOT EXISTS schoolpay;

  SELECT COUNT(*)
    INTO old_object_count
    FROM (
      SELECT c.oid
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
       WHERE n.nspname = old_schema
         AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
      UNION ALL
      SELECT p.oid
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
       WHERE n.nspname = old_schema
      UNION ALL
      SELECT t.oid
        FROM pg_type t
        JOIN pg_namespace n ON n.oid = t.typnamespace
       WHERE n.nspname = old_schema
         AND t.typtype IN ('b', 'c', 'd', 'e', 'r')
    ) objects;

  IF old_object_count = 0 THEN
    RAISE NOTICE 'Schema % has no movable relations; leaving database unchanged.', old_schema;
    RETURN;
  END IF;

  SELECT COUNT(*)
    INTO new_object_count
    FROM (
      SELECT c.oid
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
       WHERE n.nspname = new_schema
         AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
      UNION ALL
      SELECT p.oid
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
       WHERE n.nspname = new_schema
      UNION ALL
      SELECT t.oid
        FROM pg_type t
        JOIN pg_namespace n ON n.oid = t.typnamespace
       WHERE n.nspname = new_schema
         AND t.typtype IN ('b', 'c', 'd', 'e', 'r')
    ) objects;

  IF new_object_count > 0 THEN
    RAISE EXCEPTION
      'Refusing to move %.% objects because schema % already has % objects.',
      old_schema, old_object_count, new_schema, new_object_count;
  END IF;

  FOR r IN
    SELECT c.relname, c.relkind
      FROM pg_class c
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = old_schema
       AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
     ORDER BY CASE c.relkind
       WHEN 'r' THEN 1
       WHEN 'p' THEN 1
       WHEN 'f' THEN 1
       WHEN 'S' THEN 2
       WHEN 'v' THEN 3
       WHEN 'm' THEN 4
       ELSE 5
     END, c.relname
  LOOP
    EXECUTE format(
      'ALTER %s %I.%I SET SCHEMA %I',
      CASE r.relkind
        WHEN 'v' THEN 'VIEW'
        WHEN 'm' THEN 'MATERIALIZED VIEW'
        WHEN 'S' THEN 'SEQUENCE'
        ELSE 'TABLE'
      END,
      old_schema,
      r.relname,
      new_schema
    );
  END LOOP;

  FOR r IN
    SELECT p.proname AS function_name,
           pg_get_function_identity_arguments(p.oid) AS args
      FROM pg_proc p
      JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = old_schema
  LOOP
    EXECUTE format(
      'ALTER FUNCTION %I.%I(%s) SET SCHEMA %I',
      old_schema,
      r.function_name,
      r.args,
      new_schema
    );
  END LOOP;

  FOR r IN
    SELECT t.typname
      FROM pg_type t
      JOIN pg_namespace n ON n.oid = t.typnamespace
     WHERE n.nspname = old_schema
       AND t.typtype IN ('b', 'c', 'd', 'e', 'r')
       AND NOT EXISTS (
         SELECT 1 FROM pg_class c
          WHERE c.reltype = t.oid
            OR c.reltoastrelid = t.oid
       )
  LOOP
    EXECUTE format('ALTER TYPE %I.%I SET SCHEMA %I', old_schema, r.typname, new_schema);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION schoolpay.update_invoice_on_payment()
RETURNS TRIGGER AS $$
DECLARE
  v_amount_paid NUMERIC;
BEGIN
  SELECT COALESCE(SUM(amount), 0)
    INTO v_amount_paid
    FROM schoolpay.payments
   WHERE invoice_id = NEW.invoice_id
     AND status = 'success'
     AND is_voided = false;

  UPDATE schoolpay.invoices
     SET amount_paid = v_amount_paid,
         status = CASE
           WHEN v_amount_paid <= 0            THEN 'unpaid'
           WHEN v_amount_paid >= total_amount THEN 'paid'
           ELSE                                    'partial'
         END,
         updated_at = NOW()
   WHERE id = NEW.invoice_id;

  RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

ALTER DATABASE postgres SET search_path TO schoolpay, public;
ALTER ROLE anon SET search_path TO schoolpay, public;
ALTER ROLE authenticated SET search_path TO schoolpay, public;
ALTER ROLE service_role SET search_path TO schoolpay, public;

GRANT USAGE ON SCHEMA schoolpay TO anon, authenticated, service_role;
GRANT ALL ON ALL TABLES IN SCHEMA schoolpay TO service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA schoolpay TO service_role;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA schoolpay TO service_role;

COMMIT;

-- Verification:
-- SELECT table_schema, table_name
-- FROM information_schema.tables
-- WHERE table_schema IN ('schoolpay', 'bursara')
-- ORDER BY table_schema, table_name;
--
-- Cleanup, after the app has been verified in production:
-- DROP SCHEMA bursara;
