# Структура каталогов монолита

Как устроен код `backendRFM`, по каким правилам модули зависят друг от друга и как потом вынести
модуль в отдельный сервис. Актуально на 21 октября 2026. Архитектура целиком — в
[ARCHITECTURE.md](ARCHITECTURE.md), запуск — в [RUN.md](RUN.md).

## 1. Дерево проекта

```
backendRFM/
├── app/                          весь код приложения — одно пространство имён app.*
│   ├── main.py                   точка сборки: модули под /api и /assistant, CORS, ошибки, /health, /ready, фронтенд
│   ├── core/                     общее ядро — без бизнес-логики, о модулях не знает
│   │   ├── config.py             настройки из .env (базы, префиксы API и чата, CORS, папка фронтенда)
│   │   ├── database.py           две БД: движки, сессии CoreDb/CatalogDb, базовые классы моделей
│   │   ├── errors.py             иерархия ошибок AppError (без веб-фреймворка)
│   │   ├── error_handlers.py     ошибки → JSON {code, detail} для FastAPI
│   │   ├── migrations.py         применены ли миграции (проверка при старте)
│   │   └── schemas.py            базовая Pydantic-схема и дата-время в UTC
│   ├── integrations/
│   │   └── ml/                   обмен с ИИ-моделью ML-команды: файлы или HTTP
│   ├── modules/                  бизнес-модули — каждый может стать отдельным сервисом
│   │   ├── guests/               гостевые сессии вместо регистрации; таблица guest_sessions
│   │   ├── companies/            компании (только чтение), показатели по месяцам, ПМкМ, стратегия
│   │   ├── catalog/              каталог кредитных продуктов (БД catalog)
│   │   ├── recommendations/      подбор кредита: требования, шансы, ставка, платёж
│   │   └── consultations/        чат с ИИ-ассистентом (/assistant/chats) и журнал подборов
│   └── cli/                      команды обслуживания
│       ├── db_setup.py           подготовка баз одной командой
│       └── seed.py               демо-данные для своей локальной базы — те же, что во фронтенде
├── migrations/                   Alembic: core/ и catalog/ — у каждой БД своё дерево и таблица версий
├── tests/                        pytest; test_architecture.py следит за правилами из раздела 3
├── tools/                        эталонная сторона ИИ-модели для обмена файлами
├── docker/postgres-init/         создание второй базы для PostgreSQL в docker compose
├── docs/                         документация (этот каталог)
│   └── sql/                      DDL обеих баз для Data
├── Dockerfile                    образ монолита: один контейнер
├── docker-compose.yml            локальный контейнер (SQLite в томе)
├── docker-compose.postgres.yml   дополнение: PostgreSQL в соседнем контейнере
├── alembic.ini, pyproject.toml, requirements*.txt, .env.example
└── .github/workflows/            CI: ruff и pytest
```

## 2. Модуль изнутри

Все модули устроены одинаково — четыре слоя:

```
app/modules/companies/
├── api/                  HTTP: вход и выход модуля
│   ├── router.py         адреса и методы → вызовы application
│   ├── schemas.py        что принимаем и отдаём (Pydantic)
│   └── dependencies.py   CompanyByRef — компания по id или коду (cafe), иначе 404
├── application/          сценарии; это и публичный фасад модуля для других модулей
│   └── services.py       list_companies, get_company, get_finances, get_profile…
├── domain/               бизнес-правила без веба, БД и сети — чистые функции и значения
│   ├── constants.py      перечисления: LegalForm, Strategy
│   ├── rules.py          формула ПМкМ, правило стратегии, годовая выручка
│   ├── values.py         значения, которыми модуль делится: FinanceMonth, CompanyProfile
│   └── errors.py         CompanyNotFound
└── infrastructure/       всё, что ходит наружу
    ├── models.py         таблицы (SQLAlchemy)
    ├── repository.py     запросы к таблицам
    └── seed_data.py      демо-данные
```

Модуль может не иметь какого-то файла: например, у `catalog` нет `dependencies.py`.

| Слой | Что внутри | Что ему можно импортировать |
|---|---|---|
| `api` | роутеры, схемы запросов и ответов, проверки доступа | свои `application`, `domain`, `infrastructure`; `application` и `domain` других модулей; `CurrentGuest` из `guests.api.dependencies`; `app.core` |
| `application` | сценарии, порты (`ports.py`), выбор реализации порта | свои `domain` и `infrastructure`; `application` и `domain` других модулей; `app.core`, `app.integrations` |
| `domain` | правила, перечисления, значения, ошибки | только `domain` (свой и чужие), `app.core.schemas`, `app.core.errors`, стандартную библиотеку и Pydantic |
| `infrastructure` | модели БД, запросы, адаптеры к модели ML | свой `domain`, `domain` других модулей, `app.core`, `app.integrations` |

## 3. Правила зависимостей

1. **Другой модуль — только через его `application` (сценарии) или `domain` (типы).** Его `api`
   и `infrastructure` — закрытые. Единственное исключение — `CurrentGuest` из
   `guests.api.dependencies`: гостевая сессия нужна роутерам с личными данными (чат).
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
    recommendations --> catalog
    recommendations --> companies
    catalog --> companies
    companies
    guests
    consultations -. "CurrentGuest" .-> guests
```

`catalog → companies` — только тип `LegalForm` из `companies.domain` (для каких форм бизнеса
продукт). Пунктир — проверка гостевой сессии.

Правила проверяет `tests/test_architecture.py`: он разбирает импорты всех файлов `app/` и падает
на нарушении — в CI тоже.

## 4. Куда что класть

| Задача | Куда |
|---|---|
| новая ручка | `api/router.py` + схема в `api/schemas.py` + сценарий в `application/services.py` |
| новое бизнес-правило | `domain/` модуля — чистой функцией с тестом |
| новый запрос к базе | `infrastructure/repository.py` модуля |
| новая колонка или таблица | `infrastructure/models.py` → `alembic -n core revision --autogenerate -m "..."` → проверить файл → обновить `docs/sql/*.sql` и `docs/DATABASE.md` |
| правило доступа к чужим данным | `api/dependencies.py` (OwnedConsultation) + запрос с `guest_session_id` в репозитории |
| внешняя система | порт в `application/ports.py`, реализация в `infrastructure/`, выбор реализации — в `application` (как `get_scorer`, `get_agent`) |
| общая настройка | `app/core/config.py`; настройка модуля — `infrastructure/config.py` модуля |

## 5. Как добавить модуль

1. Скопировать структуру папок любого модуля в `app/modules/<имя>/` (четыре слоя с `__init__.py`).
2. Таблицы — в `infrastructure/models.py` на базе `CoreBase` (или `CatalogBase`); импорт моделей
   добавить в `migrations/core/env.py`; создать миграцию.
3. Роутер — в `api/router.py`; подключить его в `API_ROUTERS` (под `/api`) или `ASSISTANT_ROUTERS`
   (под `/assistant`) в `app/main.py`.
4. Другим модулям отдавать только функции `application/services.py` и значения из `domain/`.
5. Запустить `pytest`: архитектурный тест сразу покажет запрещённые зависимости.

## 6. Как вынести модуль в отдельный сервис

Монолит собран так, чтобы модуль переезжал без переписывания логики:

| Шаг | Что меняется |
|---|---|
| 1. Код | папка модуля копируется в новый сервис вместе с `app/core`; `domain` и `application` не меняются |
| 2. Вход | роутер убирается из `API_ROUTERS`/`ASSISTANT_ROUTERS` монолита; новый сервис поднимает его в своём `main.py` с тем же префиксом — шлюз маршрутизирует по префиксу |
| 3. Вызовы | соседи вызывали `<модуль>.application.services.*` — эти функции заменяются HTTP-клиентом с теми же сигнатурами и теми же значениями из `domain` |
| 4. Данные | таблицы модуля переезжают в его базу; внешние ключи на чужие таблицы заменяются хранением id (как `recommendation_items.product_id` уже сейчас) |
| 5. Гостевая сессия | `CurrentGuest` заменяется проверкой токена через сервис сессий или в шлюзе |

Первыми кандидатами удобно выносить `catalog` (своя база уже есть) и `recommendations` (без своих
таблиц, только расчёт). Порядок и нюансы по каждому модулю — [ARCHITECTURE.md](ARCHITECTURE.md),
раздел 8.

## 7. Место в общем каталоге MVP

Все части системы лежат рядом, а связывает их корень рабочей папки:

```
Alfa-TestMVP/
├── backend/               этот бэкенд
├── frontend/              фронтенд (Vue + Vite)
├── ai/                    ИИ-ассистент ML-команды: правила + RuBERT, порт 8089
├── run-local.py           стенд без Docker: ai (8089) + backend (8000) + frontend (5173)
├── docker-compose.yml     стенд в Docker: ai + backend + web (nginx, порт 8080)
└── deploy/                nginx.conf и Dockerfile веб-входа
```

Фронтенд ходит на `/assistant/*` и `/api/*` своего адреса — их проксирует Vite (dev) или nginx
(стенд), поэтому CORS не нужен. Бэкенд умеет и сам отдавать собранный фронтенд с корня
(`FRONTEND_DIST_DIR`) — см. [RUN.md](RUN.md).
