-- migrations/019_fix_hardcoded_schema_refs.sql
--
-- Fixes hardcoded schoolpay. references in trigger functions.
-- The schema rename in 018 moved the function but did not
-- rewrite its body — function bodies are not automatically updated.
-- Run in Supabase SQL editor.

BEGIN;

-- ── Recreate update_invoice_on_payment with correct schema ────
-- Original body referenced schoolpay.invoices and schoolpay.payments
-- Replaced with schoolpay.invoices and schoolpay.payments

CREATE OR REPLACE FUNCTION schoolpay.update_invoice_on_payment()
RETURNS TRIGGER AS $$
DECLARE
  v_amount_paid NUMERIC;
BEGIN
  -- Calculate total successful non-voided payments for this invoice
  SELECT COALESCE(SUM(amount), 0)
    INTO v_amount_paid
    FROM schoolpay.payments
   WHERE invoice_id = NEW.invoice_id
     AND status = 'success'
     AND is_voided = false;

  -- Update invoice with new totals and derived status
  UPDATE schoolpay.invoices
     SET amount_paid = v_amount_paid,
         status = CASE
           WHEN v_amount_paid <= 0                        THEN 'unpaid'
           WHEN v_amount_paid >= total_amount             THEN 'paid'
           ELSE                                                'partial'
         END,
         updated_at = NOW()
   WHERE id = NEW.invoice_id;

  RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- ── Verify the trigger is still attached ─────────────────────
-- The trigger itself should have moved with the payments table.
-- Run this to confirm — should return at least one row:
--
-- SELECT trigger_name, event_object_table, action_timing, event_manipulation
-- FROM information_schema.triggers
-- WHERE trigger_schema = 'schoolpay'
-- AND event_object_table = 'payments'
-- ORDER BY trigger_name;

COMMIT;
