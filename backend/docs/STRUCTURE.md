# Структура каталогов монолита

Как устроен код `backendRFM`, по каким правилам модули зависят друг от друга и как потом вынести
модуль в отдельный сервис. Актуально на 18 октября 2026. Архитектура целиком — в
[ARCHITECTURE.md](ARCHITECTURE.md), запуск — в [RUN.md](RUN.md).

## 1. Дерево проекта

```
backendRFM/
├── app/                          весь код приложения — одно пространство имён app.*
│   ├── main.py                   точка сборки: подключает модули, CORS, ошибки, /health, /ready, фронтенд
│   ├── core/                     общее ядро — без бизнес-логики, о модулях не знает
│   │   ├── config.py             настройки из .env (базы, префикс API, CORS, папка фронтенда)
│   │   ├── database.py           две БД: движки, сессии CoreDb/CatalogDb, базовые классы моделей
│   │   ├── errors.py             иерархия ошибок AppError (без веб-фреймворка)
│   │   ├── error_handlers.py     ошибки → JSON {code, detail} для FastAPI
│   │   ├── migrations.py         применены ли миграции (проверка при старте)
│   │   ├── idempotency.py        таблица ключей Idempotency-Key
│   │   └── schemas.py            базовая Pydantic-схема и дата-время в UTC
│   ├── integrations/
│   │   ├── ml/                   обмен с ИИ-моделью ML-команды: файлы или HTTP
│   │   └── external/             ЕГРЮЛ/ЕГРИП, ФНС, БКИ по HTTP: таймауты, повторы, контракты ответов
│   ├── modules/                  бизнес-модули — каждый может стать отдельным сервисом
│   │   ├── identity/             регистрация, вход, JWT, роль пользователя; таблица users
│   │   ├── companies/            компании, участники и их права, ИНН/ОГРН, показатели, ПМкМ
│   │   ├── catalog/              каталог кредитных продуктов (БД catalog)
│   │   ├── recommendations/      подбор кредита: требования, шансы, ставка, платёж
│   │   ├── consultations/        консультации с ИИ-ассистентом и журнал подборов
│   │   ├── applications/         заявка: машина состояний, история, конвейер, рабочее место банка
│   │   ├── enrichment/           ответы внешних источников (ЕГРЮЛ/ЕГРИП, ФНС, БКИ)
│   │   ├── scoring/              оценка риска — без решения о выдаче
│   │   ├── decisions/            кредитная логика: исход и условия предложения
│   │   ├── documents/            документы заявки, имитация подписи
│   │   ├── notifications/        уведомления внутри кабинета: лента, прочитано
│   │   └── audit/                неизменяемый журнал, цепочка хешей, проверка для аналитика
│   └── cli/                      команды обслуживания
│       ├── db_setup.py           подготовка баз одной командой
│       ├── seed.py               демо-данные для своей локальной базы
│       ├── worker.py             воркер конвейера: повторы, упавшие шаги, истечение сроков
│       ├── smoke.py              проверка живого стенда по шести сценариям
│       ├── openapi.py            схема API в docs/openapi.json
│       └── state_diagram.py      диаграмма состояний заявки для docs/STATE_MACHINE.md
├── config/rules/                 правила скоринга и кредитной политики (TOML, с версией)
├── synthetic/                    синтетический мир: компании, люди, финансы, реестры, БКИ, документы (seed)
├── mocks/                        моки ЕГРЮЛ/ЕГРИП, «Прозрачного бизнеса», БКИ — отдельный сервис
├── migrations/                   Alembic: core/ и catalog/ — у каждой БД своё дерево и таблица версий
├── tests/                        pytest; test_architecture.py следит за правилами из раздела 3
├── tools/                        эталонная сторона ИИ-модели; список лицензий THIRD_PARTY_NOTICES.md
├── bruno/                        коллекция запросов Bruno по сценариям (сверяется с OpenAPI тестом)
├── docker/postgres-init/         создание второй базы для PostgreSQL в docker compose
├── docs/                         документация (этот каталог)
│   ├── openapi.json              схема API для фронтенда (строится из кода)
│   └── sql/                      DDL обеих баз для Data
├── Dockerfile                    образ монолита: один контейнер
├── docker-compose.yml            весь стенд одной командой: API, воркер, PostgreSQL, моки; профиль ai — модель
├── requirements*.txt, *.lock     зависимости: прямые и lock-файлы с хешами (docs/RUN.md, раздел 3)
├── alembic.ini, pyproject.toml, .env.example
├── README.md, THIRD_PARTY_NOTICES.md
└── .github/workflows/            CI: ruff, pytest, сборка образа и smoke-прогон стенда
```

## 2. Модуль изнутри

Все модули устроены одинаково — четыре слоя:

```
app/modules/companies/
├── api/                  HTTP: вход и выход модуля
│   ├── router.py         адреса и методы → вызовы application
│   ├── schemas.py        что принимаем и отдаём (Pydantic)
│   └── dependencies.py   правила доступа: company_with(право) — пользователь участник и роли хватает прав
├── application/          сценарии; это и публичный фасад модуля для других модулей
│   └── services.py       get_company, create_company, get_finances, get_profile…
├── domain/               бизнес-правила без веба, БД и сети — чистые функции и значения
│   ├── constants.py      перечисления: LegalForm, MemberRole, CompanyPermission, Strategy
│   ├── permissions.py    матрица «роль → права» и полномочие на подачу
│   ├── registry.py       ИНН и ОГРН: контрольные цифры
│   ├── rules.py          формула ПМкМ, правило стратегии, годовая выручка
│   ├── values.py         значения, которыми модуль делится: FinanceMonth, CompanyProfile
│   └── errors.py         CompanyNotFound, CompanyPermissionDenied, CompanyNameTaken…
└── infrastructure/       всё, что ходит наружу
    ├── models.py         таблицы (SQLAlchemy)
    ├── repository.py     запросы к таблицам — всегда через участника (company_members)
    └── seed_data.py      демо-данные
```

Модуль может не иметь какого-то файла: например, у `catalog` нет `dependencies.py`.

| Слой | Что внутри | Что ему можно импортировать |
|---|---|---|
| `api` | роутеры, схемы запросов и ответов, проверки доступа | свои `application`, `domain`, `infrastructure`; `application` и `domain` других модулей; `CurrentUser` из `identity.api.dependencies`; `app.core` |
| `application` | сценарии, порты (`ports.py`), выбор реализации порта | свои `domain` и `infrastructure`; `application` и `domain` других модулей; `app.core`, `app.integrations` |
| `domain` | правила, перечисления, значения, ошибки | только `domain` (свой и чужие), `app.core.schemas`, `app.core.errors`, стандартную библиотеку и Pydantic |
| `infrastructure` | модели БД, запросы, адаптеры к модели ML | свой `domain`, `domain` других модулей, `app.core`, `app.integrations` |

## 3. Правила зависимостей

1. **Другой модуль — только через его `application` (сценарии) или `domain` (типы).** Его `api`
   и `infrastructure` — закрытые. Единственное исключение — `CurrentUser` из
   `identity.api.dependencies`: проверка входа нужна всем роутерам.
2. **`domain` не знает про FastAPI, SQLAlchemy, HTTP и настройки.** Поэтому правила (ПМкМ,
   стратегия, требования продуктов, оценка шансов) тестируются без базы и переносятся куда угодно.
3. **Веб-фреймворк — только в `api`.** Ошибки слоёв `domain` и `application` — наследники `AppError`
   с HTTP-статусом, в JSON их превращает `core/error_handlers.py`.
4. **`core` и `integrations` не знают о модулях.**
5. **Между модулями нет циклов.** Сейчас граф такой:

```mermaid
flowchart LR
    consultations --> recommendations
    consultations --> companies
    consultations --> catalog
    applications --> catalog
    recommendations --> catalog
    recommendations --> companies
    catalog --> companies
    companies
    identity
    consultations -. "CurrentUser" .-> identity
    recommendations -. "CurrentUser" .-> identity
    companies -. "CurrentUser" .-> identity
```

`catalog → companies` — только тип `LegalForm` из `companies.domain` (для каких форм бизнеса
продукт), `applications → catalog` — тип `CreditPurpose`. Пунктир — проверка входа. Модули
`enrichment`, `scoring`, `decisions`, `documents`, `notifications`, `audit` пока ни от кого не
зависят; `scoring` не должен зависеть от `decisions` никогда (отдельный тест).

Правила проверяет `tests/test_architecture.py`: он разбирает импорты всех файлов `app/` и падает
на нарушении — в CI тоже.

## 4. Куда что класть

| Задача | Куда |
|---|---|
| новая ручка | `api/router.py` + схема в `api/schemas.py` + сценарий в `application/services.py` |
| новое бизнес-правило | `domain/` модуля — чистой функцией с тестом |
| новый запрос к базе | `infrastructure/repository.py` модуля |
| новая колонка или таблица | `infrastructure/models.py` → `alembic -n core revision --autogenerate -m "..."` → проверить файл → обновить `docs/sql/*.sql` и `docs/DATABASE.md` |
| правило доступа к чужим данным | `api/dependencies.py` (`company_with(право)`, `OwnedConsultation`) + запрос через участника/`user_id` в репозитории |
| внешняя система | порт в `application/ports.py`, реализация в `infrastructure/`, выбор реализации — в `application` (как `get_scorer`, `get_agent`) |
| общая настройка | `app/core/config.py`; настройка модуля — `infrastructure/config.py` модуля |

## 5. Как добавить модуль

1. Скопировать структуру папок любого модуля в `app/modules/<имя>/` (четыре слоя с `__init__.py`).
2. Таблицы — в `infrastructure/models.py` на базе `CoreBase` (или `CatalogBase`); миграции
   подхватывают модели всех модулей сами (`migrations/env_common.py`, `import_models`); создать
   миграцию — тест `tests/test_migrations.py` проверит, что она совпадает с моделями.
3. Роутер — в `api/router.py`; подключить его в `MODULE_ROUTERS` в `app/main.py`.
4. Другим модулям отдавать только функции `application/services.py` и значения из `domain/`.
5. Запустить `pytest`: архитектурный тест сразу покажет запрещённые зависимости.

## 6. Как вынести модуль в отдельный сервис

Монолит собран так, чтобы модуль переезжал без переписывания логики:

| Шаг | Что меняется |
|---|---|
| 1. Код | папка модуля копируется в новый сервис вместе с `app/core`; `domain` и `application` не меняются |
| 2. Вход | роутер убирается из `MODULE_ROUTERS` монолита; новый сервис поднимает его в своём `main.py` с тем же префиксом `/api/v1` — шлюз маршрутизирует по префиксу |
| 3. Вызовы | соседи вызывали `<модуль>.application.services.*` — эти функции заменяются HTTP-клиентом с теми же сигнатурами и теми же значениями из `domain` |
| 4. Данные | таблицы модуля переезжают в его базу; внешние ключи на чужие таблицы заменяются хранением id (как `recommendation_items.product_id` уже сейчас) |
| 5. Вход пользователя | `CurrentUser` заменяется проверкой JWT в сервисе или в шлюзе — секрет или публичный ключ общий |

Первыми кандидатами удобно выносить `catalog` (своя база уже есть) и `recommendations` (без своих
таблиц, только расчёт). Порядок и нюансы по каждому модулю — [ARCHITECTURE.md](ARCHITECTURE.md),
раздел 8.

## 7. Место в общем репозитории MVP

Для сборки MVP все части системы лежат в одном каталоге. `backendRFM` встаёт в него как папка
бэкенда:

```
alfa-future/               общий каталог MVP
├── backend/               содержимое backendRFM
├── frontend/              фронтенд; сборка → frontend/dist
├── ai/                    модель или сервис ML-команды
└── Dockerfile             общий образ: собирает фронтенд и кладёт dist в образ бэкенда
```

Бэкенд отдаёт собранный фронтенд с корня сайта (`FRONTEND_DIST_DIR`), API — под `/api/v1`, поэтому
в одном контейнере всё работает на одном адресе и без CORS. Пример общего Dockerfile —
в [RUN.md](RUN.md), раздел 6.
