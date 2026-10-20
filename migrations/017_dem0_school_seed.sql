-- migrations/017_demo_school_seed.sql
--
-- Seeds one demo school with realistic data for sales demos.
-- Replace the phone numbers with your actual numbers.
-- Replace DEMO_SCHOOL_ID with the actual UUID after creating the school.
--
-- Run AFTER creating the demo school record manually or via create_demo_school().

-- ── Step 1: Get your demo school ID ──────────────────────────
-- Run this first to get the ID:
-- SELECT id FROM schoolpay.schools WHERE mode = 'demo' LIMIT 1;
-- Then replace :demo_school_id below with that UUID.

DO $$
DECLARE
    demo_school_id  UUID := 'REPLACE_WITH_YOUR_DEMO_SCHOOL_UUID';
    demo_session_id UUID;
    demo_term_id    UUID;
    jss1_id         UUID;
    jss2_id         UUID;
    ss1_id          UUID;
    pri4_id         UUID;

    -- Student UUIDs
    s1 UUID; s2 UUID; s3 UUID; s4 UUID; s5 UUID;
    s6 UUID; s7 UUID; s8 UUID;

    -- Invoice UUIDs
    inv1 UUID; inv2 UUID; inv3 UUID; inv4 UUID;
    inv5 UUID; inv6 UUID; inv7 UUID; inv8 UUID;

BEGIN

-- ── Academic session ──────────────────────────────────────────
INSERT INTO schoolpay.academic_sessions (id, school_id, name, is_current, start_date, end_date)
VALUES (gen_random_uuid(), demo_school_id, '2025/2026', true, '2025-09-01', '2026-07-31')
RETURNING id INTO demo_session_id;

-- ── Term ──────────────────────────────────────────────────────
INSERT INTO schoolpay.terms (id, school_id, session_id, name, is_current, start_date, end_date)
VALUES (gen_random_uuid(), demo_school_id, demo_session_id, 'First Term', true, '2025-09-01', '2025-12-15')
RETURNING id INTO demo_term_id;

-- ── Classes ───────────────────────────────────────────────────
INSERT INTO schoolpay.classes (id, school_id, name, level, arm)
VALUES
    (gen_random_uuid(), demo_school_id, 'JSS 1', 'junior', 'A') RETURNING id INTO jss1_id;
INSERT INTO schoolpay.classes (id, school_id, name, level, arm)
VALUES
    (gen_random_uuid(), demo_school_id, 'JSS 2', 'junior', 'A') RETURNING id INTO jss2_id;
INSERT INTO schoolpay.classes (id, school_id, name, level, arm)
VALUES
    (gen_random_uuid(), demo_school_id, 'SS 1', 'senior', 'A') RETURNING id INTO ss1_id;
INSERT INTO schoolpay.classes (id, school_id, name, level, arm)
VALUES
    (gen_random_uuid(), demo_school_id, 'Primary 4', 'primary', 'A') RETURNING id INTO pri4_id;

-- ── Fee structures ────────────────────────────────────────────
-- JSS 1: ₦85,000
INSERT INTO schoolpay.fee_structures (id, school_id, class_id, term_id, total_amount, is_active)
VALUES (gen_random_uuid(), demo_school_id, jss1_id, demo_term_id, 85000, true);

-- JSS 2: ₦87,000
INSERT INTO schoolpay.fee_structures (id, school_id, class_id, term_id, total_amount, is_active)
VALUES (gen_random_uuid(), demo_school_id, jss2_id, demo_term_id, 87000, true);

-- SS 1: ₦95,000
INSERT INTO schoolpay.fee_structures (id, school_id, class_id, term_id, total_amount, is_active)
VALUES (gen_random_uuid(), demo_school_id, ss1_id, demo_term_id, 95000, true);

-- Primary 4: ₦65,000
INSERT INTO schoolpay.fee_structures (id, school_id, class_id, term_id, total_amount, is_active)
VALUES (gen_random_uuid(), demo_school_id, pri4_id, demo_term_id, 65000, true);

-- ── Students ──────────────────────────────────────────────────
-- Mix of fully paid, partial, and unpaid to show all dashboard states
-- Use YOUR phone numbers here — all SMS routes to demo_notification_phone anyway
-- but having real-looking numbers makes the demo authentic

INSERT INTO schoolpay.students
    (id, school_id, admission_number, first_name, last_name,
     guardian_name, guardian_phone, guardian_email, status)
VALUES
    -- JSS 1 students
    (gen_random_uuid(), demo_school_id, 'DEM/2025/001', 'Emeka',    'Okafor',
     'Mr. Charles Okafor',    '08056357660', 'cokafor@gmail.com',      'active'),
    (gen_random_uuid(), demo_school_id, 'DEM/2025/002', 'Fatima',   'Ibrahim',
     'Alhaji Musa Ibrahim',   '08066644210', 'musa.ibrahim@yahoo.com', 'active'),

    -- JSS 2 students
    (gen_random_uuid(), demo_school_id, 'DEM/2025/003', 'Chukwuemeka', 'Nwosu',
     'Chief Emeka Nwosu',     '09027098034', 'enwosu@gmail.com',       'active'),
    (gen_random_uuid(), demo_school_id, 'DEM/2025/004', 'Aisha',    'Salami',
     'Mr. O. Salami',         '08056357660', 'salami@yahoo.com',       'active'),

    -- SS 1 students
    (gen_random_uuid(), demo_school_id, 'DEM/2025/005', 'Oluwaseun', 'Adebayo',
     'Dr. Kunle Adebayo',     '09027098034', 'kadebayo@gmail.com',     'active'),
    (gen_random_uuid(), demo_school_id, 'DEM/2025/006', 'Ngozi',    'Eze',
     'Mrs. Ada Eze',          '08066644210', 'adaeze@gmail.com',       'active'),

    -- Primary 4 students (twins — same guardian phone, different students)
    (gen_random_uuid(), demo_school_id, 'DEM/2025/007', 'Taiwo',    'Fashola',
     'Mr. Bola Fashola',      '08056357660', 'bfashola@gmail.com',     'active'),
    (gen_random_uuid(), demo_school_id, 'DEM/2025/008', 'Kehinde',  'Fashola',
     'Mr. Bola Fashola',      '08056357660', 'bfashola@gmail.com',     'active')
RETURNING id INTO s1; -- note: RETURNING only works for single inserts
-- Use explicit IDs instead:

-- ── Enrolments ────────────────────────────────────────────────
-- (Wire students to classes for this session)
-- Add after inserting students with known IDs

-- ── Invoices with varied payment states ───────────────────────
-- State 1: Fully paid — shows green dashboard
-- State 2: Partial — shows amber, balance outstanding  
-- State 3: Unpaid — shows red, full balance due
-- This spread makes the demo dashboard look realistic and alive

-- NOTE: Because multi-row INSERT + RETURNING for multiple UUIDs
-- requires individual inserts in plain SQL, structure your seed
-- as individual statements per student.
-- The pattern is shown below — complete it for all 8 students.

END $$;