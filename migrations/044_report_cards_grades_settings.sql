-- ============================================================
-- 044_report_cards_grades_settings.sql
--
-- Grade scales, per-school report settings and teacher remarks
-- for the report_cards module. Percent-based bands work with any
-- component maximums (see 043_report_cards_academic_core.sql).
--
-- No grading data is seeded: the Nigerian default scale is created
-- only when a school explicitly asks for it (service action).
-- No snapshots, release workflow or fee holds are added here.
--
-- Idempotent; rollback in
-- migrations/rollback/044_report_cards_grades_settings.sql
-- ============================================================

BEGIN;

-- ── GRADE SCALES ────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS schoolpay.grade_scales (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    name text NOT NULL,
    is_default boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT grade_scales_school_name_unique UNIQUE (school_id, name)
);

CREATE INDEX IF NOT EXISTS idx_grade_scales_school_id
    ON schoolpay.grade_scales (school_id);

-- Exactly one default scale per school.
CREATE UNIQUE INDEX IF NOT EXISTS idx_grade_scales_one_default
    ON schoolpay.grade_scales (school_id)
    WHERE is_default = true;

-- ── GRADE SCALE BANDS ───────────────────────────────────────
CREATE TABLE IF NOT EXISTS schoolpay.grade_scale_bands (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    scale_id uuid NOT NULL REFERENCES schoolpay.grade_scales(id) ON DELETE CASCADE,
    min_percent numeric(5, 2) NOT NULL CHECK (min_percent >= 0 AND min_percent <= 100),
    max_percent numeric(5, 2) NOT NULL CHECK (max_percent >= 0 AND max_percent <= 100),
    grade text NOT NULL,
    descriptor text,
    sort_order integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT grade_scale_bands_order_check CHECK (min_percent <= max_percent),
    CONSTRAINT grade_scale_bands_grade_unique UNIQUE (scale_id, grade)
);

CREATE INDEX IF NOT EXISTS idx_grade_scale_bands_school_id
    ON schoolpay.grade_scale_bands (school_id);
CREATE INDEX IF NOT EXISTS idx_grade_scale_bands_scale
    ON schoolpay.grade_scale_bands (school_id, scale_id, sort_order);

-- ── REPORT SETTINGS (one row per school) ────────────────────
CREATE TABLE IF NOT EXISTS schoolpay.report_settings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    template_key text NOT NULL DEFAULT 'classic'
        CHECK (template_key IN ('classic', 'compact')),
    school_motto text,
    headteacher_name text,
    show_position boolean NOT NULL DEFAULT true,
    show_class_average boolean NOT NULL DEFAULT true,
    decimals integer NOT NULL DEFAULT 1 CHECK (decimals BETWEEN 0 AND 2),
    next_term_begins date,
    accent_color text DEFAULT '#D4A843'
        CHECK (accent_color ~ '^#[0-9A-Fa-f]{6}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT report_settings_school_unique UNIQUE (school_id)
);

CREATE INDEX IF NOT EXISTS idx_report_settings_school_id
    ON schoolpay.report_settings (school_id);

CREATE OR REPLACE FUNCTION schoolpay.touch_report_settings_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $fn$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS report_settings_touch_updated_at ON schoolpay.report_settings;
CREATE TRIGGER report_settings_touch_updated_at
    BEFORE UPDATE ON schoolpay.report_settings
    FOR EACH ROW EXECUTE FUNCTION schoolpay.touch_report_settings_updated_at();

-- ── STUDENT REMARKS ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS schoolpay.student_remarks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    student_id uuid NOT NULL REFERENCES schoolpay.students(id) ON DELETE CASCADE,
    term_id uuid NOT NULL REFERENCES schoolpay.terms(id) ON DELETE CASCADE,
    class_teacher_remark text,
    principal_remark text,
    entered_by uuid REFERENCES schoolpay.users(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT student_remarks_unique UNIQUE (student_id, term_id)
);

CREATE INDEX IF NOT EXISTS idx_student_remarks_school_id
    ON schoolpay.student_remarks (school_id);
CREATE INDEX IF NOT EXISTS idx_student_remarks_term
    ON schoolpay.student_remarks (school_id, term_id);
CREATE INDEX IF NOT EXISTS idx_student_remarks_student
    ON schoolpay.student_remarks (school_id, student_id);

CREATE OR REPLACE FUNCTION schoolpay.touch_student_remarks_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $fn$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS student_remarks_touch_updated_at ON schoolpay.student_remarks;
CREATE TRIGGER student_remarks_touch_updated_at
    BEFORE UPDATE ON schoolpay.student_remarks
    FOR EACH ROW EXECUTE FUNCTION schoolpay.touch_student_remarks_updated_at();

-- ── RLS (011/012 pattern) ───────────────────────────────────
DO $do$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'grade_scales', 'grade_scale_bands', 'report_settings', 'student_remarks'
    ]
    LOOP
        EXECUTE format('ALTER TABLE schoolpay.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE schoolpay.%I FORCE ROW LEVEL SECURITY', t);

        EXECUTE format($policy$
            DROP POLICY IF EXISTS service_role_bypass ON schoolpay.%I
        $policy$, t);
        EXECUTE format($policy$
            CREATE POLICY service_role_bypass ON schoolpay.%I
                FOR ALL TO service_role
                USING (true) WITH CHECK (true)
        $policy$, t);

        EXECUTE format($policy$
            DROP POLICY IF EXISTS report_cards_read_own ON schoolpay.%I
        $policy$, t);
        EXECUTE format($policy$
            CREATE POLICY report_cards_read_own ON schoolpay.%I
                FOR SELECT TO public
                USING (
                    school_id = schoolpay.auth_school_id()
                    OR schoolpay.is_platform_admin()
                )
        $policy$, t);
    END LOOP;
END
$do$;

COMMENT ON TABLE schoolpay.grade_scales IS
    'Percent-based grading bands. No rows are seeded; schools opt into the Nigerian default.';
COMMENT ON TABLE schoolpay.report_settings IS
    'One row per school driving preview/PDF presentation only; results always compute from current data.';

COMMIT;
