--
-- PostgreSQL database dump
--

\restrict Qb7X629Gbu2MCAF19p6h8Jch8qTxsjHXtM3An90rDybU7gbvkM29aePQO5gh7Rz

-- Dumped from database version 17.6
-- Dumped by pg_dump version 17.9 (Ubuntu 17.9-0ubuntu0.25.10.1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: schoolpay; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA schoolpay;


--
-- Name: SCHEMA schoolpay; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA schoolpay IS 'All SchoolPay SaaS tables. Isolated from restaurant/n8n in public schema.';


--
-- Name: auth_school_id(); Type: FUNCTION; Schema: schoolpay; Owner: -
--

CREATE FUNCTION schoolpay.auth_school_id() RETURNS uuid
    LANGUAGE plpgsql STABLE SECURITY DEFINER
    AS $$
BEGIN
    RETURN (auth.jwt() ->> 'school_id')::UUID;
EXCEPTION WHEN OTHERS THEN
    RETURN NULL;
END;
$$;


--
-- Name: FUNCTION auth_school_id(); Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON FUNCTION schoolpay.auth_school_id() IS 'Extracts school_id from JWT. Used in all RLS policies.';


--
-- Name: auth_user_role(); Type: FUNCTION; Schema: schoolpay; Owner: -
--

CREATE FUNCTION schoolpay.auth_user_role() RETURNS text
    LANGUAGE plpgsql STABLE SECURITY DEFINER
    AS $$
BEGIN
    RETURN auth.jwt() ->> 'user_role';
EXCEPTION WHEN OTHERS THEN
    RETURN NULL;
END;
$$;


--
-- Name: enforce_single_active_term(); Type: FUNCTION; Schema: schoolpay; Owner: -
--

CREATE FUNCTION schoolpay.enforce_single_active_term() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF NEW.is_active = TRUE THEN
        UPDATE terms 
        SET is_active = FALSE 
        WHERE school_id = NEW.school_id 
        AND id != NEW.id;
    END IF;
    RETURN NEW;
END;
$$;


--
-- Name: fn_generate_referral_code(text); Type: FUNCTION; Schema: schoolpay; Owner: -
--

CREATE FUNCTION schoolpay.fn_generate_referral_code(p_school_name text) RETURNS text
    LANGUAGE plpgsql
    AS $$
DECLARE
    v_prefix   TEXT;
    v_code     TEXT;
    v_attempts INTEGER := 0;
BEGIN
    v_prefix := UPPER(REGEXP_REPLACE(p_school_name, '[^a-zA-Z]', '', 'g'));
    v_prefix := LEFT(v_prefix, 3);
    IF LENGTH(v_prefix) < 3 THEN
        v_prefix := RPAD(v_prefix, 3, 'X');
    END IF;
    LOOP
        v_code := v_prefix || '-' || LPAD(FLOOR(RANDOM() * 9000 + 1000)::TEXT, 4, '0');
        EXIT WHEN NOT EXISTS (SELECT 1 FROM schools WHERE referral_code = v_code);
        v_attempts := v_attempts + 1;
        IF v_attempts > 20 THEN
            v_code := v_prefix || '-' || UPPER(SUBSTRING(gen_random_uuid()::TEXT, 1, 5));
            EXIT;
        END IF;
    END LOOP;
    RETURN v_code;
END;
$$;


--
-- Name: fn_qualify_referral(); Type: FUNCTION; Schema: schoolpay; Owner: -
--

CREATE FUNCTION schoolpay.fn_qualify_referral() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE
    v_total           INTEGER;
    v_credit_students INTEGER := 0;
    v_free_terms      INTEGER := 0;
    v_reward_type     TEXT;
BEGIN
    -- Only proceed when both gates now TRUE and still pending
    IF NOT (NEW.onboarding_fee_paid AND NEW.first_subscription_paid) THEN
        RETURN NEW;
    END IF;
    IF NEW.status <> 'pending' THEN
        RETURN NEW;
    END IF;

    -- Count qualified + rewarded referrals for this school (this one not yet counted)
    SELECT COUNT(*) + 1 INTO v_total
    FROM referrals
    WHERE referring_school_id = NEW.referring_school_id
      AND status IN ('qualified', 'rewarded');

    -- Milestone reward
    IF v_total % 5 = 0 THEN
        v_free_terms      := 2;
        v_credit_students := 15;
        v_reward_type     := 'two_terms_free';
    ELSIF v_total % 3 = 0 THEN
        v_free_terms      := 1;
        v_credit_students := 15;
        v_reward_type     := 'term_free';
    ELSE
        v_credit_students := 15;
        v_reward_type     := 'student_credit';
    END IF;

    -- Stack onto referring school
    UPDATE schools SET
        total_referrals_made     = v_total,
        referral_credit_students = referral_credit_students + v_credit_students,
        referral_free_terms      = referral_free_terms      + v_free_terms,
        referral_credit_expires_at = GREATEST(
            COALESCE(referral_credit_expires_at, NOW()),
            NOW() + INTERVAL '8 months'
        )
    WHERE id = NEW.referring_school_id;

    NEW.status            := 'qualified';
    NEW.qualified_at      := NOW();
    NEW.reward_type       := v_reward_type;
    NEW.reward_applied_at := NOW();

    RETURN NEW;
END;
$$;


--
-- Name: generate_receipt_number(); Type: FUNCTION; Schema: schoolpay; Owner: -
--

CREATE FUNCTION schoolpay.generate_receipt_number() RETURNS text
    LANGUAGE plpgsql
    AS $$
BEGIN
    RETURN 'RCP/' || EXTRACT(YEAR FROM now()) || '/' ||
           LPAD(nextval('receipt_number_seq')::TEXT, 6, '0');
END;
$$;


--
-- Name: is_platform_admin(); Type: FUNCTION; Schema: schoolpay; Owner: -
--

CREATE FUNCTION schoolpay.is_platform_admin() RETURNS boolean
    LANGUAGE plpgsql STABLE SECURITY DEFINER
    AS $$
BEGIN
    RETURN (auth.jwt() ->> 'is_platform_admin')::BOOLEAN;
EXCEPTION WHEN OTHERS THEN
    RETURN false;
END;
$$;


--
-- Name: set_updated_at(); Type: FUNCTION; Schema: schoolpay; Owner: -
--

CREATE FUNCTION schoolpay.set_updated_at() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  NEW.updated_at = NOW();
  RETURN NEW;
END;
$$;


--
-- Name: update_invoice_on_payment(); Type: FUNCTION; Schema: schoolpay; Owner: -
--

CREATE FUNCTION schoolpay.update_invoice_on_payment() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    AS $$
BEGIN
  UPDATE schoolpay.invoices
  SET
    amount_paid = (
      SELECT COALESCE(SUM(amount), 0)
      FROM schoolpay.payments
      WHERE invoice_id = NEW.invoice_id
        AND status = 'success'
        AND is_voided = FALSE
    ),
    status = CASE
      WHEN (
        SELECT COALESCE(SUM(amount), 0)
        FROM schoolpay.payments
        WHERE invoice_id = NEW.invoice_id
          AND status = 'success'
          AND is_voided = FALSE
      ) <= 0 THEN 'unpaid'
      WHEN (
        SELECT COALESCE(SUM(amount), 0)
        FROM schoolpay.payments
        WHERE invoice_id = NEW.invoice_id
          AND status = 'success'
          AND is_voided = FALSE
      ) >= total_amount THEN 'paid'
      ELSE 'partial'
    END,
    updated_at = now()
  WHERE id = NEW.invoice_id;
  RETURN NEW;
END;
$$;


--
-- Name: update_updated_at_column(); Type: FUNCTION; Schema: schoolpay; Owner: -
--

CREATE FUNCTION schoolpay.update_updated_at_column() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: academic_sessions; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.academic_sessions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    name text NOT NULL,
    start_date date,
    end_date date,
    is_active boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY schoolpay.academic_sessions FORCE ROW LEVEL SECURITY;


--
-- Name: activity_logs; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.activity_logs (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid,
    user_id uuid,
    action text NOT NULL,
    entity_type text,
    entity_id uuid,
    metadata jsonb DEFAULT '{}'::jsonb,
    ip_address text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY schoolpay.activity_logs FORCE ROW LEVEL SECURITY;


--
-- Name: classes; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.classes (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    name text NOT NULL,
    level text,
    capacity integer DEFAULT 40,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY schoolpay.classes FORCE ROW LEVEL SECURITY;


--
-- Name: fee_line_items; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.fee_line_items (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    fee_structure_id uuid NOT NULL,
    school_id uuid NOT NULL,
    name text NOT NULL,
    category text DEFAULT 'tuition'::text NOT NULL,
    amount numeric(12,2) NOT NULL,
    is_mandatory boolean DEFAULT true NOT NULL,
    is_one_time boolean DEFAULT false NOT NULL,
    sort_order integer DEFAULT 0,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT fee_line_items_amount_check CHECK ((amount >= (0)::numeric)),
    CONSTRAINT fee_line_items_category_check CHECK ((category = ANY (ARRAY['tuition'::text, 'development'::text, 'feeding'::text, 'transport'::text, 'uniform'::text, 'books'::text, 'exam'::text, 'pta'::text, 'sport'::text, 'lesson'::text, 'other'::text])))
);

ALTER TABLE ONLY schoolpay.fee_line_items FORCE ROW LEVEL SECURITY;


--
-- Name: fee_structures; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.fee_structures (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    class_id uuid NOT NULL,
    term_id uuid NOT NULL,
    name text NOT NULL,
    due_date date NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY schoolpay.fee_structures FORCE ROW LEVEL SECURITY;


--
-- Name: invoice_line_items; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.invoice_line_items (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    invoice_id uuid NOT NULL,
    school_id uuid NOT NULL,
    name text NOT NULL,
    category text NOT NULL,
    amount numeric(12,2) NOT NULL,
    is_mandatory boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY schoolpay.invoice_line_items FORCE ROW LEVEL SECURITY;


--
-- Name: invoices; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.invoices (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    student_id uuid NOT NULL,
    term_id uuid NOT NULL,
    fee_structure_id uuid,
    subtotal numeric(12,2) DEFAULT 0 NOT NULL,
    discount_amount numeric(12,2) DEFAULT 0 NOT NULL,
    arrears_amount numeric(12,2) DEFAULT 0 NOT NULL,
    total_amount numeric(12,2) DEFAULT 0 NOT NULL,
    amount_paid numeric(12,2) DEFAULT 0 NOT NULL,
    status text DEFAULT 'unpaid'::text NOT NULL,
    due_date date,
    payment_token uuid DEFAULT gen_random_uuid() NOT NULL,
    generated_by uuid,
    generated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    late_fee_amount numeric(12,2) DEFAULT 0 NOT NULL,
    currency text DEFAULT 'NGN'::text NOT NULL,
    CONSTRAINT invoices_status_check CHECK ((status = ANY (ARRAY['unpaid'::text, 'partial'::text, 'paid'::text, 'waived'::text, 'cancelled'::text])))
);

ALTER TABLE ONLY schoolpay.invoices FORCE ROW LEVEL SECURITY;


--
-- Name: COLUMN invoices.late_fee_amount; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.invoices.late_fee_amount IS 'Accumulated late fee penalties added to this invoice after due date.';


--
-- Name: COLUMN invoices.currency; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.invoices.currency IS 'ISO 4217 currency code. Default NGN. Future: USD, GBP for diaspora parents.';


--
-- Name: notification_logs; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.notification_logs (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    student_id uuid,
    recipient text NOT NULL,
    channel text NOT NULL,
    message_type text NOT NULL,
    message_body text,
    status text DEFAULT 'sent'::text NOT NULL,
    provider_ref text,
    sent_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    days_overdue integer,
    urgency_level text,
    message_preview text,
    notification_type text,
    sms_status text,
    whatsapp_status text,
    sent_at timestamp with time zone,
    phone text,
    payment_id uuid,
    CONSTRAINT notification_logs_channel_check CHECK ((channel = ANY (ARRAY['sms'::text, 'email'::text, 'whatsapp'::text]))),
    CONSTRAINT notification_logs_status_check CHECK ((status = ANY (ARRAY['sent'::text, 'delivered'::text, 'failed'::text])))
);

ALTER TABLE ONLY schoolpay.notification_logs FORCE ROW LEVEL SECURITY;


--
-- Name: onboarding_fees; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.onboarding_fees (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    student_count integer NOT NULL,
    tier text NOT NULL,
    amount numeric(12,2) NOT NULL,
    paid boolean DEFAULT false NOT NULL,
    paid_at timestamp with time zone,
    notes text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid,
    CONSTRAINT onboarding_fees_tier_check CHECK ((tier = ANY (ARRAY['small'::text, 'medium'::text, 'large'::text])))
);


--
-- Name: TABLE onboarding_fees; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON TABLE schoolpay.onboarding_fees IS 'One-time onboarding fee charged per school. ₦75k small / ₦100k medium / ₦150k large.';


--
-- Name: payments; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.payments (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    student_id uuid NOT NULL,
    amount numeric(12,2) NOT NULL,
    payment_method text NOT NULL,
    reference text,
    receipt_number text,
    status text DEFAULT 'pending'::text NOT NULL,
    is_voided boolean DEFAULT false NOT NULL,
    voided_by uuid,
    voided_at timestamp with time zone,
    void_reason text,
    approval_status text,
    approved_by uuid,
    approved_at timestamp with time zone,
    proof_url text,
    paystack_channel text,
    paystack_fees numeric(10,2) DEFAULT 0,
    narration text,
    recorded_by uuid,
    payment_date timestamp with time zone DEFAULT now() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    branch text,
    collection_point text,
    late_fee_amount numeric(12,2) DEFAULT 0 NOT NULL,
    currency text DEFAULT 'NGN'::text NOT NULL,
    convenience_fee numeric(10,2) DEFAULT 0 NOT NULL,
    total_charged numeric(12,2),
    paystack_deduction numeric(10,2),
    CONSTRAINT payments_amount_check CHECK ((amount > (0)::numeric)),
    CONSTRAINT payments_approval_status_check CHECK ((approval_status = ANY (ARRAY[NULL::text, 'pending_approval'::text, 'approved'::text, 'rejected'::text]))),
    CONSTRAINT payments_payment_method_check CHECK ((payment_method = ANY (ARRAY['paystack'::text, 'bank_transfer'::text, 'cash'::text, 'pos'::text, 'waiver'::text]))),
    CONSTRAINT payments_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'success'::text, 'failed'::text, 'reversed'::text])))
);

ALTER TABLE ONLY schoolpay.payments FORCE ROW LEVEL SECURITY;


--
-- Name: COLUMN payments.branch; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.payments.branch IS 'School branch where cash/POS was collected. Null for online payments.';


--
-- Name: COLUMN payments.collection_point; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.payments.collection_point IS 'Specific desk or office within the branch. Optional granularity.';


--
-- Name: COLUMN payments.late_fee_amount; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.payments.late_fee_amount IS 'Late payment penalty included in this payment. 0 if paid on time.';


--
-- Name: COLUMN payments.currency; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.payments.currency IS 'Currency of this payment. Must match invoice currency.';


--
-- Name: COLUMN payments.convenience_fee; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.payments.convenience_fee IS 'Paystack fee passed to parent. 0 for cash/bank transfer.';


--
-- Name: COLUMN payments.total_charged; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.payments.total_charged IS 'What parent actually paid (amount + convenience_fee).';


--
-- Name: COLUMN payments.paystack_deduction; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.payments.paystack_deduction IS 'What Paystack deducted. School receives total_charged - paystack_deduction.';


--
-- Name: platform_settings; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.platform_settings (
    id integer DEFAULT 1 NOT NULL,
    onboarding_fee_small numeric DEFAULT 75000 NOT NULL,
    onboarding_fee_medium numeric DEFAULT 100000 NOT NULL,
    onboarding_fee_large numeric DEFAULT 150000 NOT NULL,
    sms_unit_price numeric DEFAULT 15000 NOT NULL,
    bank_name text,
    bank_account_name text,
    bank_account_number text,
    paystack_payment_link text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: platform_subscriptions; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.platform_subscriptions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    term_label text NOT NULL,
    student_count integer DEFAULT 0 NOT NULL,
    price_per_student numeric(10,2) DEFAULT 500.00 NOT NULL,
    total_amount numeric(12,2) DEFAULT 0 NOT NULL,
    discount_amount numeric(12,2) DEFAULT 0 NOT NULL,
    amount_due numeric(12,2) DEFAULT 0 NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    due_date date,
    grace_period_ends date,
    paid_at timestamp with time zone,
    payment_reference text,
    notes text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    billing_cycle text DEFAULT 'termly'::text NOT NULL,
    billable_students integer DEFAULT 100 NOT NULL,
    tier_label text DEFAULT 'Starter'::text NOT NULL,
    rate_per_student numeric(10,2) DEFAULT 1000 NOT NULL,
    base_amount numeric(12,2),
    penalty_amount numeric(12,2) DEFAULT 0 NOT NULL,
    penalty_applied_at timestamp with time zone,
    penalty_waived boolean DEFAULT false NOT NULL,
    includes_renewal_fee boolean DEFAULT false NOT NULL,
    terms_covered integer DEFAULT 1 NOT NULL,
    referral_reward text,
    onboarding_fee_amount numeric DEFAULT 0 NOT NULL,
    includes_onboarding_fee boolean DEFAULT false NOT NULL,
    CONSTRAINT platform_subscriptions_billing_cycle_check CHECK ((billing_cycle = ANY (ARRAY['termly'::text, 'annual'::text]))),
    CONSTRAINT platform_subscriptions_referral_reward_check CHECK ((referral_reward = ANY (ARRAY['student_credit'::text, 'term_free'::text, 'two_terms_free'::text]))),
    CONSTRAINT platform_subscriptions_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'paid'::text, 'overdue'::text, 'waived'::text, 'suspended'::text])))
);


--
-- Name: COLUMN platform_subscriptions.student_count; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.platform_subscriptions.student_count IS 'Actual enrolled students at time of invoice.';


--
-- Name: COLUMN platform_subscriptions.billing_cycle; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.platform_subscriptions.billing_cycle IS 'termly = one term at a time. annual = 3 terms upfront with 10% discount.';


--
-- Name: COLUMN platform_subscriptions.billable_students; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.platform_subscriptions.billable_students IS 'max(student_count, 100) — minimum floor applied.';


--
-- Name: COLUMN platform_subscriptions.penalty_amount; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.platform_subscriptions.penalty_amount IS '5% late fee added after grace_period_ends. 0 if paid on time.';


--
-- Name: COLUMN platform_subscriptions.penalty_waived; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.platform_subscriptions.penalty_waived IS 'Set true by super admin to waive penalty for a school.';


--
-- Name: COLUMN platform_subscriptions.terms_covered; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.platform_subscriptions.terms_covered IS '1 for termly, 3 for annual.';


--
-- Name: platform_users; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.platform_users (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    email text NOT NULL,
    full_name text NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    role text DEFAULT 'super_admin'::text NOT NULL,
    auth_id uuid,
    created_by uuid,
    CONSTRAINT platform_users_role_check CHECK ((role = ANY (ARRAY['platform_admin'::text, 'platform_support'::text])))
);


--
-- Name: receipt_number_seq; Type: SEQUENCE; Schema: schoolpay; Owner: -
--

CREATE SEQUENCE schoolpay.receipt_number_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: referrals; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.referrals (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    referring_school_id uuid NOT NULL,
    referred_school_id uuid NOT NULL,
    referral_code_used text NOT NULL,
    onboarding_fee_paid boolean DEFAULT false NOT NULL,
    onboarding_fee_paid_at timestamp with time zone,
    first_subscription_paid boolean DEFAULT false NOT NULL,
    first_subscription_paid_at timestamp with time zone,
    status text DEFAULT 'pending'::text NOT NULL,
    qualified_at timestamp with time zone,
    reward_type text,
    reward_applied_at timestamp with time zone,
    reward_subscription_id uuid,
    notes text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT referrals_reward_type_check CHECK ((reward_type = ANY (ARRAY['student_credit'::text, 'term_free'::text, 'two_terms_free'::text]))),
    CONSTRAINT referrals_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'qualified'::text, 'rewarded'::text])))
);


--
-- Name: school_bank_accounts; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.school_bank_accounts (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    bank_name text NOT NULL,
    bank_code text NOT NULL,
    account_number text NOT NULL,
    account_name text NOT NULL,
    paystack_subaccount_code text,
    paystack_subaccount_id bigint,
    is_verified boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: school_config; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.school_config (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    key text NOT NULL,
    value text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: schools; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.schools (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name text NOT NULL,
    subdomain text NOT NULL,
    address text,
    phone text,
    email text,
    logo_url text,
    subscription_status text DEFAULT 'trial'::text NOT NULL,
    trial_ends_at timestamp with time zone,
    is_active boolean DEFAULT true NOT NULL,
    referred_by uuid,
    referral_discount numeric(5,2) DEFAULT 0,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    state text,
    minimum_billing_floor integer DEFAULT 100 NOT NULL,
    termii_api_key text,
    termii_sender_id text DEFAULT 'SchoolPay'::text,
    referral_code text,
    referred_by_school_id uuid,
    referral_credit_students integer DEFAULT 0 NOT NULL,
    referral_credit_amount numeric(12,2) DEFAULT 0 NOT NULL,
    referral_free_terms integer DEFAULT 0 NOT NULL,
    referral_credit_expires_at timestamp with time zone,
    total_referrals_made integer DEFAULT 0 NOT NULL,
    onboarding_fee_paid boolean DEFAULT false NOT NULL,
    CONSTRAINT schools_subscription_status_check CHECK ((subscription_status = ANY (ARRAY['trial'::text, 'active'::text, 'suspended'::text, 'cancelled'::text])))
);


--
-- Name: COLUMN schools.address; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.schools.address IS 'School physical address — printed on PDF receipts';


--
-- Name: COLUMN schools.phone; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.schools.phone IS 'School contact phone — printed on PDF receipts';



--
-- Name: COLUMN schools.termii_api_key; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.schools.termii_api_key IS 'School''s own Termii API key. NULL = use platform fallback key.';


--
-- Name: COLUMN schools.termii_sender_id; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.schools.termii_sender_id IS 'School''s Termii sender ID (e.g. GREENFIELD). NULL = use SchoolPay default.';


--
-- Name: COLUMN schools.referral_credit_students; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.schools.referral_credit_students IS '15 per confirmed referral. Reduces billable student count on next invoice.';


--
-- Name: COLUMN schools.referral_free_terms; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.schools.referral_free_terms IS 'Free terms banked. 1 per 3rd referral (cap ₦200k), 2 per 5th (cap ₦400k).';


--
-- Name: COLUMN schools.referral_credit_expires_at; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.schools.referral_credit_expires_at IS 'All unused credits forfeit after this date. Extended with each new reward.';


--
-- Name: student_enrollments; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.student_enrollments (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    student_id uuid NOT NULL,
    session_id uuid NOT NULL,
    class_id uuid NOT NULL,
    enrolled_at timestamp with time zone DEFAULT now() NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    arm character varying(10) DEFAULT NULL::character varying
);

ALTER TABLE ONLY schoolpay.student_enrollments FORCE ROW LEVEL SECURITY;


--
-- Name: COLUMN student_enrollments.arm; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON COLUMN schoolpay.student_enrollments.arm IS 'Class arm/stream e.g. A, B, C or Gold, Silver. NULL = no arms.';


--
-- Name: students; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.students (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    admission_number text NOT NULL,
    first_name text NOT NULL,
    last_name text NOT NULL,
    middle_name text,
    date_of_birth date,
    gender text,
    photo_url text,
    guardian_name text NOT NULL,
    guardian_phone text NOT NULL,
    guardian_email text,
    guardian_relationship text DEFAULT 'parent'::text,
    alt_guardian_name text,
    alt_guardian_phone text,
    status text DEFAULT 'active'::text NOT NULL,
    scholarship_percent numeric(5,2) DEFAULT 0,
    has_sibling_discount boolean DEFAULT false,
    state_of_origin text,
    lga text,
    religion text,
    blood_group text,
    genotype text,
    admission_date date DEFAULT CURRENT_DATE,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT students_gender_check CHECK ((gender = ANY (ARRAY['male'::text, 'female'::text]))),
    CONSTRAINT students_status_check CHECK ((status = ANY (ARRAY['active'::text, 'graduated'::text, 'withdrawn'::text, 'suspended'::text, 'deceased'::text])))
);

ALTER TABLE ONLY schoolpay.students FORCE ROW LEVEL SECURITY;


--
-- Name: terms; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.terms (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    session_id uuid NOT NULL,
    name text NOT NULL,
    start_date date,
    end_date date,
    is_active boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY schoolpay.terms FORCE ROW LEVEL SECURITY;


--
-- Name: users; Type: TABLE; Schema: schoolpay; Owner: -
--

CREATE TABLE schoolpay.users (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    school_id uuid NOT NULL,
    auth_id uuid,
    full_name text NOT NULL,
    email text NOT NULL,
    phone text,
    role text NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    last_login timestamp with time zone,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT users_role_check CHECK ((role = ANY (ARRAY['school_admin'::text, 'bursar'::text, 'teacher'::text, 'accountant'::text])))
);

ALTER TABLE ONLY schoolpay.users FORCE ROW LEVEL SECURITY;


--
-- Name: v_class_collection_summary; Type: VIEW; Schema: schoolpay; Owner: -
--

CREATE VIEW schoolpay.v_class_collection_summary AS
 SELECT i.school_id,
    i.term_id,
    t.name AS term_name,
    sess.name AS session_name,
    c.id AS class_id,
    c.name AS class_name,
    count(i.id) AS total_students,
    count(i.id) FILTER (WHERE (i.status = 'paid'::text)) AS fully_paid,
    count(i.id) FILTER (WHERE (i.status = 'partial'::text)) AS partial_paid,
    count(i.id) FILTER (WHERE (i.status = 'unpaid'::text)) AS not_paid,
    count(i.id) FILTER (WHERE (i.status = 'waived'::text)) AS waived,
    sum(i.total_amount) AS total_expected,
    sum(i.amount_paid) AS total_collected,
    sum((i.total_amount - i.amount_paid)) AS total_outstanding,
        CASE
            WHEN (sum(i.total_amount) > (0)::numeric) THEN round(((sum(i.amount_paid) / sum(i.total_amount)) * (100)::numeric), 1)
            ELSE (0)::numeric
        END AS collection_rate_pct
   FROM ((((schoolpay.invoices i
     JOIN schoolpay.terms t ON ((t.id = i.term_id)))
     JOIN schoolpay.academic_sessions sess ON ((sess.id = t.session_id)))
     LEFT JOIN schoolpay.student_enrollments se ON (((se.student_id = i.student_id) AND (se.session_id = t.session_id))))
     LEFT JOIN schoolpay.classes c ON ((c.id = se.class_id)))
  WHERE (i.status <> 'cancelled'::text)
  GROUP BY i.school_id, i.term_id, t.name, sess.name, c.id, c.name;


--
-- Name: v_class_summary; Type: VIEW; Schema: schoolpay; Owner: -
--

CREATE VIEW schoolpay.v_class_summary AS
 SELECT s.school_id,
    se.session_id,
    se.class_id,
    c.name AS class_name,
    se.arm,
        CASE
            WHEN ((se.arm IS NOT NULL) AND ((se.arm)::text <> ''::text)) THEN ((c.name || ' '::text) || (se.arm)::text)
            ELSE c.name
        END AS class_arm_name,
    count(DISTINCT s.id) AS student_count,
    count(DISTINCT i.id) AS invoice_count,
    COALESCE(sum(i.total_amount), (0)::numeric) AS total_invoiced,
    COALESCE(sum(i.amount_paid), (0)::numeric) AS total_collected,
    COALESCE(sum((i.total_amount - i.amount_paid)), (0)::numeric) AS total_outstanding,
    count(DISTINCT i.id) FILTER (WHERE (i.status = 'paid'::text)) AS paid_count,
    count(DISTINCT i.id) FILTER (WHERE (i.status = 'partial'::text)) AS partial_count,
    count(DISTINCT i.id) FILTER (WHERE (i.status = 'unpaid'::text)) AS unpaid_count,
        CASE
            WHEN (COALESCE(sum(i.total_amount), (0)::numeric) > (0)::numeric) THEN round(((COALESCE(sum(i.amount_paid), (0)::numeric) / sum(i.total_amount)) * (100)::numeric), 1)
            ELSE (0)::numeric
        END AS collection_rate
   FROM ((((schoolpay.students s
     JOIN schoolpay.student_enrollments se ON ((se.student_id = s.id)))
     JOIN schoolpay.classes c ON ((c.id = se.class_id)))
     LEFT JOIN schoolpay.terms t ON (((t.session_id = se.session_id) AND (t.is_active = true))))
     LEFT JOIN schoolpay.invoices i ON (((i.student_id = s.id) AND (i.term_id = t.id))))
  WHERE (s.status = 'active'::text)
  GROUP BY s.school_id, se.session_id, se.class_id, c.name, se.arm;


--
-- Name: v_daily_collection; Type: VIEW; Schema: schoolpay; Owner: -
--

CREATE VIEW schoolpay.v_daily_collection AS
 SELECT school_id,
    date(payment_date) AS payment_date,
    payment_method,
    branch,
    currency,
    count(id) AS transaction_count,
    sum(amount) AS total_amount,
    sum(late_fee_amount) AS total_late_fees,
    count(id) FILTER (WHERE (is_voided = true)) AS voided_count,
    sum(amount) FILTER (WHERE (is_voided = true)) AS voided_amount
   FROM schoolpay.payments p
  WHERE (status = 'success'::text)
  GROUP BY school_id, (date(payment_date)), payment_method, branch, currency
  ORDER BY (date(payment_date)) DESC;


--
-- Name: VIEW v_daily_collection; Type: COMMENT; Schema: schoolpay; Owner: -
--

COMMENT ON VIEW schoolpay.v_daily_collection IS 'Daily collection totals by payment method and branch. Bursar reconciliation.';


--
-- Name: v_platform_overview; Type: VIEW; Schema: schoolpay; Owner: -
--

CREATE VIEW schoolpay.v_platform_overview AS
 SELECT sc.id AS school_id,
    sc.name AS school_name,
    sc.subdomain,
    sc.subscription_status,
    sc.is_active,
    sc.created_at AS onboarded_at,
    ( SELECT count(*) AS count
           FROM schoolpay.students st
          WHERE ((st.school_id = sc.id) AND (st.status = 'active'::text))) AS active_students,
    ( SELECT count(*) AS count
           FROM schoolpay.users u
          WHERE ((u.school_id = sc.id) AND (u.is_active = true))) AS staff_count,
    ps.term_label,
    ps.student_count AS billed_students,
    ps.amount_due AS subscription_due,
    ps.status AS subscription_payment_status,
    ps.due_date AS subscription_due_date,
    ref.name AS referred_by_school
   FROM ((schoolpay.schools sc
     LEFT JOIN LATERAL ( SELECT platform_subscriptions.id,
            platform_subscriptions.school_id,
            platform_subscriptions.term_label,
            platform_subscriptions.student_count,
            platform_subscriptions.price_per_student,
            platform_subscriptions.total_amount,
            platform_subscriptions.discount_amount,
            platform_subscriptions.amount_due,
            platform_subscriptions.status,
            platform_subscriptions.due_date,
            platform_subscriptions.grace_period_ends,
            platform_subscriptions.paid_at,
            platform_subscriptions.payment_reference,
            platform_subscriptions.notes,
            platform_subscriptions.created_at
           FROM schoolpay.platform_subscriptions
          WHERE (platform_subscriptions.school_id = sc.id)
          ORDER BY platform_subscriptions.created_at DESC
         LIMIT 1) ps ON (true))
     LEFT JOIN schoolpay.schools ref ON ((ref.id = sc.referred_by)))
  ORDER BY sc.created_at DESC;


--
-- Name: v_school_term_dashboard; Type: VIEW; Schema: schoolpay; Owner: -
--

CREATE VIEW schoolpay.v_school_term_dashboard AS
 SELECT i.school_id,
    i.term_id,
    t.name AS term_name,
    sess.name AS session_name,
    count(DISTINCT i.student_id) AS total_students_billed,
    count(i.id) FILTER (WHERE (i.status = 'paid'::text)) AS paid_count,
    count(i.id) FILTER (WHERE (i.status = 'partial'::text)) AS partial_count,
    count(i.id) FILTER (WHERE ((i.status = 'unpaid'::text) OR (i.status = 'partial'::text))) AS debtors_count,
    sum(i.total_amount) AS total_expected,
    sum(i.amount_paid) AS total_collected,
    sum((i.total_amount - i.amount_paid)) AS total_outstanding,
        CASE
            WHEN (sum(i.total_amount) > (0)::numeric) THEN round(((sum(i.amount_paid) / sum(i.total_amount)) * (100)::numeric), 1)
            ELSE (0)::numeric
        END AS collection_rate_pct
   FROM ((schoolpay.invoices i
     JOIN schoolpay.terms t ON ((t.id = i.term_id)))
     JOIN schoolpay.academic_sessions sess ON ((sess.id = t.session_id)))
  WHERE (i.status <> 'cancelled'::text)
  GROUP BY i.school_id, i.term_id, t.name, sess.name;


--
-- Name: v_student_fee_status; Type: VIEW; Schema: schoolpay; Owner: -
--

CREATE VIEW schoolpay.v_student_fee_status AS
 SELECT s.id AS student_id,
    s.school_id,
    s.admission_number,
    s.first_name,
    s.last_name,
    ((s.first_name || ' '::text) || s.last_name) AS full_name,
    s.guardian_name,
    s.guardian_phone,
    s.status AS student_status,
    s.scholarship_percent,
    se.session_id,
    se.class_id,
    se.arm,
    c.name AS class_name,
        CASE
            WHEN ((se.arm IS NOT NULL) AND ((se.arm)::text <> ''::text)) THEN ((c.name || ' '::text) || (se.arm)::text)
            ELSE c.name
        END AS class_arm_name,
    t.id AS term_id,
    t.name AS term_name,
    acs.name AS session_name,
    i.id AS invoice_id,
    i.total_amount,
    i.amount_paid,
    i.arrears_amount,
    (i.total_amount - i.amount_paid) AS balance,
    i.status AS payment_status,
    i.due_date,
        CASE
            WHEN ((i.due_date IS NOT NULL) AND (i.status = ANY (ARRAY['unpaid'::text, 'partial'::text])) AND (i.due_date < CURRENT_DATE)) THEN true
            ELSE false
        END AS is_overdue,
    i.payment_token
   FROM (((((schoolpay.students s
     LEFT JOIN schoolpay.student_enrollments se ON ((se.student_id = s.id)))
     LEFT JOIN schoolpay.classes c ON ((c.id = se.class_id)))
     LEFT JOIN schoolpay.academic_sessions acs ON ((acs.id = se.session_id)))
     LEFT JOIN schoolpay.terms t ON (((t.session_id = se.session_id) AND (t.is_active = true))))
     LEFT JOIN schoolpay.invoices i ON (((i.student_id = s.id) AND (i.term_id = t.id))))
  WHERE (s.status = 'active'::text);


--
-- Name: academic_sessions academic_sessions_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.academic_sessions
    ADD CONSTRAINT academic_sessions_pkey PRIMARY KEY (id);


--
-- Name: academic_sessions academic_sessions_school_id_name_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.academic_sessions
    ADD CONSTRAINT academic_sessions_school_id_name_key UNIQUE (school_id, name);


--
-- Name: activity_logs activity_logs_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.activity_logs
    ADD CONSTRAINT activity_logs_pkey PRIMARY KEY (id);


--
-- Name: classes classes_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.classes
    ADD CONSTRAINT classes_pkey PRIMARY KEY (id);


--
-- Name: classes classes_school_id_name_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.classes
    ADD CONSTRAINT classes_school_id_name_key UNIQUE (school_id, name);


--
-- Name: fee_line_items fee_line_items_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.fee_line_items
    ADD CONSTRAINT fee_line_items_pkey PRIMARY KEY (id);


--
-- Name: fee_structures fee_structures_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.fee_structures
    ADD CONSTRAINT fee_structures_pkey PRIMARY KEY (id);


--
-- Name: fee_structures fee_structures_school_id_class_id_term_id_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.fee_structures
    ADD CONSTRAINT fee_structures_school_id_class_id_term_id_key UNIQUE (school_id, class_id, term_id);


--
-- Name: invoice_line_items invoice_line_items_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.invoice_line_items
    ADD CONSTRAINT invoice_line_items_pkey PRIMARY KEY (id);


--
-- Name: invoices invoices_payment_token_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.invoices
    ADD CONSTRAINT invoices_payment_token_key UNIQUE (payment_token);


--
-- Name: invoices invoices_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.invoices
    ADD CONSTRAINT invoices_pkey PRIMARY KEY (id);


--
-- Name: invoices invoices_student_id_term_id_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.invoices
    ADD CONSTRAINT invoices_student_id_term_id_key UNIQUE (student_id, term_id);


--
-- Name: notification_logs notification_logs_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.notification_logs
    ADD CONSTRAINT notification_logs_pkey PRIMARY KEY (id);


--
-- Name: onboarding_fees onboarding_fees_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.onboarding_fees
    ADD CONSTRAINT onboarding_fees_pkey PRIMARY KEY (id);


--
-- Name: payments payments_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.payments
    ADD CONSTRAINT payments_pkey PRIMARY KEY (id);


--
-- Name: payments payments_receipt_number_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.payments
    ADD CONSTRAINT payments_receipt_number_key UNIQUE (receipt_number);


--
-- Name: payments payments_reference_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.payments
    ADD CONSTRAINT payments_reference_key UNIQUE (reference);


--
-- Name: platform_settings platform_settings_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.platform_settings
    ADD CONSTRAINT platform_settings_pkey PRIMARY KEY (id);


--
-- Name: platform_subscriptions platform_subscriptions_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.platform_subscriptions
    ADD CONSTRAINT platform_subscriptions_pkey PRIMARY KEY (id);


--
-- Name: platform_users platform_users_email_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.platform_users
    ADD CONSTRAINT platform_users_email_key UNIQUE (email);


--
-- Name: platform_users platform_users_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.platform_users
    ADD CONSTRAINT platform_users_pkey PRIMARY KEY (id);


--
-- Name: referrals referrals_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.referrals
    ADD CONSTRAINT referrals_pkey PRIMARY KEY (id);


--
-- Name: school_bank_accounts school_bank_accounts_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.school_bank_accounts
    ADD CONSTRAINT school_bank_accounts_pkey PRIMARY KEY (id);


--
-- Name: school_config school_config_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.school_config
    ADD CONSTRAINT school_config_pkey PRIMARY KEY (id);


--
-- Name: school_config school_config_school_id_key_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.school_config
    ADD CONSTRAINT school_config_school_id_key_key UNIQUE (school_id, key);


--
-- Name: schools schools_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.schools
    ADD CONSTRAINT schools_pkey PRIMARY KEY (id);


--
-- Name: schools schools_referral_code_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.schools
    ADD CONSTRAINT schools_referral_code_key UNIQUE (referral_code);


--
-- Name: schools schools_subdomain_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.schools
    ADD CONSTRAINT schools_subdomain_key UNIQUE (subdomain);


--
-- Name: student_enrollments student_enrollments_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.student_enrollments
    ADD CONSTRAINT student_enrollments_pkey PRIMARY KEY (id);


--
-- Name: student_enrollments student_enrollments_student_id_session_id_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.student_enrollments
    ADD CONSTRAINT student_enrollments_student_id_session_id_key UNIQUE (student_id, session_id);


--
-- Name: students students_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.students
    ADD CONSTRAINT students_pkey PRIMARY KEY (id);


--
-- Name: students students_school_id_admission_number_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.students
    ADD CONSTRAINT students_school_id_admission_number_key UNIQUE (school_id, admission_number);


--
-- Name: terms terms_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.terms
    ADD CONSTRAINT terms_pkey PRIMARY KEY (id);


--
-- Name: terms terms_school_id_session_id_name_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.terms
    ADD CONSTRAINT terms_school_id_session_id_name_key UNIQUE (school_id, session_id, name);


--
-- Name: referrals uq_referral_pair; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.referrals
    ADD CONSTRAINT uq_referral_pair UNIQUE (referring_school_id, referred_school_id);


--
-- Name: school_bank_accounts uq_school_bank_account; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.school_bank_accounts
    ADD CONSTRAINT uq_school_bank_account UNIQUE (school_id);


--
-- Name: users users_auth_id_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.users
    ADD CONSTRAINT users_auth_id_key UNIQUE (auth_id);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);


--
-- Name: users users_school_id_email_key; Type: CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.users
    ADD CONSTRAINT users_school_id_email_key UNIQUE (school_id, email);


--
-- Name: idx_onboarding_fees_school; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE INDEX idx_onboarding_fees_school ON schoolpay.onboarding_fees USING btree (school_id);


--
-- Name: idx_payments_branch; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE INDEX idx_payments_branch ON schoolpay.payments USING btree (school_id, branch) WHERE (branch IS NOT NULL);


--
-- Name: idx_payments_late_fee; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE INDEX idx_payments_late_fee ON schoolpay.payments USING btree (school_id, late_fee_amount) WHERE (late_fee_amount > (0)::numeric);


--
-- Name: idx_platform_subs_paid_at; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE INDEX idx_platform_subs_paid_at ON schoolpay.platform_subscriptions USING btree (paid_at);


--
-- Name: idx_platform_users_email; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE INDEX idx_platform_users_email ON schoolpay.platform_users USING btree (email);


--
-- Name: idx_referrals_code; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE INDEX idx_referrals_code ON schoolpay.referrals USING btree (referral_code_used);


--
-- Name: idx_referrals_referred; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE INDEX idx_referrals_referred ON schoolpay.referrals USING btree (referred_school_id);


--
-- Name: idx_referrals_referring; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE INDEX idx_referrals_referring ON schoolpay.referrals USING btree (referring_school_id, status);


--
-- Name: idx_school_bank_accounts_school_id; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE INDEX idx_school_bank_accounts_school_id ON schoolpay.school_bank_accounts USING btree (school_id);


--
-- Name: idx_school_config_school; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE INDEX idx_school_config_school ON schoolpay.school_config USING btree (school_id);


--
-- Name: idx_student_enrollments_arm; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE INDEX idx_student_enrollments_arm ON schoolpay.student_enrollments USING btree (school_id, arm) WHERE (arm IS NOT NULL);


--
-- Name: platform_users_auth_id_unique; Type: INDEX; Schema: schoolpay; Owner: -
--

CREATE UNIQUE INDEX platform_users_auth_id_unique ON schoolpay.platform_users USING btree (auth_id) WHERE (auth_id IS NOT NULL);


--
-- Name: referrals trg_qualify_referral; Type: TRIGGER; Schema: schoolpay; Owner: -
--

CREATE TRIGGER trg_qualify_referral BEFORE UPDATE OF onboarding_fee_paid, first_subscription_paid ON schoolpay.referrals FOR EACH ROW EXECUTE FUNCTION schoolpay.fn_qualify_referral();


--
-- Name: school_bank_accounts trg_school_bank_accounts_updated_at; Type: TRIGGER; Schema: schoolpay; Owner: -
--

CREATE TRIGGER trg_school_bank_accounts_updated_at BEFORE UPDATE ON schoolpay.school_bank_accounts FOR EACH ROW EXECUTE FUNCTION schoolpay.update_updated_at_column();


--
-- Name: school_config trg_school_config_updated_at; Type: TRIGGER; Schema: schoolpay; Owner: -
--

CREATE TRIGGER trg_school_config_updated_at BEFORE UPDATE ON schoolpay.school_config FOR EACH ROW EXECUTE FUNCTION schoolpay.set_updated_at();


--
-- Name: terms trg_single_active_term; Type: TRIGGER; Schema: schoolpay; Owner: -
--

CREATE TRIGGER trg_single_active_term BEFORE INSERT OR UPDATE ON schoolpay.terms FOR EACH ROW EXECUTE FUNCTION schoolpay.enforce_single_active_term();


--
-- Name: payments trg_update_invoice_on_payment; Type: TRIGGER; Schema: schoolpay; Owner: -
--

CREATE TRIGGER trg_update_invoice_on_payment AFTER INSERT OR UPDATE ON schoolpay.payments FOR EACH ROW EXECUTE FUNCTION schoolpay.update_invoice_on_payment();


--
-- Name: academic_sessions academic_sessions_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.academic_sessions
    ADD CONSTRAINT academic_sessions_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: activity_logs activity_logs_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.activity_logs
    ADD CONSTRAINT activity_logs_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id);


--
-- Name: activity_logs activity_logs_user_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.activity_logs
    ADD CONSTRAINT activity_logs_user_id_fkey FOREIGN KEY (user_id) REFERENCES schoolpay.users(id);


--
-- Name: classes classes_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.classes
    ADD CONSTRAINT classes_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: fee_line_items fee_line_items_fee_structure_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.fee_line_items
    ADD CONSTRAINT fee_line_items_fee_structure_id_fkey FOREIGN KEY (fee_structure_id) REFERENCES schoolpay.fee_structures(id) ON DELETE CASCADE;


--
-- Name: fee_line_items fee_line_items_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.fee_line_items
    ADD CONSTRAINT fee_line_items_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id);


--
-- Name: fee_structures fee_structures_class_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.fee_structures
    ADD CONSTRAINT fee_structures_class_id_fkey FOREIGN KEY (class_id) REFERENCES schoolpay.classes(id);


--
-- Name: fee_structures fee_structures_created_by_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.fee_structures
    ADD CONSTRAINT fee_structures_created_by_fkey FOREIGN KEY (created_by) REFERENCES schoolpay.users(id);


--
-- Name: fee_structures fee_structures_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.fee_structures
    ADD CONSTRAINT fee_structures_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: fee_structures fee_structures_term_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.fee_structures
    ADD CONSTRAINT fee_structures_term_id_fkey FOREIGN KEY (term_id) REFERENCES schoolpay.terms(id);


--
-- Name: invoice_line_items invoice_line_items_invoice_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.invoice_line_items
    ADD CONSTRAINT invoice_line_items_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES schoolpay.invoices(id) ON DELETE CASCADE;


--
-- Name: invoice_line_items invoice_line_items_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.invoice_line_items
    ADD CONSTRAINT invoice_line_items_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id);


--
-- Name: invoices invoices_fee_structure_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.invoices
    ADD CONSTRAINT invoices_fee_structure_id_fkey FOREIGN KEY (fee_structure_id) REFERENCES schoolpay.fee_structures(id);


--
-- Name: invoices invoices_generated_by_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.invoices
    ADD CONSTRAINT invoices_generated_by_fkey FOREIGN KEY (generated_by) REFERENCES schoolpay.users(id);


--
-- Name: invoices invoices_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.invoices
    ADD CONSTRAINT invoices_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: invoices invoices_student_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.invoices
    ADD CONSTRAINT invoices_student_id_fkey FOREIGN KEY (student_id) REFERENCES schoolpay.students(id);


--
-- Name: invoices invoices_term_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.invoices
    ADD CONSTRAINT invoices_term_id_fkey FOREIGN KEY (term_id) REFERENCES schoolpay.terms(id);


--
-- Name: notification_logs notification_logs_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.notification_logs
    ADD CONSTRAINT notification_logs_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id);


--
-- Name: notification_logs notification_logs_sent_by_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.notification_logs
    ADD CONSTRAINT notification_logs_sent_by_fkey FOREIGN KEY (sent_by) REFERENCES schoolpay.users(id);


--
-- Name: notification_logs notification_logs_student_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.notification_logs
    ADD CONSTRAINT notification_logs_student_id_fkey FOREIGN KEY (student_id) REFERENCES schoolpay.students(id);


--
-- Name: onboarding_fees onboarding_fees_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.onboarding_fees
    ADD CONSTRAINT onboarding_fees_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: payments payments_approved_by_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.payments
    ADD CONSTRAINT payments_approved_by_fkey FOREIGN KEY (approved_by) REFERENCES schoolpay.users(id);


--
-- Name: payments payments_invoice_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.payments
    ADD CONSTRAINT payments_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES schoolpay.invoices(id);


--
-- Name: payments payments_recorded_by_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.payments
    ADD CONSTRAINT payments_recorded_by_fkey FOREIGN KEY (recorded_by) REFERENCES schoolpay.users(id);


--
-- Name: payments payments_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.payments
    ADD CONSTRAINT payments_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: payments payments_student_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.payments
    ADD CONSTRAINT payments_student_id_fkey FOREIGN KEY (student_id) REFERENCES schoolpay.students(id);


--
-- Name: payments payments_voided_by_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.payments
    ADD CONSTRAINT payments_voided_by_fkey FOREIGN KEY (voided_by) REFERENCES schoolpay.users(id);


--
-- Name: platform_subscriptions platform_subscriptions_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.platform_subscriptions
    ADD CONSTRAINT platform_subscriptions_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE RESTRICT;


--
-- Name: referrals referrals_referred_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.referrals
    ADD CONSTRAINT referrals_referred_school_id_fkey FOREIGN KEY (referred_school_id) REFERENCES schoolpay.schools(id);


--
-- Name: referrals referrals_referring_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.referrals
    ADD CONSTRAINT referrals_referring_school_id_fkey FOREIGN KEY (referring_school_id) REFERENCES schoolpay.schools(id);


--
-- Name: school_bank_accounts school_bank_accounts_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.school_bank_accounts
    ADD CONSTRAINT school_bank_accounts_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: school_config school_config_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.school_config
    ADD CONSTRAINT school_config_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: schools schools_referred_by_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.schools
    ADD CONSTRAINT schools_referred_by_fkey FOREIGN KEY (referred_by) REFERENCES schoolpay.schools(id);


--
-- Name: schools schools_referred_by_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.schools
    ADD CONSTRAINT schools_referred_by_school_id_fkey FOREIGN KEY (referred_by_school_id) REFERENCES schoolpay.schools(id);


--
-- Name: student_enrollments student_enrollments_class_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.student_enrollments
    ADD CONSTRAINT student_enrollments_class_id_fkey FOREIGN KEY (class_id) REFERENCES schoolpay.classes(id);


--
-- Name: student_enrollments student_enrollments_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.student_enrollments
    ADD CONSTRAINT student_enrollments_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: student_enrollments student_enrollments_session_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.student_enrollments
    ADD CONSTRAINT student_enrollments_session_id_fkey FOREIGN KEY (session_id) REFERENCES schoolpay.academic_sessions(id) ON DELETE CASCADE;


--
-- Name: student_enrollments student_enrollments_student_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.student_enrollments
    ADD CONSTRAINT student_enrollments_student_id_fkey FOREIGN KEY (student_id) REFERENCES schoolpay.students(id) ON DELETE CASCADE;


--
-- Name: students students_created_by_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.students
    ADD CONSTRAINT students_created_by_fkey FOREIGN KEY (created_by) REFERENCES schoolpay.users(id);


--
-- Name: students students_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.students
    ADD CONSTRAINT students_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: terms terms_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.terms
    ADD CONSTRAINT terms_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: terms terms_session_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.terms
    ADD CONSTRAINT terms_session_id_fkey FOREIGN KEY (session_id) REFERENCES schoolpay.academic_sessions(id) ON DELETE CASCADE;


--
-- Name: users users_created_by_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.users
    ADD CONSTRAINT users_created_by_fkey FOREIGN KEY (created_by) REFERENCES schoolpay.users(id);


--
-- Name: users users_school_id_fkey; Type: FK CONSTRAINT; Schema: schoolpay; Owner: -
--

ALTER TABLE ONLY schoolpay.users
    ADD CONSTRAINT users_school_id_fkey FOREIGN KEY (school_id) REFERENCES schoolpay.schools(id) ON DELETE CASCADE;


--
-- Name: academic_sessions; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.academic_sessions ENABLE ROW LEVEL SECURITY;

--
-- Name: activity_logs; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.activity_logs ENABLE ROW LEVEL SECURITY;

--
-- Name: activity_logs activity_logs_insert; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY activity_logs_insert ON schoolpay.activity_logs FOR INSERT WITH CHECK ((school_id = schoolpay.auth_school_id()));


--
-- Name: activity_logs activity_logs_school_read; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY activity_logs_school_read ON schoolpay.activity_logs FOR SELECT USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: classes; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.classes ENABLE ROW LEVEL SECURITY;

--
-- Name: classes classes_insert_by_admin; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY classes_insert_by_admin ON schoolpay.classes FOR INSERT WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text)));


--
-- Name: classes classes_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY classes_school_isolation ON schoolpay.classes USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: student_enrollments enrollments_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY enrollments_school_isolation ON schoolpay.student_enrollments USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: student_enrollments enrollments_write_by_admin; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY enrollments_write_by_admin ON schoolpay.student_enrollments FOR INSERT WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = ANY (ARRAY['school_admin'::text, 'bursar'::text]))));


--
-- Name: fee_line_items fee_items_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY fee_items_school_isolation ON schoolpay.fee_line_items USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: fee_line_items fee_items_write_by_admin; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY fee_items_write_by_admin ON schoolpay.fee_line_items FOR INSERT WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text)));


--
-- Name: fee_line_items; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.fee_line_items ENABLE ROW LEVEL SECURITY;

--
-- Name: fee_structures; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.fee_structures ENABLE ROW LEVEL SECURITY;

--
-- Name: fee_structures fee_structures_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY fee_structures_school_isolation ON schoolpay.fee_structures USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: fee_structures fee_structures_write_by_admin; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY fee_structures_write_by_admin ON schoolpay.fee_structures FOR INSERT WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text)));


--
-- Name: invoice_line_items invoice_items_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY invoice_items_school_isolation ON schoolpay.invoice_line_items USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: invoice_line_items; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.invoice_line_items ENABLE ROW LEVEL SECURITY;

--
-- Name: invoices; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.invoices ENABLE ROW LEVEL SECURITY;

--
-- Name: invoices invoices_insert_by_admin; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY invoices_insert_by_admin ON schoolpay.invoices FOR INSERT WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text)));


--
-- Name: invoices invoices_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY invoices_school_isolation ON schoolpay.invoices USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: notification_logs notif_logs_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY notif_logs_school_isolation ON schoolpay.notification_logs USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: notification_logs; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.notification_logs ENABLE ROW LEVEL SECURITY;

--
-- Name: onboarding_fees; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.onboarding_fees ENABLE ROW LEVEL SECURITY;

--
-- Name: onboarding_fees onboarding_fees_read_own; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY onboarding_fees_read_own ON schoolpay.onboarding_fees FOR SELECT USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: payments; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.payments ENABLE ROW LEVEL SECURITY;

--
-- Name: payments payments_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY payments_school_isolation ON schoolpay.payments USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: payments payments_void_by_admin; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY payments_void_by_admin ON schoolpay.payments FOR UPDATE USING (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text)));


--
-- Name: payments payments_write_by_admin_bursar; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY payments_write_by_admin_bursar ON schoolpay.payments FOR INSERT WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = ANY (ARRAY['school_admin'::text, 'bursar'::text]))));


--
-- Name: platform_subscriptions; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.platform_subscriptions ENABLE ROW LEVEL SECURITY;

--
-- Name: referrals; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.referrals ENABLE ROW LEVEL SECURITY;

--
-- Name: referrals referrals_read_own; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY referrals_read_own ON schoolpay.referrals FOR SELECT USING (((referring_school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: school_bank_accounts school_admin_manage_bank_account; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY school_admin_manage_bank_account ON schoolpay.school_bank_accounts USING (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text))) WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text)));


--
-- Name: school_config school_admin_manage_config; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY school_admin_manage_config ON schoolpay.school_config USING (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text))) WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text)));


--
-- Name: school_bank_accounts; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.school_bank_accounts ENABLE ROW LEVEL SECURITY;

--
-- Name: school_config; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.school_config ENABLE ROW LEVEL SECURITY;

--
-- Name: school_bank_accounts school_staff_read_bank_account; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY school_staff_read_bank_account ON schoolpay.school_bank_accounts FOR SELECT USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: school_config school_staff_read_config; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY school_staff_read_config ON schoolpay.school_config FOR SELECT USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: schools; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.schools ENABLE ROW LEVEL SECURITY;

--
-- Name: schools schools_read_own; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY schools_read_own ON schoolpay.schools FOR SELECT USING (((id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: schools schools_update_by_admin; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY schools_update_by_admin ON schoolpay.schools FOR UPDATE USING (((id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text))) WITH CHECK ((id = schoolpay.auth_school_id()));


--
-- Name: academic_sessions service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.academic_sessions TO service_role USING (true) WITH CHECK (true);


--
-- Name: activity_logs service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.activity_logs TO service_role USING (true) WITH CHECK (true);


--
-- Name: classes service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.classes TO service_role USING (true) WITH CHECK (true);


--
-- Name: fee_line_items service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.fee_line_items TO service_role USING (true) WITH CHECK (true);


--
-- Name: fee_structures service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.fee_structures TO service_role USING (true) WITH CHECK (true);


--
-- Name: invoice_line_items service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.invoice_line_items TO service_role USING (true) WITH CHECK (true);


--
-- Name: invoices service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.invoices TO service_role USING (true) WITH CHECK (true);


--
-- Name: notification_logs service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.notification_logs TO service_role USING (true) WITH CHECK (true);


--
-- Name: onboarding_fees service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.onboarding_fees TO service_role USING (true) WITH CHECK (true);


--
-- Name: payments service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.payments TO service_role USING (true) WITH CHECK (true);


--
-- Name: platform_subscriptions service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.platform_subscriptions TO service_role USING (true) WITH CHECK (true);


--
-- Name: referrals service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.referrals TO service_role USING (true) WITH CHECK (true);


--
-- Name: schools service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.schools TO service_role USING (true) WITH CHECK (true);


--
-- Name: student_enrollments service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.student_enrollments TO service_role USING (true) WITH CHECK (true);


--
-- Name: students service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.students TO service_role USING (true) WITH CHECK (true);


--
-- Name: terms service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.terms TO service_role USING (true) WITH CHECK (true);


--
-- Name: users service_role_bypass; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY service_role_bypass ON schoolpay.users TO service_role USING (true) WITH CHECK (true);


--
-- Name: academic_sessions sessions_insert_by_admin; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY sessions_insert_by_admin ON schoolpay.academic_sessions FOR INSERT WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text)));


--
-- Name: academic_sessions sessions_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY sessions_school_isolation ON schoolpay.academic_sessions USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: student_enrollments; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.student_enrollments ENABLE ROW LEVEL SECURITY;

--
-- Name: students; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.students ENABLE ROW LEVEL SECURITY;

--
-- Name: students students_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY students_school_isolation ON schoolpay.students USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: students students_write_by_admin_bursar; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY students_write_by_admin_bursar ON schoolpay.students FOR INSERT WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = ANY (ARRAY['school_admin'::text, 'bursar'::text]))));


--
-- Name: platform_subscriptions subscriptions_read_own; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY subscriptions_read_own ON schoolpay.platform_subscriptions FOR SELECT USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: terms; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.terms ENABLE ROW LEVEL SECURITY;

--
-- Name: terms terms_insert_by_admin; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY terms_insert_by_admin ON schoolpay.terms FOR INSERT WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text)));


--
-- Name: terms terms_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY terms_school_isolation ON schoolpay.terms USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- Name: users; Type: ROW SECURITY; Schema: schoolpay; Owner: -
--

ALTER TABLE schoolpay.users ENABLE ROW LEVEL SECURITY;

--
-- Name: users users_insert_by_admin; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY users_insert_by_admin ON schoolpay.users FOR INSERT WITH CHECK (((school_id = schoolpay.auth_school_id()) AND (schoolpay.auth_user_role() = 'school_admin'::text)));


--
-- Name: users users_school_isolation; Type: POLICY; Schema: schoolpay; Owner: -
--

CREATE POLICY users_school_isolation ON schoolpay.users USING (((school_id = schoolpay.auth_school_id()) OR schoolpay.is_platform_admin()));


--
-- PostgreSQL database dump complete
--

\unrestrict Qb7X629Gbu2MCAF19p6h8Jch8qTxsjHXtM3An90rDybU7gbvkM29aePQO5gh7Rz
