# AI-интеграция Виктора: текущий контракт, 24.10.2026

## Граница ответственности

AI сравнивает **три уже рассчитанных** продукта и объясняет результат. Backend
владеет профилем, финансовыми данными, правами доступа, скорингом, ставками,
лимитами, платежами и формулами. В рамках текущей задачи он не изменялся.
Проверенные ветки: `backendV1` (0e5432b), `frontendV1` (805d38c), старые
`backend`, `data_base`, `integration`, `frontend` и `main`. Новая ручка и схема
найдены именно в `backendV1`.

Главные модули AI: `strategies.py` (контракт/GET/сравнение), `strategy_chat.py`
(два сценария), `calculator_context.py` (формат существующего калькулятора),
`victor.py` (короткая локальная реплика). Обычный `/chat` не вызывает коллектор,
каталог общих тарифов или RuBERT. `/score` по-прежнему возвращает
`scoring_model_not_configured`: модель андеррайтинга не поставляется.

## API, который уже есть у backend

`GET {CREDIT_BACKEND_URL}/companies/{company_id}/recommendations/strategy-limits`,
где `CREDIT_BACKEND_URL=http://backend:8000/api/v1`. Требуется серверный
`CREDIT_BACKEND_TOKEN`: Bearer JWT пользователя с доступом к этой компании.
Чужая компания даёт 404, отсутствие доступа 401/403; AI не использует старый
snapshot при ошибке авторитетного GET. Redirect и ambient HTTP proxy отключены,
таймаут 0–10 с, ответ ограничен 128 KB. URL/токен не берутся из сообщения клиента.

Схема backend: `app/modules/recommendations/domain/strategy_limits.py`.
Основные поля: `version:strategy-limits-v1`, `months`, `company_strategy`,
`grade`, `grade_source`, общий `score` (0–100 или null), массив `products`
ровно из `express-loan`, `working-capital`, `investment`. В каждом: стратегия,
срок, ставка, `available`, проверки `checks`, `limit`, `monthly_payment`,
`displayed_load`, минимальный скоринг. Никакие числа таблицы PDF не зашиты в
AI как тарифы. Синтетический пример настоящего ответа функции backend:
`tests/fixtures/strategy_limits_v1.json`; ревизия/входы/hash — рядом в provenance.

## Передача backend → AI: предпочтительный вариант need_data

Транспорт и конверт не меняются: HTTP POST `/chat`, JSON UTF-8, `task:chat`.
Внутренний ключ `CREDIT_AI_API_KEY`, если включён, передаётся сервером в
`Authorization: Bearer ...`, никогда через frontend. Числовая информация
не извлекается генеративной моделью.

Первый запрос: обычные `messages`/`context` плюс
`available_data:["company.strategy_limits"]`. Когда расчётов ещё нет, AI отвечает:

```json
{
  "request_id": "round-1",
  "status": "ok",
  "payload": {"need_data": ["company.strategy_limits"]}
}
```

Backend читает расчёты с проверкой владельца и повторяет исходный `payload`,
добавив `provided:{"company.strategy_limits": <ответ StrategyLimits>}`.
Следующий ответ AI уже содержит `content`, `extracted` и `strategies`.
`denied:["company.strategy_limits"]` прекращает запросы данных и даёт понятный
ответ об отсутствии расчётов. Неизвестные данные не заменяются демонстрационными.

### Минимальное подключение на стороне backend — ещё не сделано этой AI-задачей

В нынешней `backendV1` `ModelAgent.CHAT_DATA` содержит только `company.applications`.
Нужно добавить туда `company.strategy_limits` и в callback `_company_data`
выдать разрешённый расчёт. Схематично, с уже существующей функцией backend:

```python
# backend app/modules/consultations/infrastructure/model_agent.py
CHAT_DATA = frozenset({"company.applications", "company.strategy_limits"})

# backend callback, связанный с компанией и авторизованным пользователем
if "company.strategy_limits" in fields:
    limits = await application_services.strategy_limits(session, company_id, user_id)
    data["company.strategy_limits"] = limits.model_dump(mode="json")
```

Нужно передать `user_id` в callback и сохранить существующую проверку доступа.
Это инструкция интегратору, **не применённый patch backend**. Протокол
`exchange_with_data` и повторный транспортный вызов у команды уже реализованы.
Для такого подключения frontend и AgentContext изменять не требуется.

Альтернативы: передать расчёт в `context.strategy_limits` доверенным серверным
запросом либо передать `payload.company_id` (UUID) и настроить серверный GET.
Последний вариант требует включённого `CREDIT_AI_API_KEY`; ключ backend не
присылается в запросе. Явный UUID имеет приоритет над snapshot, чтобы не смешать
расчёты разных компаний. Сам raw snapshot не содержит company_id: привязку и
актуальность должен гарантировать backend, как и для профиля компании.

## Два сценария

1. Выбор: `context.strategy` и `context.calculator` отсутствуют. AI получает
   расчёты, отсекает недоступные/нулевые/непроверенные варианты и сравнивает остальные.
2. Консультация: `context.strategy` задаёт выбранную стратегию либо
   `context.calculator` содержит `product_slug?`, `amount?`, `term_months?`,
   `rate?`, `monthly_payment?`. Поля типизированы; это гипотеза пользователя,
   а не тарифы банка. Сумма, срок, ставка и платёж не переписывают backend.

Существующая `frontendV1` уже отправляет обычный текст:
«Рассчитал кредит: 1 500 000 ₽ на 24 месяца под 18,5%, платёж 75 000 ₽. Что скажешь?».
В текстовом сообщении калькулятора нет типа платежа/графика; указанное число
не объявляется постоянным платежом для всех месяцев. AI поддерживает этот машинный формат, включая NBSP/узкие пробелы и
месяцы/годы. Он восстанавливается и из истории при следующем вопросе. Свободный
текст о сумме не запускает анкету. Если продукт не указан, сравнение `custom`
использует рекомендованный продукт как benchmark, не объявляет его выбранным.

Пример payload после получения snapshot (вставьте настоящий объект в
`provided["company.strategy_limits"]`, не выдумывайте значения):

```json
{
  "messages": [{"role": "user", "content": "Сравни мой вариант из калькулятора"}],
  "context": {
    "strategy": "balance",
    "calculator": {"product_slug": "express-loan", "amount": 100000, "term_months": 6, "rate": 21.5}
  },
  "available_data": ["company.strategy_limits"]
}
```

`context.strategy` уже передаётся существующей кнопкой backend. Для нового
структурированного `context.calculator` сервер должен сохранить это поле в своём
DTO; текущий текстовый калькулятор работает без такой правки.

## Выбор, скоринг и объяснение

У текущего backend `score` общий для клиента: A→99, B→66, C–E→33. AI не создаёт
трёх искусственных оценок. При равенстве — совпадение с `company_strategy`,
меньшая известная `displayed_load`, затем порядок express/working/investment.
Выбор и его причина видны в тексте и `strategies.ranking_basis`.

Будущее расширение `products[].score` (0–1, сейчас backend его не выдаёт):
если оно есть у всех доступных кандидатов, выбирается максимальное. Если
рейтинги частичны, `incomplete_scores`, рекомендации нет. Глобальный скоринг и
рейтинг продукта не смешиваются. Неизвестный скоринг или незавершённые проверки
не считаются одобрением; нужна загрузка/проверка данных в кабинете.

В калькуляторном сценарии кандидаты должны покрывать указанную сумму. Если
все лимиты ниже, `requested_amount_above_limits`; меньший кредит не называется
подходящим на запрошенную сумму. Если выбор уже лучший — `best`; другой
доступный — `alternative`; отличия параметров — `needs_review`; недоступный —
`unavailable`; неприкреплённый к продукту расчёт — `custom`.

Возвращается до трёх продуктов (ровно три валидированные позиции, включая
недоступные с причинами). Срок/ставка/лимит/платёж — только из расчёта backend.
Залог не запрашивается и не является условием AI-выбора. Сам AI не оформляет
заявку, не меняет БД, не выдаёт одобрение и не пересчитывает формулы PDF.

## Ответ и повтор запроса

В `payload`: `content`, `assistant_name:Виктор`, `scenario:recommendation|calculator`,
`strategy_status`, `strategies` с `products/recommended/comparison/source`,
`question_backend/question_error/question_mode`, `is_credit_decision:false`.
`extracted` всегда `{amount:null,term_months:null,purpose:null}`: старый backend
не должен автоматически запускать прежний подбор по извлечённой заявке.
Текущий `AgentReply` команды сохраняет только `content/extracted`; для карточек
нужно отдельно пропустить `strategies` через DTO. Текст сравнения доступен уже
через существующий `content`.

При ошибке GET нет резервного каталога или генерации условий. При невалидном
snapshot нет рекомендации. Разговорная реплика Qwen может замениться понятным
резервным текстом с `question_backend:deterministic` и категорией ошибки.
Qwen видит только две короткие реплики клиента; финансовые данные и профиль
не нужны для этой короткой фразы. Числа и объяснение собираются кодом.

Повтор идентичного конверта с тем же `request_id` возвращает сохранённый ответ;
изменённый payload с тем же ID →409. Для нового раунда `need_data`/добавленного
`provided` нужен **новый ID** (так и делает текущий backend transport).
Повтор сохранённого ответа не является обновлением условий — для обновления
расчётов нужен новый запрос. Snapshot без даты сервер обязан передавать свежим.

## Локальный тест и границы

`python scripts/verify-strategy-runtime.py --output .unlazy/pdf-ai-changes/runtime.json`
проверяет действующий AI по HTTP и реальные генерации Qwen. Числа берутся из
синтетического snapshot, полученного настоящей `backendV1.calculate()`; это
не сквозной запрос к живой клиентской БД. Текущий local-stack закреплён на
старой `integration` и не менялся на backendV1 в рамках AI-задачи.
Историческая интеграция ручного intake доступна только при явном
`CREDIT_CHAT_MODE=intake`; `/predict` остаётся диагностикой RuBERT.

Финальный прогон 24.10.2026: 4 сценария прошли; 3 реальные реплики Qwen, 1 явный
fallback unsafe_guidance, 2,945–4,475 с, классификатор не загрузился. 843 теста
прошли. Строгий `--require-qwen` дополнительно требует принятую генерацию
каждый раз и возвращает 1 при fallback. Ни этот прогон, ни fixture не доказывают
подключение живой клиентской БД: backend handoff остаётся задачей интегратора.
