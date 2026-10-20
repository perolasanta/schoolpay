-- ============================================================
-- 008_arm_support.sql
-- Add arm support to student_enrollments + arm-aware summary views
--
-- Safe to run multiple times:
-- - IF NOT EXISTS guards on additive objects
-- - Views are recreated deterministically
--
-- Compatibility note:
-- Some environments have students.is_deleted, others do not.
-- This migration detects that column and builds view predicates accordingly.
-- ============================================================

BEGIN;

-- 1. Add arm column to student_enrollments
ALTER TABLE schoolpay.student_enrollments
    ADD COLUMN IF NOT EXISTS arm VARCHAR(10) DEFAULT NULL;

COMMENT ON COLUMN schoolpay.student_enrollments.arm IS
    'Class arm/stream e.g. A, B, C or Gold, Silver. NULL = no arms.';

-- 2. Index for fast arm filtering
CREATE INDEX IF NOT EXISTS idx_student_enrollments_arm
    ON schoolpay.student_enrollments (school_id, arm)
    WHERE arm IS NOT NULL;

-- 3. Recreate v_student_fee_status with arm support
DROP VIEW IF EXISTS schoolpay.v_student_fee_status CASCADE;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'schoolpay'
          AND table_name = 'students'
          AND column_name = 'is_deleted'
    ) THEN
        EXECUTE $view$
            CREATE VIEW schoolpay.v_student_fee_status AS
            SELECT
                s.id AS student_id,
                s.school_id,
                s.admission_number,
                s.first_name,
                s.last_name,
                s.first_name || ' ' || s.last_name AS full_name,
                s.guardian_name,
                s.guardian_phone,
                s.status AS student_status,
                s.scholarship_percent,
                se.session_id,
                se.class_id,
                se.arm,
                c.name AS class_name,
                CASE
                    WHEN se.arm IS NOT NULL AND se.arm <> '' THEN c.name || ' ' || se.arm
                    ELSE c.name
                END AS class_arm_name,
                t.id AS term_id,
                t.name AS term_name,
                acs.name AS session_name,
                i.id AS invoice_id,
                i.total_amount,
                i.amount_paid,
                i.arrears_amount,
                i.total_amount - i.amount_paid AS balance,
                i.status AS payment_status,
                i.due_date,
                CASE
                    WHEN i.due_date IS NOT NULL
                     AND i.status IN ('unpaid', 'partial')
                     AND i.due_date < CURRENT_DATE
                    THEN TRUE
                    ELSE FALSE
                END AS is_overdue,
                i.payment_token
            FROM schoolpay.students s
            LEFT JOIN schoolpay.student_enrollments se
                ON se.student_id = s.id
            LEFT JOIN schoolpay.classes c
                ON c.id = se.class_id
            LEFT JOIN schoolpay.academic_sessions acs
                ON acs.id = se.session_id
            LEFT JOIN schoolpay.terms t
                ON t.session_id = se.session_id AND t.is_active = TRUE
            LEFT JOIN schoolpay.invoices i
                ON i.student_id = s.id AND i.term_id = t.id
            WHERE s.is_deleted = FALSE
        $view$;
    ELSE
        EXECUTE $view$
            CREATE VIEW schoolpay.v_student_fee_status AS
            SELECT
                s.id AS student_id,
                s.school_id,
                s.admission_number,
                s.first_name,
                s.last_name,
                s.first_name || ' ' || s.last_name AS full_name,
                s.guardian_name,
                s.guardian_phone,
                s.status AS student_status,
                s.scholarship_percent,
                se.session_id,
                se.class_id,
                se.arm,
                c.name AS class_name,
                CASE
                    WHEN se.arm IS NOT NULL AND se.arm <> '' THEN c.name || ' ' || se.arm
                    ELSE c.name
                END AS class_arm_name,
                t.id AS term_id,
                t.name AS term_name,
                acs.name AS session_name,
                i.id AS invoice_id,
                i.total_amount,
                i.amount_paid,
                i.arrears_amount,
                i.total_amount - i.amount_paid AS balance,
                i.status AS payment_status,
                i.due_date,
                CASE
                    WHEN i.due_date IS NOT NULL
                     AND i.status IN ('unpaid', 'partial')
                     AND i.due_date < CURRENT_DATE
                    THEN TRUE
                    ELSE FALSE
                END AS is_overdue,
                i.payment_token
            FROM schoolpay.students s
            LEFT JOIN schoolpay.student_enrollments se
                ON se.student_id = s.id
            LEFT JOIN schoolpay.classes c
                ON c.id = se.class_id
            LEFT JOIN schoolpay.academic_sessions acs
                ON acs.id = se.session_id
            LEFT JOIN schoolpay.terms t
                ON t.session_id = se.session_id AND t.is_active = TRUE
            LEFT JOIN schoolpay.invoices i
                ON i.student_id = s.id AND i.term_id = t.id
        $view$;
    END IF;
END;
$$;

-- 4. Recreate v_class_summary with arm support
DROP VIEW IF EXISTS schoolpay.v_class_summary;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'schoolpay'
          AND table_name = 'students'
          AND column_name = 'is_deleted'
    ) THEN
        EXECUTE $view$
            CREATE VIEW schoolpay.v_class_summary AS
            SELECT
                s.school_id,
                se.session_id,
                se.class_id,
                c.name AS class_name,
                se.arm,
                CASE
                    WHEN se.arm IS NOT NULL AND se.arm <> '' THEN c.name || ' ' || se.arm
                    ELSE c.name
                END AS class_arm_name,
                COUNT(DISTINCT s.id) AS student_count,
                COUNT(DISTINCT i.id) AS invoice_count,
                COALESCE(SUM(i.total_amount), 0) AS total_invoiced,
                COALESCE(SUM(i.amount_paid), 0) AS total_collected,
                COALESCE(SUM(i.total_amount - i.amount_paid), 0) AS total_outstanding,
                COUNT(DISTINCT i.id) FILTER (WHERE i.status = 'paid') AS paid_count,
                COUNT(DISTINCT i.id) FILTER (WHERE i.status = 'partial') AS partial_count,
                COUNT(DISTINCT i.id) FILTER (WHERE i.status = 'unpaid') AS unpaid_count,
                CASE
                    WHEN COALESCE(SUM(i.total_amount), 0) > 0
                    THEN ROUND((COALESCE(SUM(i.amount_paid), 0) / SUM(i.total_amount)) * 100, 1)
                    ELSE 0
                END AS collection_rate
            FROM schoolpay.students s
            JOIN schoolpay.student_enrollments se ON se.student_id = s.id
            JOIN schoolpay.classes c ON c.id = se.class_id
            LEFT JOIN schoolpay.terms t
                ON t.session_id = se.session_id AND t.is_active = TRUE
            LEFT JOIN schoolpay.invoices i
                ON i.student_id = s.id AND i.term_id = t.id
            WHERE s.is_deleted = FALSE
            GROUP BY
                s.school_id,
                se.session_id,
                se.class_id,
                c.name,
                se.arm
        $view$;
    ELSE
        EXECUTE $view$
            CREATE VIEW schoolpay.v_class_summary AS
            SELECT
                s.school_id,
                se.session_id,
                se.class_id,
                c.name AS class_name,
                se.arm,
                CASE
                    WHEN se.arm IS NOT NULL AND se.arm <> '' THEN c.name || ' ' || se.arm
                    ELSE c.name
                END AS class_arm_name,
                COUNT(DISTINCT s.id) AS student_count,
                COUNT(DISTINCT i.id) AS invoice_count,
                COALESCE(SUM(i.total_amount), 0) AS total_invoiced,
                COALESCE(SUM(i.amount_paid), 0) AS total_collected,
                COALESCE(SUM(i.total_amount - i.amount_paid), 0) AS total_outstanding,
                COUNT(DISTINCT i.id) FILTER (WHERE i.status = 'paid') AS paid_count,
                COUNT(DISTINCT i.id) FILTER (WHERE i.status = 'partial') AS partial_count,
                COUNT(DISTINCT i.id) FILTER (WHERE i.status = 'unpaid') AS unpaid_count,
                CASE
                    WHEN COALESCE(SUM(i.total_amount), 0) > 0
                    THEN ROUND((COALESCE(SUM(i.amount_paid), 0) / SUM(i.total_amount)) * 100, 1)
                    ELSE 0
                END AS collection_rate
            FROM schoolpay.students s
            JOIN schoolpay.student_enrollments se ON se.student_id = s.id
            JOIN schoolpay.classes c ON c.id = se.class_id
            LEFT JOIN schoolpay.terms t
                ON t.session_id = se.session_id AND t.is_active = TRUE
            LEFT JOIN schoolpay.invoices i
                ON i.student_id = s.id AND i.term_id = t.id
            GROUP BY
                s.school_id,
                se.session_id,
                se.class_id,
                c.name,
                se.arm
        $view$;
    END IF;
END;
$$;

-- 5. Grant view access
GRANT SELECT ON schoolpay.v_student_fee_status TO authenticated, service_role;
GRANT SELECT ON schoolpay.v_class_summary TO authenticated, service_role;

COMMIT;
