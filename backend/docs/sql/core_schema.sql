-- =====================================================================================
-- Alfa Future · основная БД (core): пользователи, компании, заявки и кредитный конвейер
-- PostgreSQL 17, кодировка UTF8.
--
-- Источник правды — миграции бэкенда (migrations/core). Бэкенд создаёт эту схему сам:
--     python -m app.cli.db_setup
-- Этот файл снят с базы после миграций (pg_dump --schema-only, docs/DATABASE.md, раздел 9),
-- поэтому совпадает с ними. Он нужен, если базу готовят вручную: создаёт ту же схему и
-- отмечает миграцию применённой (alembic_version_core в конце) — бэкенд после него ничего
-- пересоздавать не будет. Запускать на ПУСТОЙ базе, один раз.
--
-- Соглашения:
--   * id — UUID v4, генерирует тот, кто вставляет строку (бэкенд; Data — gen_random_uuid());
--     журналы и очереди — BIGSERIAL, чтобы читать строго по порядку;
--   * перечисления — VARCHAR(32) + CHECK (проще расширять, чем тип ENUM);
--   * деньги — BIGINT в целых рублях; проценты — DOUBLE PRECISION;
--   * дата-время — TIMESTAMPTZ в UTC;
--   * audit_log только дополняется: UPDATE, DELETE и TRUNCATE отклоняет триггер.
-- =====================================================================================

BEGIN;

CREATE FUNCTION public.audit_log_append_only() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    RAISE EXCEPTION 'audit_log только дополняется: % запрещён', TG_OP;
END;
$$;

CREATE TABLE public.alembic_version_core (
    version_num character varying(32) NOT NULL
);

CREATE TABLE public.application_events (
    id bigint NOT NULL,
    application_id uuid NOT NULL,
    action character varying(32) NOT NULL,
    from_status character varying(32),
    to_status character varying(32) NOT NULL,
    actor character varying(32) NOT NULL,
    actor_user_id uuid,
    actor_role character varying(32),
    reason_code character varying(64),
    comment text,
    payload jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT application_events_action_valid_check CHECK (((action)::text = ANY ((ARRAY['create'::character varying, 'submit'::character varying, 'start_validation'::character varying, 'request_info'::character varying, 'resubmit'::character varying, 'pass_validation'::character varying, 'wait_for_sources'::character varying, 'retry_enrichment'::character varying, 'complete_enrichment'::character varying, 'complete_scoring'::character varying, 'escalate'::character varying, 'approve'::character varying, 'approve_with_changes'::character varying, 'reject'::character varying, 'accept_offer'::character varying, 'prepare_documents'::character varying, 'sign'::character varying, 'disburse'::character varying, 'cancel'::character varying, 'expire'::character varying])::text[]))),
    CONSTRAINT application_events_actor_valid_check CHECK (((actor)::text = ANY ((ARRAY['client'::character varying, 'bank'::character varying, 'system'::character varying])::text[]))),
    CONSTRAINT application_events_from_status_valid_check CHECK (((from_status)::text = ANY ((ARRAY['draft'::character varying, 'submitted'::character varying, 'validation'::character varying, 'needs_info'::character varying, 'enrichment'::character varying, 'waiting_external'::character varying, 'scoring'::character varying, 'decision'::character varying, 'manual_review'::character varying, 'pre_approved'::character varying, 'pre_approved_with_changes'::character varying, 'rejected'::character varying, 'offer_accepted'::character varying, 'documents_ready'::character varying, 'signed'::character varying, 'disbursed'::character varying, 'cancelled'::character varying, 'expired'::character varying])::text[]))),
    CONSTRAINT application_events_to_status_valid_check CHECK (((to_status)::text = ANY ((ARRAY['draft'::character varying, 'submitted'::character varying, 'validation'::character varying, 'needs_info'::character varying, 'enrichment'::character varying, 'waiting_external'::character varying, 'scoring'::character varying, 'decision'::character varying, 'manual_review'::character varying, 'pre_approved'::character varying, 'pre_approved_with_changes'::character varying, 'rejected'::character varying, 'offer_accepted'::character varying, 'documents_ready'::character varying, 'signed'::character varying, 'disbursed'::character varying, 'cancelled'::character varying, 'expired'::character varying])::text[])))
);

CREATE SEQUENCE public.application_events_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.application_events_id_seq OWNED BY public.application_events.id;

CREATE TABLE public.applications (
    id uuid NOT NULL,
    number character varying(32) NOT NULL,
    company_id uuid NOT NULL,
    created_by_id uuid,
    submitted_by_id uuid,
    assignee_id uuid,
    status character varying(32) DEFAULT 'draft'::character varying NOT NULL,
    status_changed_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone,
    product_id uuid,
    product_slug character varying(64),
    amount bigint,
    term_months integer,
    purpose character varying(32),
    purpose_details text,
    has_collateral boolean DEFAULT false NOT NULL,
    details jsonb,
    company_snapshot jsonb,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT applications_amount_positive_check CHECK ((amount > 0)),
    CONSTRAINT applications_purpose_valid_check CHECK (((purpose)::text = ANY ((ARRAY['cash_gap'::character varying, 'working_capital'::character varying, 'equipment'::character varying, 'real_estate'::character varying, 'expansion'::character varying, 'tender'::character varying, 'refinancing'::character varying, 'other'::character varying])::text[]))),
    CONSTRAINT applications_status_valid_check CHECK (((status)::text = ANY ((ARRAY['draft'::character varying, 'submitted'::character varying, 'validation'::character varying, 'needs_info'::character varying, 'enrichment'::character varying, 'waiting_external'::character varying, 'scoring'::character varying, 'decision'::character varying, 'manual_review'::character varying, 'pre_approved'::character varying, 'pre_approved_with_changes'::character varying, 'rejected'::character varying, 'offer_accepted'::character varying, 'documents_ready'::character varying, 'signed'::character varying, 'disbursed'::character varying, 'cancelled'::character varying, 'expired'::character varying])::text[]))),
    CONSTRAINT applications_term_range_check CHECK (((term_months >= 1) AND (term_months <= 360))),
    CONSTRAINT applications_version_positive_check CHECK ((version >= 1))
);

CREATE TABLE public.audit_log (
    id bigint NOT NULL,
    occurred_at timestamp with time zone DEFAULT now() NOT NULL,
    actor character varying(32) NOT NULL,
    actor_user_id uuid,
    actor_role character varying(32),
    action character varying(64) NOT NULL,
    entity_type character varying(32) NOT NULL,
    entity_id character varying(64) NOT NULL,
    reason text,
    data jsonb,
    request_id character varying(64),
    prev_hash character varying(64) NOT NULL,
    hash character varying(64) NOT NULL,
    CONSTRAINT audit_log_actor_valid_check CHECK (((actor)::text = ANY ((ARRAY['client'::character varying, 'bank'::character varying, 'system'::character varying])::text[])))
);

CREATE SEQUENCE public.audit_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.audit_log_id_seq OWNED BY public.audit_log.id;

CREATE TABLE public.companies (
    id uuid NOT NULL,
    legal_form character varying(32) NOT NULL,
    name character varying(255) NOT NULL,
    activity character varying(255) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    inn character varying(12),
    ogrn character varying(15),
    registration_date date,
    okved character varying(16),
    employees_count integer,
    existing_debt bigint,
    monthly_debt_payment bigint,
    declared_annual_revenue bigint,
    CONSTRAINT companies_activity_not_empty_check CHECK ((TRIM(BOTH FROM activity) <> ''::text)),
    CONSTRAINT companies_amounts_not_negative_check CHECK (((employees_count >= 0) AND (existing_debt >= 0) AND (monthly_debt_payment >= 0))),
    CONSTRAINT companies_declared_revenue_not_negative_check CHECK ((declared_annual_revenue >= 0)),
    CONSTRAINT companies_inn_length_check CHECK (((inn IS NULL) OR (((legal_form)::text = 'ooo'::text) AND (length((inn)::text) = 10)) OR (((legal_form)::text = 'ip'::text) AND (length((inn)::text) = 12)))),
    CONSTRAINT companies_legal_form_valid_check CHECK (((legal_form)::text = ANY ((ARRAY['ip'::character varying, 'ooo'::character varying])::text[]))),
    CONSTRAINT companies_name_not_empty_check CHECK ((TRIM(BOTH FROM name) <> ''::text)),
    CONSTRAINT companies_ogrn_length_check CHECK (((ogrn IS NULL) OR (((legal_form)::text = 'ooo'::text) AND (length((ogrn)::text) = 13)) OR (((legal_form)::text = 'ip'::text) AND (length((ogrn)::text) = 15)))),
    CONSTRAINT companies_registry_digits_check CHECK ((((inn)::text ~ '^[0-9]+$'::text) AND ((ogrn)::text ~ '^[0-9]+$'::text)))
);

CREATE TABLE public.company_finances (
    company_id uuid NOT NULL,
    month date NOT NULL,
    revenue bigint NOT NULL,
    profit bigint NOT NULL,
    pmkm double precision,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT company_finances_month_first_day_check CHECK ((EXTRACT(day FROM month) = (1)::numeric)),
    CONSTRAINT company_finances_revenue_not_negative_check CHECK ((revenue >= 0))
);

CREATE TABLE public.company_members (
    company_id uuid NOT NULL,
    user_id uuid NOT NULL,
    role character varying(32) NOT NULL,
    can_submit boolean DEFAULT false NOT NULL,
    "position" character varying(255),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT company_members_owner_can_submit_check CHECK ((((role)::text <> 'owner'::text) OR can_submit)),
    CONSTRAINT company_members_role_valid_check CHECK (((role)::text = ANY ((ARRAY['owner'::character varying, 'accountant'::character varying, 'employee'::character varying])::text[])))
);

CREATE TABLE public.consultation_messages (
    id uuid NOT NULL,
    consultation_id uuid NOT NULL,
    role character varying(32) NOT NULL,
    content text NOT NULL,
    strategy character varying(32),
    agent character varying(32),
    latency_ms integer,
    payload jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT consultation_messages_latency_not_negative_check CHECK ((latency_ms >= 0)),
    CONSTRAINT consultation_messages_role_valid_check CHECK (((role)::text = ANY ((ARRAY['user'::character varying, 'assistant'::character varying])::text[]))),
    CONSTRAINT consultation_messages_strategy_valid_check CHECK (((strategy)::text = ANY ((ARRAY['profitability'::character varying, 'growth'::character varying, 'balance'::character varying])::text[])))
);

CREATE TABLE public.consultations (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    company_id uuid,
    title character varying(255) NOT NULL,
    strategy character varying(32),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT consultations_strategy_valid_check CHECK (((strategy)::text = ANY ((ARRAY['profitability'::character varying, 'growth'::character varying, 'balance'::character varying])::text[])))
);

CREATE TABLE public.credit_decisions (
    id uuid NOT NULL,
    application_id uuid NOT NULL,
    scoring_result_id uuid,
    origin character varying(32) NOT NULL,
    outcome character varying(32) NOT NULL,
    policy_version character varying(32),
    policy_hash character varying(64),
    decided_by_id uuid,
    requested_product_slug character varying(64),
    requested_amount bigint,
    requested_term_months integer,
    offer_product_id uuid,
    offer_product_slug character varying(64),
    offer_amount bigint,
    offer_term_months integer,
    offer_rate double precision,
    offer_monthly_payment bigint,
    offer_valid_until timestamp with time zone,
    reasons jsonb NOT NULL,
    hints jsonb,
    comment text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    explanation text,
    explained_at timestamp with time zone,
    CONSTRAINT credit_decisions_offer_complete_check CHECK ((((outcome)::text <> ALL ((ARRAY['approved'::character varying, 'approved_with_changes'::character varying])::text[])) OR ((offer_amount IS NOT NULL) AND (offer_term_months IS NOT NULL) AND (offer_rate IS NOT NULL)))),
    CONSTRAINT credit_decisions_offer_money_valid_check CHECK (((offer_rate >= (0)::double precision) AND (offer_monthly_payment >= 0))),
    CONSTRAINT credit_decisions_offer_range_check CHECK (((offer_amount > 0) AND ((offer_term_months >= 1) AND (offer_term_months <= 360)))),
    CONSTRAINT credit_decisions_origin_valid_check CHECK (((origin)::text = ANY ((ARRAY['auto'::character varying, 'manual'::character varying])::text[]))),
    CONSTRAINT credit_decisions_outcome_valid_check CHECK (((outcome)::text = ANY ((ARRAY['approved'::character varying, 'approved_with_changes'::character varying, 'manual_review'::character varying, 'needs_info'::character varying, 'rejected'::character varying])::text[])))
);

CREATE TABLE public.documents (
    id uuid NOT NULL,
    application_id uuid NOT NULL,
    kind character varying(32) NOT NULL,
    origin character varying(32) NOT NULL,
    title character varying(255) NOT NULL,
    file_name character varying(255) NOT NULL,
    content_type character varying(100) NOT NULL,
    size_bytes integer NOT NULL,
    sha256 character varying(64) NOT NULL,
    content bytea NOT NULL,
    uploaded_by_id uuid,
    signed_at timestamp with time zone,
    signed_by_id uuid,
    signature character varying(64),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT documents_kind_valid_check CHECK (((kind)::text = ANY ((ARRAY['financial_statement'::character varying, 'bank_statement'::character varying, 'collateral'::character varying, 'other'::character varying, 'loan_agreement'::character varying, 'payment_schedule'::character varying])::text[]))),
    CONSTRAINT documents_origin_valid_check CHECK (((origin)::text = ANY ((ARRAY['client'::character varying, 'bank'::character varying])::text[]))),
    CONSTRAINT documents_signed_has_signature_check CHECK (((signed_at IS NULL) OR (signature IS NOT NULL))),
    CONSTRAINT documents_size_range_check CHECK (((size_bytes >= 0) AND (size_bytes <= 5242880)))
);

CREATE TABLE public.enrichment_results (
    id uuid NOT NULL,
    application_id uuid NOT NULL,
    source character varying(32) NOT NULL,
    status character varying(32) NOT NULL,
    attempts smallint NOT NULL,
    latency_ms integer,
    data jsonb,
    error character varying(255),
    fetched_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT enrichment_results_counters_valid_check CHECK (((attempts >= 1) AND (latency_ms >= 0))),
    CONSTRAINT enrichment_results_source_valid_check CHECK (((source)::text = ANY ((ARRAY['registry'::character varying, 'transparent_business'::character varying, 'credit_bureau'::character varying])::text[]))),
    CONSTRAINT enrichment_results_status_valid_check CHECK (((status)::text = ANY ((ARRAY['ok'::character varying, 'not_found'::character varying, 'unavailable'::character varying, 'invalid_response'::character varying])::text[])))
);

CREATE TABLE public.idempotency_keys (
    user_id uuid NOT NULL,
    key character varying(128) NOT NULL,
    request_hash character varying(64) NOT NULL,
    status_code smallint,
    response_body jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    response_headers jsonb
);

CREATE TABLE public.notifications (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    application_id uuid,
    kind character varying(32) NOT NULL,
    title character varying(255) NOT NULL,
    body text NOT NULL,
    read_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT notifications_kind_valid_check CHECK (((kind)::text = ANY ((ARRAY['status_changed'::character varying, 'action_required'::character varying, 'review_queue'::character varying])::text[])))
);

CREATE TABLE public.processing_jobs (
    id bigint NOT NULL,
    application_id uuid NOT NULL,
    kind character varying(32) DEFAULT 'process'::character varying NOT NULL,
    status character varying(32) DEFAULT 'pending'::character varying NOT NULL,
    attempts smallint DEFAULT 0 NOT NULL,
    run_after timestamp with time zone DEFAULT now() NOT NULL,
    locked_until timestamp with time zone,
    last_error text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT processing_jobs_attempts_not_negative_check CHECK ((attempts >= 0)),
    CONSTRAINT processing_jobs_kind_valid_check CHECK (((kind)::text = 'process'::text)),
    CONSTRAINT processing_jobs_status_valid_check CHECK (((status)::text = ANY ((ARRAY['pending'::character varying, 'running'::character varying, 'done'::character varying, 'failed'::character varying])::text[])))
);

CREATE SEQUENCE public.processing_jobs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.processing_jobs_id_seq OWNED BY public.processing_jobs.id;

CREATE TABLE public.recommendation_items (
    run_id uuid NOT NULL,
    rank smallint NOT NULL,
    product_id uuid NOT NULL,
    product_slug character varying(64) NOT NULL,
    score double precision NOT NULL,
    approval_probability double precision NOT NULL,
    estimated_rate double precision NOT NULL,
    monthly_payment bigint NOT NULL,
    CONSTRAINT recommendation_items_probability_range_check CHECK (((approval_probability >= (0)::double precision) AND (approval_probability <= (1)::double precision))),
    CONSTRAINT recommendation_items_rank_positive_check CHECK ((rank >= 1))
);

CREATE TABLE public.recommendation_runs (
    id uuid NOT NULL,
    message_id uuid NOT NULL,
    amount bigint NOT NULL,
    term_months integer NOT NULL,
    purpose character varying(32) NOT NULL,
    has_collateral boolean NOT NULL,
    scorer character varying(32) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT recommendation_runs_amount_positive_check CHECK ((amount > 0)),
    CONSTRAINT recommendation_runs_purpose_valid_check CHECK (((purpose)::text = ANY ((ARRAY['cash_gap'::character varying, 'working_capital'::character varying, 'equipment'::character varying, 'real_estate'::character varying, 'expansion'::character varying, 'tender'::character varying, 'refinancing'::character varying, 'other'::character varying])::text[]))),
    CONSTRAINT recommendation_runs_term_range_check CHECK (((term_months >= 1) AND (term_months <= 360)))
);

CREATE TABLE public.scoring_results (
    id uuid NOT NULL,
    application_id uuid NOT NULL,
    ruleset_version character varying(32) NOT NULL,
    ruleset_hash character varying(64) NOT NULL,
    score smallint NOT NULL,
    risk_grade character varying(32) NOT NULL,
    factors jsonb NOT NULL,
    is_partial boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT scoring_results_risk_grade_valid_check CHECK (((risk_grade)::text = ANY ((ARRAY['A'::character varying, 'B'::character varying, 'C'::character varying, 'D'::character varying, 'E'::character varying])::text[]))),
    CONSTRAINT scoring_results_score_range_check CHECK (((score >= 0) AND (score <= 1000)))
);

CREATE TABLE public.users (
    id uuid NOT NULL,
    email character varying(255) NOT NULL,
    password_hash character varying(255) NOT NULL,
    full_name character varying(255) NOT NULL,
    phone character varying(32),
    is_active boolean DEFAULT true NOT NULL,
    last_login_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    role character varying(32) DEFAULT 'client'::character varying NOT NULL,
    CONSTRAINT users_email_lowercase_check CHECK (((email)::text = lower((email)::text))),
    CONSTRAINT users_role_valid_check CHECK (((role)::text = ANY ((ARRAY['client'::character varying, 'manager'::character varying, 'analyst'::character varying])::text[])))
);

ALTER TABLE ONLY public.application_events ALTER COLUMN id SET DEFAULT nextval('public.application_events_id_seq'::regclass);

ALTER TABLE ONLY public.audit_log ALTER COLUMN id SET DEFAULT nextval('public.audit_log_id_seq'::regclass);

ALTER TABLE ONLY public.processing_jobs ALTER COLUMN id SET DEFAULT nextval('public.processing_jobs_id_seq'::regclass);

ALTER TABLE ONLY public.alembic_version_core
    ADD CONSTRAINT alembic_version_core_pkc PRIMARY KEY (version_num);

ALTER TABLE ONLY public.application_events
    ADD CONSTRAINT application_events_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_number_key UNIQUE (number);

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.audit_log
    ADD CONSTRAINT audit_log_hash_key UNIQUE (hash);

ALTER TABLE ONLY public.audit_log
    ADD CONSTRAINT audit_log_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.companies
    ADD CONSTRAINT companies_inn_key UNIQUE (inn);

ALTER TABLE ONLY public.companies
    ADD CONSTRAINT companies_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.company_finances
    ADD CONSTRAINT company_finances_pkey PRIMARY KEY (company_id, month);

ALTER TABLE ONLY public.company_members
    ADD CONSTRAINT company_members_pkey PRIMARY KEY (company_id, user_id);

ALTER TABLE ONLY public.consultation_messages
    ADD CONSTRAINT consultation_messages_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.consultations
    ADD CONSTRAINT consultations_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.credit_decisions
    ADD CONSTRAINT credit_decisions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT documents_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.enrichment_results
    ADD CONSTRAINT enrichment_results_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.idempotency_keys
    ADD CONSTRAINT idempotency_keys_pkey PRIMARY KEY (user_id, key);

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.processing_jobs
    ADD CONSTRAINT processing_jobs_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.recommendation_items
    ADD CONSTRAINT recommendation_items_pkey PRIMARY KEY (run_id, rank);

ALTER TABLE ONLY public.recommendation_runs
    ADD CONSTRAINT recommendation_runs_message_id_key UNIQUE (message_id);

ALTER TABLE ONLY public.recommendation_runs
    ADD CONSTRAINT recommendation_runs_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.scoring_results
    ADD CONSTRAINT scoring_results_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_email_key UNIQUE (email);

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);

CREATE INDEX application_events_application_id_id_idx ON public.application_events USING btree (application_id, id);

CREATE INDEX applications_assignee_id_idx ON public.applications USING btree (assignee_id);

CREATE INDEX applications_company_id_created_at_idx ON public.applications USING btree (company_id, created_at);

CREATE INDEX applications_expires_at_idx ON public.applications USING btree (expires_at);

CREATE INDEX applications_status_status_changed_at_idx ON public.applications USING btree (status, status_changed_at);

CREATE INDEX audit_log_entity_type_entity_id_id_idx ON public.audit_log USING btree (entity_type, entity_id, id);

CREATE INDEX audit_log_occurred_at_brin_idx ON public.audit_log USING brin (occurred_at);

CREATE INDEX company_finances_month_idx ON public.company_finances USING btree (month);

CREATE INDEX company_members_user_id_idx ON public.company_members USING btree (user_id);

CREATE INDEX consultation_messages_consultation_id_created_at_idx ON public.consultation_messages USING btree (consultation_id, created_at);

CREATE INDEX consultation_messages_created_at_brin_idx ON public.consultation_messages USING brin (created_at);

CREATE INDEX consultations_company_id_idx ON public.consultations USING btree (company_id);

CREATE INDEX consultations_created_at_idx ON public.consultations USING btree (created_at);

CREATE INDEX consultations_user_id_created_at_idx ON public.consultations USING btree (user_id, created_at);

CREATE INDEX credit_decisions_application_id_created_at_idx ON public.credit_decisions USING btree (application_id, created_at);

CREATE INDEX documents_application_id_created_at_idx ON public.documents USING btree (application_id, created_at);

CREATE INDEX enrichment_results_application_id_source_fetched_at_idx ON public.enrichment_results USING btree (application_id, source, fetched_at);

CREATE INDEX idempotency_keys_expires_at_idx ON public.idempotency_keys USING btree (expires_at);

CREATE INDEX notifications_user_id_created_at_idx ON public.notifications USING btree (user_id, created_at);

CREATE INDEX notifications_user_id_read_at_idx ON public.notifications USING btree (user_id, read_at);

CREATE UNIQUE INDEX processing_jobs_one_active_idx ON public.processing_jobs USING btree (application_id) WHERE ((status)::text = ANY ((ARRAY['pending'::character varying, 'running'::character varying])::text[]));

CREATE INDEX processing_jobs_status_run_after_idx ON public.processing_jobs USING btree (status, run_after);

CREATE INDEX recommendation_items_product_id_idx ON public.recommendation_items USING btree (product_id);

CREATE INDEX recommendation_runs_purpose_created_at_idx ON public.recommendation_runs USING btree (purpose, created_at);

CREATE INDEX scoring_results_application_id_created_at_idx ON public.scoring_results USING btree (application_id, created_at);

CREATE INDEX users_created_at_idx ON public.users USING btree (created_at);

CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON public.audit_log FOR EACH STATEMENT EXECUTE FUNCTION public.audit_log_append_only();

CREATE TRIGGER audit_log_no_update_delete BEFORE DELETE OR UPDATE ON public.audit_log FOR EACH ROW EXECUTE FUNCTION public.audit_log_append_only();

ALTER TABLE ONLY public.application_events
    ADD CONSTRAINT application_events_actor_user_id_fkey FOREIGN KEY (actor_user_id) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.application_events
    ADD CONSTRAINT application_events_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_assignee_id_fkey FOREIGN KEY (assignee_id) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id) ON DELETE RESTRICT;

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_created_by_id_fkey FOREIGN KEY (created_by_id) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_submitted_by_id_fkey FOREIGN KEY (submitted_by_id) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.company_finances
    ADD CONSTRAINT company_finances_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.company_members
    ADD CONSTRAINT company_members_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.company_members
    ADD CONSTRAINT company_members_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.consultation_messages
    ADD CONSTRAINT consultation_messages_consultation_id_fkey FOREIGN KEY (consultation_id) REFERENCES public.consultations(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.consultations
    ADD CONSTRAINT consultations_company_id_user_id_fkey FOREIGN KEY (company_id, user_id) REFERENCES public.company_members(company_id, user_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.consultations
    ADD CONSTRAINT consultations_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.credit_decisions
    ADD CONSTRAINT credit_decisions_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.credit_decisions
    ADD CONSTRAINT credit_decisions_decided_by_id_fkey FOREIGN KEY (decided_by_id) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.credit_decisions
    ADD CONSTRAINT credit_decisions_scoring_result_id_fkey FOREIGN KEY (scoring_result_id) REFERENCES public.scoring_results(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT documents_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT documents_signed_by_id_fkey FOREIGN KEY (signed_by_id) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT documents_uploaded_by_id_fkey FOREIGN KEY (uploaded_by_id) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.enrichment_results
    ADD CONSTRAINT enrichment_results_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.processing_jobs
    ADD CONSTRAINT processing_jobs_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.recommendation_items
    ADD CONSTRAINT recommendation_items_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.recommendation_runs(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.recommendation_runs
    ADD CONSTRAINT recommendation_runs_message_id_fkey FOREIGN KEY (message_id) REFERENCES public.consultation_messages(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.scoring_results
    ADD CONSTRAINT scoring_results_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id) ON DELETE CASCADE;

-- Миграции, которым соответствует схема
INSERT INTO public.alembic_version_core (version_num) VALUES ('a7b8c9d0e1f2');

COMMIT;
