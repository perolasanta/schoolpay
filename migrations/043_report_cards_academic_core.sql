-- ============================================================
-- 043_report_cards_academic_core.sql
--
-- Academic data needed by the report_cards module:
-- subjects, class/subject mapping, teacher assignments,
-- assessment components and scores.
--
-- This is infrastructure only: no calculation rules, grade
-- scales, PDF templates or approval/release workflow are added
-- here (those belong to later prompts).
--
-- Arm is a varchar(10) column named `arm` on
-- schoolpay.student_enrollments (see 008_arm_support.sql).
-- There is no separate class-arms table.
--
-- Idempotent: safe to run twice.
-- Rollback: migrations/rollback/043_report_cards_academic_core.sql
-- ============================================================

BEGIN;

-- ── SUBJECTS ────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS schoolpay.subjects (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    name text NOT NULL,
    code text,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT subjects_school_name_unique UNIQUE (school_id, name)
);

CREATE INDEX IF NOT EXISTS idx_subjects_school_id
    ON schoolpay.subjects (school_id);
CREATE INDEX IF NOT EXISTS idx_subjects_school_active
    ON schoolpay.subjects (school_id, is_active)
    WHERE is_active = true;

-- ── CLASS ↔ SUBJECT MAPPING ─────────────────────────────────
-- NULL arm means the subject applies to the whole class (no arms).
CREATE TABLE IF NOT EXISTS schoolpay.class_subjects (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    class_id uuid NOT NULL REFERENCES schoolpay.classes(id) ON DELETE CASCADE,
    arm varchar(10),
    subject_id uuid NOT NULL REFERENCES schoolpay.subjects(id) ON DELETE CASCADE,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT class_subjects_unique
        UNIQUE NULLS NOT DISTINCT (school_id, class_id, arm, subject_id)
);

CREATE INDEX IF NOT EXISTS idx_class_subjects_school_id
    ON schoolpay.class_subjects (school_id);
CREATE INDEX IF NOT EXISTS idx_class_subjects_lookup
    ON schoolpay.class_subjects (school_id, class_id, arm);
CREATE INDEX IF NOT EXISTS idx_class_subjects_subject
    ON schoolpay.class_subjects (school_id, subject_id);

-- ── SUBJECT TEACHER ASSIGNMENTS ─────────────────────────────
CREATE TABLE IF NOT EXISTS schoolpay.subject_teacher_assignments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES schoolpay.users(id) ON DELETE CASCADE,
    subject_id uuid NOT NULL REFERENCES schoolpay.subjects(id) ON DELETE CASCADE,
    class_id uuid NOT NULL REFERENCES schoolpay.classes(id) ON DELETE CASCADE,
    arm varchar(10),
    session_id uuid NOT NULL REFERENCES schoolpay.academic_sessions(id) ON DELETE CASCADE,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT subject_teacher_assignments_unique
        UNIQUE NULLS NOT DISTINCT (school_id, user_id, subject_id, class_id, arm, session_id)
);

CREATE INDEX IF NOT EXISTS idx_subject_teachers_school_id
    ON schoolpay.subject_teacher_assignments (school_id);
CREATE INDEX IF NOT EXISTS idx_subject_teachers_user
    ON schoolpay.subject_teacher_assignments (school_id, user_id, is_active);
CREATE INDEX IF NOT EXISTS idx_subject_teachers_lookup
    ON schoolpay.subject_teacher_assignments (school_id, subject_id, class_id, arm, session_id);

-- ── CLASS TEACHER ASSIGNMENTS (one per class/arm/session) ───
CREATE TABLE IF NOT EXISTS schoolpay.class_teacher_assignments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    class_id uuid NOT NULL REFERENCES schoolpay.classes(id) ON DELETE CASCADE,
    arm varchar(10),
    session_id uuid NOT NULL REFERENCES schoolpay.academic_sessions(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES schoolpay.users(id) ON DELETE CASCADE,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT class_teacher_assignments_unique
        UNIQUE NULLS NOT DISTINCT (school_id, class_id, arm, session_id)
);

CREATE INDEX IF NOT EXISTS idx_class_teachers_school_id
    ON schoolpay.class_teacher_assignments (school_id);
CREATE INDEX IF NOT EXISTS idx_class_teachers_lookup
    ON schoolpay.class_teacher_assignments (school_id, class_id, arm, session_id);
CREATE INDEX IF NOT EXISTS idx_class_teachers_user
    ON schoolpay.class_teacher_assignments (school_id, user_id);

-- ── ASSESSMENT COMPONENTS (CA1, CA2, Exam, ...) ────────────
-- No assumption that active max scores total 100; that is a
-- later prompt's calculation concern.
CREATE TABLE IF NOT EXISTS schoolpay.assessment_components (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    name text NOT NULL,
    max_score numeric(10, 2) NOT NULL CHECK (max_score > 0),
    sort_order integer NOT NULL DEFAULT 0,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT assessment_components_school_name_unique UNIQUE (school_id, name)
);

CREATE INDEX IF NOT EXISTS idx_assessment_components_school_id
    ON schoolpay.assessment_components (school_id);
CREATE INDEX IF NOT EXISTS idx_assessment_components_active
    ON schoolpay.assessment_components (school_id, is_active, sort_order);

-- ── SCORES ──────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS schoolpay.scores (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    student_id uuid NOT NULL REFERENCES schoolpay.students(id) ON DELETE CASCADE,
    term_id uuid NOT NULL REFERENCES schoolpay.terms(id) ON DELETE CASCADE,
    subject_id uuid NOT NULL REFERENCES schoolpay.subjects(id) ON DELETE CASCADE,
    component_id uuid NOT NULL REFERENCES schoolpay.assessment_components(id) ON DELETE CASCADE,
    score numeric(10, 2) NOT NULL CHECK (score >= 0),
    entered_by uuid REFERENCES schoolpay.users(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT scores_unique_cell UNIQUE (student_id, term_id, subject_id, component_id)
);

CREATE INDEX IF NOT EXISTS idx_scores_school_id
    ON schoolpay.scores (school_id);
CREATE INDEX IF NOT EXISTS idx_scores_grid
    ON schoolpay.scores (school_id, term_id, subject_id, student_id);
CREATE INDEX IF NOT EXISTS idx_scores_student_term
    ON schoolpay.scores (school_id, student_id, term_id);

-- Database-level backstop for cross-school / inactive / over-max
-- scores. The service performs the same checks with clearer messages.
CREATE OR REPLACE FUNCTION schoolpay.validate_report_card_score()
RETURNS trigger
LANGUAGE plpgsql
AS $fn$
DECLARE
    v_component_school uuid;
    v_component_max numeric(10, 2);
    v_component_active boolean;
    v_subject_school uuid;
    v_subject_active boolean;
BEGIN
    SELECT school_id, max_score, is_active
      INTO v_component_school, v_component_max, v_component_active
      FROM schoolpay.assessment_components
     WHERE id = NEW.component_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'assessment_component_not_found';
    END IF;
    IF v_component_school IS DISTINCT FROM NEW.school_id THEN
        RAISE EXCEPTION 'score_school_mismatch';
    END IF;
    IF NOT v_component_active THEN
        RAISE EXCEPTION 'assessment_component_inactive';
    END IF;
    IF NEW.score > v_component_max THEN
        RAISE EXCEPTION 'score_exceeds_max_score';
    END IF;

    SELECT school_id, is_active
      INTO v_subject_school, v_subject_active
      FROM schoolpay.subjects
     WHERE id = NEW.subject_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'subject_not_found';
    END IF;
    IF v_subject_school IS DISTINCT FROM NEW.school_id THEN
        RAISE EXCEPTION 'score_school_mismatch';
    END IF;
    IF NOT v_subject_active THEN
        RAISE EXCEPTION 'subject_inactive';
    END IF;

    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS scores_validate_report_card_score ON schoolpay.scores;
CREATE TRIGGER scores_validate_report_card_score
    BEFORE INSERT OR UPDATE OF score, component_id, subject_id, school_id
    ON schoolpay.scores
    FOR EACH ROW EXECUTE FUNCTION schoolpay.validate_report_card_score();

CREATE OR REPLACE FUNCTION schoolpay.touch_scores_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $fn$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS scores_touch_updated_at ON schoolpay.scores;
CREATE TRIGGER scores_touch_updated_at
    BEFORE UPDATE ON schoolpay.scores
    FOR EACH ROW EXECUTE FUNCTION schoolpay.touch_scores_updated_at();

-- ── RLS (pattern from 011_rls_missing_tables.sql / 012) ─────
-- School staff read only their own school's rows; writes go
-- through the backend service role and its role/module guards.
DO $do$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'subjects', 'class_subjects', 'subject_teacher_assignments',
        'class_teacher_assignments', 'assessment_components', 'scores'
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

COMMENT ON TABLE schoolpay.class_subjects IS
    'Subjects offered per class and arm. arm NULL means the whole class.';
COMMENT ON TABLE schoolpay.subject_teacher_assignments IS
    'A teacher may only enter scores for these (subject, class, arm, session) combinations.';
COMMENT ON TABLE schoolpay.assessment_components IS
    'Marking components (CA1, Exam...). max_score is per component; totals are not fixed to 100.';

COMMIT;
