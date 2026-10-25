-- =====================================================================================
-- Alfa Future · БД каталога (catalog): кредитные продукты банка
-- PostgreSQL 15+, кодировка UTF8.
--
-- Таблица credit_products УЖЕ СУЩЕСТВУЕТ и заполнена Data. Скрипт её не пересоздаёт и
-- данные не трогает: все операторы с IF NOT EXISTS. Он нужен, чтобы
--   1) зафиксировать структуру, которую ждёт бэкенд (сверьте с вашей таблицей);
--   2) отметить миграцию каталога как применённую (alembic_version_catalog).
-- Бэкенд делает то же сам (python -m app.cli.db_setup): берёт существующую таблицу как есть,
-- а старую credit_product (от прошлой версии бэкенда) переименовывает в credit_products.
-- =====================================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS credit_products (
    id                       UUID             NOT NULL,
    slug                     VARCHAR(64)      NOT NULL,
    name                     VARCHAR(255)     NOT NULL,
    product_type             VARCHAR(32)      NOT NULL,
    description              TEXT             NOT NULL,
    min_amount               BIGINT           NOT NULL,
    max_amount               BIGINT           NOT NULL,
    min_term_months          INTEGER          NOT NULL,
    max_term_months          INTEGER          NOT NULL,
    rate_from                DOUBLE PRECISION NOT NULL,
    rate_to                  DOUBLE PRECISION NOT NULL,
    requires_collateral      BOOLEAN          NOT NULL DEFAULT false,
    min_business_age_months  INTEGER          NOT NULL DEFAULT 0,
    min_annual_revenue       BIGINT           NOT NULL DEFAULT 0,
    legal_forms              JSONB            NOT NULL,
    purposes                 JSONB            NOT NULL,
    decision_days            INTEGER          NOT NULL DEFAULT 1,
    is_active                BOOLEAN          NOT NULL DEFAULT true,
    created_at               TIMESTAMPTZ      NOT NULL DEFAULT now(),
    updated_at               TIMESTAMPTZ      NOT NULL DEFAULT now(),
    CONSTRAINT credit_products_pkey PRIMARY KEY (id),
    CONSTRAINT credit_products_slug_key UNIQUE (slug),
    CONSTRAINT credit_products_product_type_valid_check CHECK (product_type IN (
        'overdraft', 'express_loan', 'working_capital', 'investment',
        'business_card', 'leasing', 'government_program')),
    CONSTRAINT credit_products_amount_range_check CHECK (min_amount > 0 AND min_amount <= max_amount),
    CONSTRAINT credit_products_term_range_check CHECK (min_term_months >= 1 AND min_term_months <= max_term_months),
    CONSTRAINT credit_products_rate_range_check CHECK (rate_from >= 0 AND rate_from <= rate_to),
    CONSTRAINT credit_products_requirements_check CHECK (
        min_business_age_months >= 0 AND min_annual_revenue >= 0 AND decision_days >= 0)
);

COMMENT ON TABLE credit_products IS 'Каталог кредитных продуктов банка. Заполняет Data, бэкенд только читает';
COMMENT ON COLUMN credit_products.legal_forms IS 'JSON-массив: ["ip", "ooo", "ao"]';
COMMENT ON COLUMN credit_products.purposes IS 'JSON-массив целей; первая — основная';
COMMENT ON COLUMN credit_products.is_active IS 'false — продукт скрыт; удалять не нужно, на id ссылается история подборов';

CREATE TABLE IF NOT EXISTS alembic_version_catalog (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_catalog_pkc PRIMARY KEY (version_num)
);
INSERT INTO alembic_version_catalog (version_num)
SELECT 'ca7a1092e5f1'
WHERE NOT EXISTS (SELECT 1 FROM alembic_version_catalog);

COMMIT;
