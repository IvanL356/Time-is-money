# API для фронтенда

Договор между фронтендом и бэкендом монолитного MVP: адреса, гостевая сессия, форматы, ошибки.
Актуально на 21 октября 2026. Источник правды — Swagger работающего бэкенда (`/docs`) и схема
`/openapi.json`; здесь — выжимка с правилами, которых в Swagger нет. Адреса совпадают с теми,
что зашиты во фронтенде (`frontend/src/api/assistant.ts`, раздел «API-контракт» его README).

## 1. Что поменялось 21 октября

| Было | Стало |
|---|---|
| вход по email и паролю: `/api/auth/register`, `/api/auth/login`, `/api/auth/me` | **удалены** (404). Регистрации нет — `POST /assistant/guest-session` выдаёт токен гостевой сессии |
| `/api/consultations`, `/api/consultations/{id}/messages`, `…/strategy` | `/assistant/chats`, `/assistant/chats/{id}/messages`, `…/strategy` — как во фронтенде |
| компании «только свои», `POST/PATCH/DELETE /api/companies` | компании общие и **только читаются**: их ведёт Data (локально — демо). Запись — 405 |
| компания по UUID | компания по UUID **или коду**: `cafe`, `build`, `shop` — коды профилей фронтенда |
| `consultation_not_found`, `consultation_company_required` | `chat_not_found`, `chat_company_required` |
| `payload.extracted.purpose` — код цели | `purpose` — подпись для интерфейса, код — в `purpose_code`; новые `decision.missing`, `business`, `stage` |
| `401 not_authenticated`, `invalid_token` | `401 guest_session_required`, `invalid_guest_session` |

## 2. Общие правила

| Что | Как |
|---|---|
| Базовые адреса | `/assistant/*` — гостевая сессия и чат; `/api/*` — справочные данные. Фронтенд на том же адресе: Vite (dev) или nginx (стенд) проксирует оба префикса |
| Гостевая сессия | `Authorization: Bearer <token>` — только у `/assistant/chats*`. Остальное открыто |
| Формат | JSON в UTF-8 |
| Идентификаторы | UUID-строки; у компаний есть ещё код `slug` |
| Деньги | целые рубли; прибыль бывает отрицательной |
| ПМкМ | % с одним знаком (`7.8`), может быть `null` |
| Месяц | `"ГГГГ-ММ-01"` — первое число месяца |
| Дата-время | ISO 8601 в UTC с `Z` |
| CORS | не нужен, если фронтенд на том же адресе; локально разрешён любой порт `localhost`/`127.0.0.1` |

## 3. Гостевая сессия

```text
POST /assistant/guest-session        тело не нужно (можно {})
→ 201 {"access_token": "…", "token_type": "bearer", "expires_at": "2026-10-22T09:00:00Z"}
```

- Токен — случайная строка (не JWT); в базе хранится только его SHA-256.
- Живёт `GUEST_SESSION_TTL_HOURS` (по умолчанию 24 ч). Истёк или неизвестен — `401 invalid_guest_session`;
  нет заголовка — `401 guest_session_required`.
- **Recovery фронтенда:** на 401 он сбрасывает токен, берёт новую сессию, создаёт новый чат и повторяет
  сообщение один раз. Бэкенду ничего особого делать не нужно — диалоги старой сессии просто недоступны.
- Чаты видит только сессия, которая их начала. Чужой чат отвечает `404 chat_not_found`, как
  несуществующий: отдельного «нет прав» нет — он подсказал бы, что объект существует.

## 4. Чат с ассистентом

| Запрос | Что делает |
|---|---|
| `POST /assistant/chats` | новый диалог `{company_id?, title?}` → 201. `company_id` — код (`cafe`) или UUID компании; `null` — общий вопрос (страница «Кредитный ассистент») |
| `GET /assistant/chats` | диалоги сессии, новые сверху |
| `GET /assistant/chats/{id}` | один диалог: `{id, company_id, title, strategy, created_at, updated_at}` |
| `GET /assistant/chats/{id}/messages` | история по времени |
| `POST /assistant/chats/{id}/messages` | сообщение `{content}`: 1–4000 символов, пробелы по краям обрезаются |
| `POST /assistant/chats/{id}/strategy` | кнопка стратегии `{strategy}` — ассистент отвечает советом |

Ответ на сообщение и на кнопку стратегии — пара сообщений; фронтенд читает `assistant_message`:

```json
{
  "user_message": {"id": "…", "role": "user", "content": "1,5 млн на 12 месяцев, без залога", "strategy": null, "payload": null, "created_at": "…Z"},
  "assistant_message": {
    "id": "…", "role": "assistant", "strategy": null, "created_at": "…Z",
    "content": "По указанным параметрам в каталоге найдены варианты. «Льготный МСП»: …",
    "payload": {
      "agent": "ml_model",
      "stage": "ready",
      "extracted": {
        "amount": 1500000, "term_months": 12,
        "purpose": "Пополнение оборотных средств", "purpose_code": "working_capital",
        "has_collateral": false
      },
      "business": {"legal_form": "ip", "industry": "Общественное питание", "annual_revenue": 16457143, "business_age_months": 38},
      "decision": {"missing": [], "unknown": []},
      "recommendations": {
        "request": {"amount": 1500000, "term_months": 12, "purpose": "working_capital", "has_collateral": false},
        "scorer": "rule_based_v0",
        "items": [
          {
            "product": {"id": "…", "slug": "lgot", "name": "Льготный МСП", "…": "…"},
            "score": 0.855, "approval_probability": 0.89, "estimated_rate": 13.8,
            "monthly_payment": 134540, "total_overpayment": 114480,
            "reasons": ["Бизнес прибыльный", "Прибыль стабильно растёт месяц к месяцу"],
            "warnings": []
          }
        ],
        "rejected": [{"product_id": "…", "name": "Кредит на оборудование", "reasons": ["Продукт не подходит под эту цель кредита"]}]
      }
    }
  }
}
```

| Поле `payload` | Что это |
|---|---|
| `agent` | кто ответил: `ml_model` (сервис `ai/`) или `stub_v0` (встроенная заглушка) |
| `stage` | `collecting` — ассистент собирает сведения; `ready` — собраны; `strategy` — совет по стратегии |
| `extracted.purpose` | цель для «Деталей подбора»: подпись категории (`Кассовый разрыв`), а пока модель её не определила — слова клиента |
| `extracted.purpose_code` | код цели (справочник ниже) или `null` |
| `extracted.has_collateral` | клиент сказал про залог: `true`/`false`; `null` — ещё не сказал |
| `business` | сведения о бизнесе: из базы, если диалог о компании, иначе — со слов клиента; `null` — ничего не известно |
| `decision.missing` | чего не хватает для подбора — готовые строки списка «Уточнить» |
| `decision.unknown` | на что клиент ответил «не знаю»: повторно не спрашиваем, требование не считается проверенным |
| `recommendations` | только когда известны сумма, срок и цель: до 5 продуктов по убыванию `score` и отклонённые с причинами |

- Карточки строит бэкенд по своему каталогу и скорингу — ассистент в тексте ссылается на те же продукты.
- Диалог без компании тоже получает подбор: что клиент рассказал о бизнесе, то и проверяется; чего не
  рассказал — в `warnings` карточки («Выручка неизвестна, а нужна от …»), а не отказом.
- Кнопка стратегии работает только в диалоге о компании: иначе `400 chat_company_required`.
- Заглушка отвечает мгновенно; сервис `ai/` — за доли секунды, первый подбор после старта — до ~20 с
  (загрузка RuBERT). Таймаут бэкенда — `ML_TIMEOUT_SECONDS` (120 с), фронтенд ждёт до 180 с.
  Модель не ответила — `502 ml_unavailable`, сообщение пользователя уже в истории.

## 5. Справочные данные — без сессии

| Запрос | Что делает |
|---|---|
| `GET /api/companies` | компании по алфавиту: `{id, slug, legal_form, name, activity, business_age_months, created_at}` |
| `GET /api/companies/{ref}` | одна компания: `ref` — UUID или код (`cafe`) |
| `GET /api/companies/{ref}/finances` | показатели за 6 месяцев (ниже) |
| `POST /api/companies/{ref}/recommendations` | подбор формой `{amount, term_months, purpose, has_collateral?}` — формат как `payload.recommendations`, без сохранения |
| `GET /api/credits/products?purpose=&product_type=&amount=` | каталог; его же читает сервис `ai/` |
| `GET /api/credits/products/{id}` | один продукт |
| `GET /health`, `GET /ready` | служебное, **без** префикса `/api`. Swagger — `/docs` |

```json
{
  "company_id": "5f0c…",
  "months": [
    {"month": "2025-10-01", "revenue": 1240000, "profit": 172000, "pmkm": 7.5},
    {"month": "2026-03-01", "revenue": 1580000, "profit": 251000, "pmkm": 8.2}
  ],
  "pmkm": 8.2,
  "recommended_strategy": "growth"
}
```

Демо-компании совпадают с профилями фронтенда (`src/data/profiles.ts`): те же выручка и прибыль,
поэтому ассистент видит те же цифры, что пользователь на дашборде. Каталог демо — те же шесть
продуктов, что в предложениях фронтенда (`src/data/products.ts`).

## 6. Ошибки

Формат `{code, detail}`, у `422` ещё `errors: [{field, message}]`. `detail` — готовый текст на русском.

| HTTP | `code` | Когда |
|---|---|---|
| 401 | `guest_session_required`, `invalid_guest_session` | нет токена; токен неизвестен или сессия истекла — фронтенд восстановит сессию сам |
| 404 | `company_not_found`, `chat_not_found`, `credit_product_not_found` | объекта нет **или чат чужой** |
| 400 | `chat_company_required` | стратегия в диалоге без компании |
| 422 | `validation_error` | данные не прошли проверку — поля в `errors` |
| 502 | `ml_unavailable`, `ml_bad_response` | ИИ-модель не ответила или ответила не по контракту |
| 404 / 405 | `path_not_found`, `method_not_allowed` | неверный адрес или метод (в том числе удалённые вход и запись компаний) |

## 7. Справочники

| `strategy` | Карточка во фронтенде |
|---|---|
| `profitability` | Выйти в плюс (`plus`) |
| `growth` | Нарастить выручку |
| `balance` | Найти баланс |

| `purpose_code` | `purpose` |
|---|---|
| `cash_gap` | Кассовый разрыв |
| `working_capital` | Пополнение оборотных средств |
| `equipment` | Оборудование и транспорт |
| `real_estate` | Коммерческая недвижимость |
| `expansion` | Развитие бизнеса |
| `tender` | Исполнение госконтракта |
| `refinancing` | Рефинансирование |
| `other` | Другое |

`legal_form`: `ip` — ИП, `ooo` — ООО (`ao` встречается только в условиях продуктов).
`product_type`: `overdraft`, `express_loan`, `working_capital`, `investment`, `business_card`,
`leasing`, `government_program`.

## 8. Сценарий фронтенда

1. Первое сообщение в чате — `POST /assistant/guest-session` (токен кэшируется в `sessionStorage`).
2. `POST /assistant/chats {company_id: "cafe"}` — на странице «Кредитные продукты» с выбранной компанией;
   на странице «Кредитный ассистент» — без компании. Смена компании — новый чат.
3. `POST /assistant/chats/{id}/messages {content}` — ответ и «Детали подбора» из `assistant_message.payload`.
4. 401 на любом шаге — новая сессия, новый чат, повтор сообщения (один раз).
