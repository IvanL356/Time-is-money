# Задачи для бэкенда (API заявок и уведомлений)

Фронтенд полностью готов. Для переключения с моков на реальный API нам не хватает следующих эндпоинтов (согласно ТЗ):

### 1. Заявки (Клиент)
- `POST /api/companies/{id}/applications` - создание черновика (возвращает `ApplicationView`).
- `GET /api/applications/{id}` - получение карточки заявки (возвращает `ApplicationView` + `ETag`).
- `POST /api/applications/{id}/submit` - отправка в банк (возвращает `ApplicationView`).
- `POST /api/applications/{id}/accept` - принятие оффера (возвращает `ApplicationView`).
- `POST /api/applications/{id}/sign` - подписание документов (возвращает `ApplicationView`).
- `POST /api/applications/{id}/documents` - загрузка файла (multipart/form-data).
- `DELETE /api/applications/{id}/documents/{doc_id}` - удаление загруженного файла.

### 2. Заявки (Менеджер)
- `GET /api/bank/applications?assignee=none` - очередь заявок.
- `POST /api/bank/applications/{id}/take` - взять в работу.
- `POST /api/bank/applications/{id}/decision` - принять решение (approve / reject / request_info).

### 3. Вспомогательное
- `GET /api/notifications` - лента уведомлений и `unread_count`.
- `POST /api/notifications/{id}/read` - отметить прочитанным.
- `GET /api/bank/audit` - журнал аудита.
- `GET /api/bank/rules` - тексты правил скоринга и политики.

> Все запросы (POST/PATCH/DELETE) на фронте уже автоматически подписываются заголовком `Idempotency-Key` (UUID). Ожидаю поддержку `If-Match` (ETag) на бэкенде для защиты от race condition.