-- 045_report_card_workflow.sql
-- Additive, idempotent report-card approval/release workflow.
BEGIN;

CREATE TABLE IF NOT EXISTS schoolpay.report_cards (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    student_id uuid NOT NULL REFERENCES schoolpay.students(id) ON DELETE CASCADE,
    term_id uuid NOT NULL REFERENCES schoolpay.terms(id) ON DELETE CASCADE,
    session_id uuid NOT NULL REFERENCES schoolpay.academic_sessions(id) ON DELETE CASCADE,
    class_id uuid NOT NULL REFERENCES schoolpay.classes(id) ON DELETE CASCADE,
    arm varchar(10), status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','submitted','reviewed','approved','released')),
    revision integer NOT NULL DEFAULT 1 CHECK (revision > 0), submitted_by uuid, submitted_at timestamptz,
    reviewed_by uuid, reviewed_at timestamptz, approved_by uuid, approved_at timestamptz,
    released_by uuid, released_at timestamptz, hold_reason text, hold_checked_at timestamptz,
    public_token text UNIQUE, token_revoked_at timestamptz, current_snapshot_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT report_cards_student_term_unique UNIQUE (student_id, term_id)
);

CREATE TABLE IF NOT EXISTS schoolpay.report_card_snapshots (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    report_card_id uuid NOT NULL REFERENCES schoolpay.report_cards(id) ON DELETE CASCADE,
    revision integer NOT NULL, snapshot jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (report_card_id, revision)
);
CREATE TABLE IF NOT EXISTS schoolpay.report_card_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    report_card_id uuid NOT NULL REFERENCES schoolpay.report_cards(id) ON DELETE CASCADE,
    student_id uuid NOT NULL REFERENCES schoolpay.students(id) ON DELETE CASCADE,
    term_id uuid NOT NULL REFERENCES schoolpay.terms(id) ON DELETE CASCADE,
    from_status text, to_status text, action text NOT NULL, actor_id uuid, actor_role text, reason text, created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE schoolpay.report_settings ADD COLUMN IF NOT EXISTS hold_until_fees_cleared boolean NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS idx_report_cards_school_term ON schoolpay.report_cards(school_id, term_id);
CREATE INDEX IF NOT EXISTS idx_report_cards_school_student ON schoolpay.report_cards(school_id, student_id);
CREATE INDEX IF NOT EXISTS idx_report_cards_school_public_token ON schoolpay.report_cards(school_id, public_token);
CREATE INDEX IF NOT EXISTS idx_report_card_events_student_term ON schoolpay.report_card_events(school_id, student_id, term_id);
CREATE INDEX IF NOT EXISTS idx_report_card_snapshots_card ON schoolpay.report_card_snapshots(school_id, report_card_id, revision);

CREATE OR REPLACE FUNCTION schoolpay.reject_report_card_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'report_card_append_only'; END; $$;
DROP TRIGGER IF EXISTS report_card_snapshots_append_only ON schoolpay.report_card_snapshots;
CREATE TRIGGER report_card_snapshots_append_only BEFORE UPDATE OR DELETE ON schoolpay.report_card_snapshots FOR EACH ROW EXECUTE FUNCTION schoolpay.reject_report_card_append_only();
DROP TRIGGER IF EXISTS report_card_events_append_only ON schoolpay.report_card_events;
CREATE TRIGGER report_card_events_append_only BEFORE UPDATE OR DELETE ON schoolpay.report_card_events FOR EACH ROW EXECUTE FUNCTION schoolpay.reject_report_card_append_only();

DO $do$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['report_cards','report_card_snapshots','report_card_events'] LOOP
  EXECUTE format('ALTER TABLE schoolpay.%I ENABLE ROW LEVEL SECURITY', t);
  EXECUTE format('ALTER TABLE schoolpay.%I FORCE ROW LEVEL SECURITY', t);
  EXECUTE format('DROP POLICY IF EXISTS service_role_bypass ON schoolpay.%I', t);
  EXECUTE format('CREATE POLICY service_role_bypass ON schoolpay.%I FOR ALL TO service_role USING (true) WITH CHECK (true)', t);
  EXECUTE format('DROP POLICY IF EXISTS report_cards_read_own ON schoolpay.%I', t);
  EXECUTE format('CREATE POLICY report_cards_read_own ON schoolpay.%I FOR SELECT TO public USING (school_id = schoolpay.auth_school_id() OR schoolpay.is_platform_admin())', t);
 END LOOP;
END $do$;
COMMIT;
