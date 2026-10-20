-- =============================================================
-- Migration 013: Demo School Seed Function
-- Run in Supabase SQL Editor (schema: schoolpay)
-- =============================================================
-- Creates two functions:
--   schoolpay.seed_demo_school()  — clears + reseeds demo data
--   schoolpay.reset_demo_school() — alias, same thing
--
-- The FastAPI endpoint just calls:
--   SELECT schoolpay.seed_demo_school();
-- No schema negotiation needed. No supabase-py client tricks.
-- =============================================================

SET search_path TO schoolpay, public;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE OR REPLACE FUNCTION schoolpay.seed_demo_school()
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
    v_school_id     uuid;
    v_session_id    uuid;
    v_term_id       uuid;

    -- class IDs
    v_jss1_id       uuid;
    v_jss2_id       uuid;
    v_ss1_id        uuid;
    v_pri4_id       uuid;

    -- fee structure IDs
    v_fs_jss1       uuid;
    v_fs_jss2       uuid;
    v_fs_ss1        uuid;
    v_fs_pri4       uuid;

    -- student loop vars
    v_student_id    uuid;
    v_invoice_id    uuid;
    v_token         uuid;
    v_adm_counter   int := 1;

    -- student data record
    v_s RECORD;

BEGIN
    -- ══════════════════════════════════════════════════
    -- 1. RESOLVE DEMO SCHOOL
    -- ══════════════════════════════════════════════════
    SELECT id INTO v_school_id
    FROM schoolpay.schools
    WHERE mode = 'demo'
    LIMIT 1;

    IF v_school_id IS NULL THEN
        INSERT INTO schoolpay.schools (
            name, subdomain, email, mode,
            subscription_status, demo_last_reset_at
        ) VALUES (
            'SchoolPay Demo School', 'demo', 'demo@schoolpay.com.ng', 'demo',
            'trial', now()
        )
        RETURNING id INTO v_school_id;
    ELSE
        UPDATE schoolpay.schools
        SET
            name = 'SchoolPay Demo School',
            subdomain = 'demo',
            email = COALESCE(NULLIF(email, ''), 'demo@schoolpay.com.ng'),
            mode = 'demo'
        WHERE id = v_school_id;
    END IF;

    -- ══════════════════════════════════════════════════
    -- 2. CLEAR ALL EXISTING DEMO DATA (FK order)
    -- ══════════════════════════════════════════════════
    DELETE FROM schoolpay.payments            WHERE school_id = v_school_id;
    DELETE FROM schoolpay.invoice_line_items  WHERE school_id = v_school_id;
    DELETE FROM schoolpay.invoices            WHERE school_id = v_school_id;
    DELETE FROM schoolpay.notification_logs   WHERE school_id = v_school_id;
    DELETE FROM schoolpay.activity_logs       WHERE school_id = v_school_id;
    DELETE FROM schoolpay.student_enrollments WHERE school_id = v_school_id;
    DELETE FROM schoolpay.students            WHERE school_id = v_school_id;
    DELETE FROM schoolpay.fee_line_items      WHERE school_id = v_school_id;
    DELETE FROM schoolpay.fee_structures      WHERE school_id = v_school_id;
    DELETE FROM schoolpay.classes             WHERE school_id = v_school_id;
    DELETE FROM schoolpay.terms               WHERE school_id = v_school_id;
    DELETE FROM schoolpay.academic_sessions   WHERE school_id = v_school_id;

    -- ══════════════════════════════════════════════════
    -- 3. ACADEMIC SESSION
    -- ══════════════════════════════════════════════════
    v_session_id := gen_random_uuid();
    INSERT INTO schoolpay.academic_sessions (
        id, school_id, name, is_active, start_date, end_date
    ) VALUES (
        v_session_id, v_school_id, '2025/2026', true, '2025-09-01', '2026-07-31'
    );

    -- ══════════════════════════════════════════════════
    -- 4. TERM
    -- ══════════════════════════════════════════════════
    v_term_id := gen_random_uuid();
    INSERT INTO schoolpay.terms (
        id, school_id, session_id, name, is_active, start_date, end_date
    ) VALUES (
        v_term_id, v_school_id, v_session_id,
        'First Term', true, '2025-09-01', '2025-12-15'
    );

    -- ══════════════════════════════════════════════════
    -- 5. CLASSES
    -- ══════════════════════════════════════════════════
    v_jss1_id := gen_random_uuid();
    v_jss2_id := gen_random_uuid();
    v_ss1_id  := gen_random_uuid();
    v_pri4_id := gen_random_uuid();

    INSERT INTO schoolpay.classes (id, school_id, name) VALUES
        (v_jss1_id, v_school_id, 'JSS 1'),
        (v_jss2_id, v_school_id, 'JSS 2'),
        (v_ss1_id,  v_school_id, 'SS 1'),
        (v_pri4_id, v_school_id, 'Primary 4');

    -- ══════════════════════════════════════════════════
    -- 6. FEE STRUCTURES + LINE ITEMS
    -- ══════════════════════════════════════════════════
    v_fs_jss1 := gen_random_uuid();
    v_fs_jss2 := gen_random_uuid();
    v_fs_ss1  := gen_random_uuid();
    v_fs_pri4 := gen_random_uuid();

    INSERT INTO schoolpay.fee_structures (id, school_id, class_id, term_id, name, due_date, is_active) VALUES
        (v_fs_jss1, v_school_id, v_jss1_id, v_term_id, 'JSS 1 First Term Fees',     '2025-11-30', true),
        (v_fs_jss2, v_school_id, v_jss2_id, v_term_id, 'JSS 2 First Term Fees',     '2025-11-30', true),
        (v_fs_ss1,  v_school_id, v_ss1_id,  v_term_id, 'SS 1 First Term Fees',      '2025-11-30', true),
        (v_fs_pri4, v_school_id, v_pri4_id, v_term_id, 'Primary 4 First Term Fees', '2025-11-30', true);

    -- JSS 1 & JSS 2 line items
    INSERT INTO schoolpay.fee_line_items (id, fee_structure_id, school_id, name, category, amount, is_mandatory, is_one_time, sort_order) VALUES
        (gen_random_uuid(), v_fs_jss1, v_school_id, 'Tuition Fee',      'tuition',     60000, true,  false, 1),
        (gen_random_uuid(), v_fs_jss1, v_school_id, 'Development Levy', 'development', 15000, true,  false, 2),
        (gen_random_uuid(), v_fs_jss1, v_school_id, 'Exam Fee',         'exam',         5000, true,  false, 3),
        (gen_random_uuid(), v_fs_jss1, v_school_id, 'PTA Levy',         'pta',          5000, false, false, 4),
        (gen_random_uuid(), v_fs_jss2, v_school_id, 'Tuition Fee',      'tuition',     62000, true,  false, 1),
        (gen_random_uuid(), v_fs_jss2, v_school_id, 'Development Levy', 'development', 15000, true,  false, 2),
        (gen_random_uuid(), v_fs_jss2, v_school_id, 'Exam Fee',         'exam',         5000, true,  false, 3),
        (gen_random_uuid(), v_fs_jss2, v_school_id, 'PTA Levy',         'pta',          5000, false, false, 4);

    -- SS 1 line items
    INSERT INTO schoolpay.fee_line_items (id, fee_structure_id, school_id, name, category, amount, is_mandatory, is_one_time, sort_order) VALUES
        (gen_random_uuid(), v_fs_ss1, v_school_id, 'Tuition Fee',      'tuition',     70000, true,  false, 1),
        (gen_random_uuid(), v_fs_ss1, v_school_id, 'Development Levy', 'development', 15000, true,  false, 2),
        (gen_random_uuid(), v_fs_ss1, v_school_id, 'Exam Fee',         'exam',         7000, true,  false, 3),
        (gen_random_uuid(), v_fs_ss1, v_school_id, 'Sport Levy',       'sport',        3000, false, false, 4);

    -- Primary 4 line items
    INSERT INTO schoolpay.fee_line_items (id, fee_structure_id, school_id, name, category, amount, is_mandatory, is_one_time, sort_order) VALUES
        (gen_random_uuid(), v_fs_pri4, v_school_id, 'Tuition Fee',      'tuition',     45000, true,  false, 1),
        (gen_random_uuid(), v_fs_pri4, v_school_id, 'Development Levy', 'development', 10000, true,  false, 2),
        (gen_random_uuid(), v_fs_pri4, v_school_id, 'Books Fee',        'books',        7000, true,  false, 3),
        (gen_random_uuid(), v_fs_pri4, v_school_id, 'PTA Levy',         'pta',          3000, false, false, 4);

    -- ══════════════════════════════════════════════════
    -- 7. STUDENTS, ENROLLMENTS, INVOICES, PAYMENTS
    -- ══════════════════════════════════════════════════
    -- Using a DO block with arrays to avoid TYPE limitations in plpgsql
    -- Format: first, last, class_id, fee_amount, guardian, phone, amount_paid

    FOR v_s IN
        SELECT * FROM (VALUES
            ('Emeka',        'Okafor',   v_jss1_id, 85000::numeric, 'Mr Charles Okafor',     '08056357660', 85000::numeric),
            ('Fatima',       'Ibrahim',  v_jss1_id, 85000::numeric, 'Alhaji Musa Ibrahim',   '08066644210', 40000::numeric),
            ('Chukwuemeka',  'Nwosu',    v_jss2_id, 87000::numeric, 'Chief Emeka Nwosu',     '08056357660', 35000::numeric),
            ('Aisha',        'Salami',   v_jss2_id, 87000::numeric, 'Mr O. Salami',          '08066644210',     0::numeric),
            ('Oluwaseun',    'Adebayo',  v_ss1_id,  95000::numeric, 'Dr Kunle Adebayo',      '09027098034', 95000::numeric),
            ('Ngozi',        'Eze',      v_ss1_id,  95000::numeric, 'Mrs Ada Eze',           '08035076466', 55000::numeric),
            ('Taiwo',        'Fashola',  v_pri4_id, 65000::numeric, 'Mr Bola Fashola',       '08066644210',     0::numeric),
            ('Kehinde',      'Fashola',  v_pri4_id, 65000::numeric, 'Mr Bola Fashola',       '08066644210', 30000::numeric),
            ('Ifeanyi',      'Obi',      v_jss1_id, 85000::numeric, 'Mrs Chioma Obi',        '09027098034',     0::numeric),
            ('Hauwa',        'Bello',    v_jss1_id, 85000::numeric, 'Alhaji Bello',          '08056357660', 20000::numeric),
            ('Sadiq',        'Lawal',    v_jss2_id, 87000::numeric, 'Mr Lawal',              '08035076466', 87000::numeric),
            ('Blessing',     'Okeke',    v_jss2_id, 87000::numeric, 'Mrs Okeke',             '08066644210', 30000::numeric),
            ('Zainab',       'Abubakar', v_ss1_id,  95000::numeric, 'Dr Abubakar',           '08035076466',     0::numeric),
            ('Segun',        'Adeyemi',  v_ss1_id,  95000::numeric, 'Mr Adeyemi',            '08056357660', 45000::numeric),
            ('Mary',         'John',     v_pri4_id, 65000::numeric, 'Mrs John',              '08035076466', 65000::numeric),
            ('Samuel',       'Peter',    v_pri4_id, 65000::numeric, 'Mr Peter',              '08056357660', 20000::numeric)
        ) AS s(first_name, last_name, class_id, fee_amount, guardian_name, guardian_phone, amount_paid)
    LOOP
        v_student_id := gen_random_uuid();
        v_invoice_id := gen_random_uuid();
        v_token      := gen_random_uuid();

        INSERT INTO schoolpay.students (
            id, school_id, admission_number,
            first_name, last_name,
            guardian_name, guardian_phone, status
        ) VALUES (
            v_student_id, v_school_id,
            'DEM/2025/' || lpad(v_adm_counter::text, 3, '0'),
            v_s.first_name, v_s.last_name,
            v_s.guardian_name, v_s.guardian_phone, 'active'
        );

        INSERT INTO schoolpay.student_enrollments (
            id, school_id, student_id, session_id, class_id, is_active
        ) VALUES (
            gen_random_uuid(), v_school_id, v_student_id, v_session_id, v_s.class_id, true
        );

        INSERT INTO schoolpay.invoices (
            id, school_id, student_id, term_id,
            subtotal, total_amount, amount_paid,
            status, payment_token, due_date
        ) VALUES (
            v_invoice_id, v_school_id, v_student_id, v_term_id,
            v_s.fee_amount, v_s.fee_amount, v_s.amount_paid,
            CASE
                WHEN v_s.amount_paid = 0              THEN 'unpaid'
                WHEN v_s.amount_paid < v_s.fee_amount THEN 'partial'
                ELSE 'paid'
            END,
            v_token, '2025-11-30'
        );

        IF v_s.amount_paid > 0 THEN
            INSERT INTO schoolpay.payments (
                id, school_id, student_id, invoice_id,
                amount, payment_method, status,
                is_voided, payment_date, narration
            ) VALUES (
                gen_random_uuid(), v_school_id, v_student_id, v_invoice_id,
                v_s.amount_paid, 'cash', 'success',
                false, now(), 'Demo seed payment'
            );
        END IF;

        v_adm_counter := v_adm_counter + 1;
    END LOOP;

    -- ══════════════════════════════════════════════════
    -- 8. STAMP RESET TIME ON SCHOOL
    -- ══════════════════════════════════════════════════
    UPDATE schoolpay.schools
    SET
        demo_last_reset_at = now(),
        demo_expires_at    = now() + interval '3 days',
        demo_sms_count     = 0
    WHERE id = v_school_id;

    RETURN jsonb_build_object(
        'school_id', v_school_id,
        'students',  v_adm_counter - 1,
        'classes',   4,
        'reset_at',  now()
    );

END;
$$;

-- Alias so both names work
CREATE OR REPLACE FUNCTION schoolpay.reset_demo_school()
RETURNS jsonb
LANGUAGE sql
SECURITY DEFINER
AS $$
    SELECT schoolpay.seed_demo_school();
$$;

-- Grant execute to service role
GRANT EXECUTE ON FUNCTION schoolpay.seed_demo_school() TO service_role;
GRANT EXECUTE ON FUNCTION schoolpay.reset_demo_school() TO service_role;

-- ══════════════════════════════════════════════════════════════
-- AUTO-RESET: pg_cron job — runs every 3 days at 02:00 WAT (01:00 UTC)
-- Only works if pg_cron extension is enabled in Supabase dashboard.
-- Enable it at: Database → Extensions → pg_cron
-- ══════════════════════════════════════════════════════════════
-- Uncomment after enabling pg_cron:
--
-- SELECT cron.schedule(
--     'reset-demo-school',
--     '0 1 */3 * *',
--     $$ SELECT schoolpay.seed_demo_school(); $$
-- );
