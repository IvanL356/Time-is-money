-- =====================================================================================
-- Alfa Future · основная БД (core): гостевые сессии, компании, показатели, консультации
-- PostgreSQL 15+, кодировка UTF8.
--
-- Источник правды — миграции бэкенда (migrations/core). Бэкенд создаёт эту схему сам:
--     python -m app.cli.db_setup
-- Этот скрипт нужен, если базу готовят вручную: он создаёт ту же схему и отмечает
-- миграцию как применённую (таблица alembic_version_core в конце), поэтому бэкенд
-- после него ничего пересоздавать не будет. Запускать на ПУСТОЙ базе, один раз.
--
-- Соглашения:
--   * id — UUID v4, генерирует тот, кто вставляет строку (бэкенд; Data — gen_random_uuid());
--   * перечисления — VARCHAR(32) + CHECK (проще расширять, чем тип ENUM);
--   * деньги — BIGINT в целых рублях; проценты — DOUBLE PRECISION;
--   * дата-время — TIMESTAMPTZ в UTC.
-- =====================================================================================

BEGIN;

-- 1. Гостевые сессии (вход без регистрации) ---------------------------------------
CREATE TABLE guest_sessions (
    id          UUID        NOT NULL,
    token_hash  VARCHAR(64) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ NOT NULL,
    CONSTRAINT guest_sessions_pkey PRIMARY KEY (id),
    CONSTRAINT guest_sessions_token_hash_key UNIQUE (token_hash)
);
CREATE INDEX guest_sessions_expires_at_idx ON guest_sessions (expires_at);

COMMENT ON TABLE guest_sessions IS 'Гостевые сессии браузера: регистрации нет, диалоги принадлежат сессии. Пишет только бэкенд';
COMMENT ON COLUMN guest_sessions.token_hash IS 'SHA-256 случайного токена; сам токен нигде не хранится';
COMMENT ON COLUMN guest_sessions.expires_at IS 'После этого момента токен не принимается (401), фронтенд заводит новую сессию';

-- 2. Компании: общий справочник кабинета (ведёт Data) ---------------------------------
CREATE TABLE companies (
    id                   UUID         NOT NULL,
    slug                 VARCHAR(64)  NOT NULL,
    legal_form           VARCHAR(32)  NOT NULL,
    name                 VARCHAR(255) NOT NULL,
    activity             VARCHAR(255) NOT NULL,
    business_age_months  INTEGER,
    created_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT companies_pkey PRIMARY KEY (id),
    CONSTRAINT companies_slug_key UNIQUE (slug),
    CONSTRAINT companies_legal_form_valid_check CHECK (legal_form IN ('ip', 'ooo')),
    CONSTRAINT companies_name_not_empty_check CHECK (trim(name) <> ''),
    CONSTRAINT companies_activity_not_empty_check CHECK (trim(activity) <> ''),
    CONSTRAINT companies_slug_not_empty_check CHECK (trim(slug) <> ''),
    CONSTRAINT companies_business_age_not_negative_check CHECK (business_age_months >= 0)
);

COMMENT ON TABLE companies IS 'Компании кабинета; владельца нет, API только читает';
COMMENT ON COLUMN companies.slug IS 'Код компании во фронтенде: cafe, build, shop';
COMMENT ON COLUMN companies.legal_form IS 'ip — ИП, ooo — ООО';
COMMENT ON COLUMN companies.name IS 'Название компании или имя ИП (персональные данные у ИП)';
COMMENT ON COLUMN companies.activity IS 'Вид деятельности; учитывается в ИИ-консультации';
COMMENT ON COLUMN companies.business_age_months IS 'Сколько месяцев работает бизнес; NULL — неизвестно';

-- 3. Показатели компании по месяцам (заполняет Data) ----------------------------------
CREATE TABLE company_finances (
    company_id  UUID             NOT NULL,
    month       DATE             NOT NULL,
    revenue     BIGINT           NOT NULL,
    profit      BIGINT           NOT NULL,
    pmkm        DOUBLE PRECISION,
    created_at  TIMESTAMPTZ      NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ      NOT NULL DEFAULT now(),
    CONSTRAINT company_finances_pkey PRIMARY KEY (company_id, month),
    CONSTRAINT company_finances_company_id_fkey FOREIGN KEY (company_id) REFERENCES companies (id) ON DELETE CASCADE,
    CONSTRAINT company_finances_revenue_not_negative_check CHECK (revenue >= 0),
    CONSTRAINT company_finances_month_first_day_check CHECK (EXTRACT(DAY FROM month) = 1)
);
CREATE INDEX company_finances_month_idx ON company_finances (month);

COMMENT ON TABLE company_finances IS 'Итоги компании за месяц: одна строка — один месяц';
COMMENT ON COLUMN company_finances.month IS 'Первое число месяца: 2026-09-01 — сентябрь 2026';
COMMENT ON COLUMN company_finances.profit IS 'Прибыль, ₽; убыток — отрицательное число';
COMMENT ON COLUMN company_finances.pmkm IS 'ПМкМ: (profit - prev_profit) / |prev_profit| * 100, округлено до 0,1; производное поле по требованию аналитика';

-- 4. Консультации -----------------------------------------------------------------------
CREATE TABLE consultations (
    id                UUID         NOT NULL,
    guest_session_id  UUID         NOT NULL,
    company_id        UUID,
    title             VARCHAR(255) NOT NULL,
    strategy          VARCHAR(32),
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT consultations_pkey PRIMARY KEY (id),
    -- изоляция на уровне БД: диалог принадлежит существующей гостевой сессии
    CONSTRAINT consultations_guest_session_id_fkey FOREIGN KEY (guest_session_id)
        REFERENCES guest_sessions (id) ON DELETE CASCADE,
    CONSTRAINT consultations_company_id_fkey FOREIGN KEY (company_id) REFERENCES companies (id) ON DELETE CASCADE,
    CONSTRAINT consultations_strategy_valid_check CHECK (strategy IN ('profitability', 'growth', 'balance'))
);
CREATE INDEX consultations_guest_session_id_created_at_idx ON consultations (guest_session_id, created_at);
CREATE INDEX consultations_company_id_idx ON consultations (company_id);
CREATE INDEX consultations_created_at_idx ON consultations (created_at);

COMMENT ON TABLE consultations IS 'Диалог гостя с ИИ-ассистентом; company_id = NULL — общий вопрос без компании';
COMMENT ON COLUMN consultations.strategy IS 'Текущая выбранная стратегия; история выбора — в consultation_messages.strategy';
COMMENT ON COLUMN consultations.updated_at IS 'Время последнего сообщения';

-- 5. Сообщения консультации (журнал, строки не меняются) ------------------------------
CREATE TABLE consultation_messages (
    id               UUID        NOT NULL,
    consultation_id  UUID        NOT NULL,
    role             VARCHAR(32) NOT NULL,
    content          TEXT        NOT NULL,
    strategy         VARCHAR(32),
    agent            VARCHAR(32),
    latency_ms       INTEGER,
    payload          JSONB,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT consultation_messages_pkey PRIMARY KEY (id),
    CONSTRAINT consultation_messages_consultation_id_fkey FOREIGN KEY (consultation_id)
        REFERENCES consultations (id) ON DELETE CASCADE,
    CONSTRAINT consultation_messages_role_valid_check CHECK (role IN ('user', 'assistant')),
    CONSTRAINT consultation_messages_strategy_valid_check CHECK (strategy IN ('profitability', 'growth', 'balance')),
    CONSTRAINT consultation_messages_latency_not_negative_check CHECK (latency_ms >= 0)
);
CREATE INDEX consultation_messages_consultation_id_created_at_idx ON consultation_messages (consultation_id, created_at);
-- BRIN: журнал растёт по времени, выборки «за период» дешевле, чем по B-tree
CREATE INDEX consultation_messages_created_at_brin_idx ON consultation_messages USING brin (created_at);

COMMENT ON COLUMN consultation_messages.strategy IS 'Заполнено у сообщения-выбора стратегии (кнопка на дашборде)';
COMMENT ON COLUMN consultation_messages.agent IS 'Кто ответил: stub_v0 (заглушка) или ml_model; только у ответов ассистента';
COMMENT ON COLUMN consultation_messages.latency_ms IS 'Время ответа ассистента, мс';
COMMENT ON COLUMN consultation_messages.payload IS 'Данные для интерфейса: извлечённые параметры, карточки подбора';

-- 6. Подбор кредита в консультации: параметры запуска ---------------------------------
CREATE TABLE recommendation_runs (
    id              UUID        NOT NULL,
    message_id      UUID        NOT NULL,
    amount          BIGINT      NOT NULL,
    term_months     INTEGER     NOT NULL,
    purpose         VARCHAR(32) NOT NULL,
    has_collateral  BOOLEAN     NOT NULL,
    scorer          VARCHAR(32) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT recommendation_runs_pkey PRIMARY KEY (id),
    CONSTRAINT recommendation_runs_message_id_fkey FOREIGN KEY (message_id)
        REFERENCES consultation_messages (id) ON DELETE CASCADE,
    CONSTRAINT recommendation_runs_message_id_key UNIQUE (message_id),
    CONSTRAINT recommendation_runs_amount_positive_check CHECK (amount > 0),
    CONSTRAINT recommendation_runs_term_range_check CHECK (term_months BETWEEN 1 AND 360),
    CONSTRAINT recommendation_runs_purpose_valid_check CHECK (purpose IN (
        'cash_gap', 'working_capital', 'equipment', 'real_estate',
        'expansion', 'tender', 'refinancing', 'other'))
);
CREATE INDEX recommendation_runs_purpose_created_at_idx ON recommendation_runs (purpose, created_at);

COMMENT ON TABLE recommendation_runs IS 'Каждый подбор, показанный в консультации: что просил клиент';
COMMENT ON COLUMN recommendation_runs.message_id IS 'Ответ ассистента, к которому приложен подбор';
COMMENT ON COLUMN recommendation_runs.scorer IS 'Чем оценены шансы: rule_based_v0 или ml_model';

-- 7. Подбор кредита в консультации: предложенные продукты -----------------------------
CREATE TABLE recommendation_items (
    run_id                UUID             NOT NULL,
    rank                  SMALLINT         NOT NULL,
    product_id            UUID             NOT NULL,
    product_slug          VARCHAR(64)      NOT NULL,
    score                 DOUBLE PRECISION NOT NULL,
    approval_probability  DOUBLE PRECISION NOT NULL,
    estimated_rate        DOUBLE PRECISION NOT NULL,
    monthly_payment       BIGINT           NOT NULL,
    CONSTRAINT recommendation_items_pkey PRIMARY KEY (run_id, rank),
    CONSTRAINT recommendation_items_run_id_fkey FOREIGN KEY (run_id)
        REFERENCES recommendation_runs (id) ON DELETE CASCADE,
    CONSTRAINT recommendation_items_rank_positive_check CHECK (rank >= 1),
    CONSTRAINT recommendation_items_probability_range_check CHECK (approval_probability BETWEEN 0 AND 1)
);
CREATE INDEX recommendation_items_product_id_idx ON recommendation_items (product_id);

COMMENT ON TABLE recommendation_items IS 'Продукты подбора по местам (rank 1 — лучший)';
COMMENT ON COLUMN recommendation_items.product_id IS 'credit_products.id в БД каталога; внешнего ключа нет — другая база';
COMMENT ON COLUMN recommendation_items.product_slug IS 'Снимок slug продукта на момент подбора — для аналитики без обращения к каталогу';

-- 8. Отметка миграций: бэкенд увидит, что схема уже создана ---------------------------
CREATE TABLE alembic_version_core (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_core_pkc PRIMARY KEY (version_num)
);
INSERT INTO alembic_version_core (version_num) VALUES ('d4e5f6a7b8c9');

COMMIT;
