# Локальная Qwen 1.5B и полный стек — 22.10.2026

Историческая проверка режима `CREDIT_CHAT_MODE=intake`. С 24.10.2026 основной
чат Виктора использует `strategies`; текущий контракт — [INTEGRATION.md](../INTEGRATION.md).


Проверено в отдельной Linux arm64 VM **2 CPU / 2 GiB RAM**, без GPU и swap.
Это воспроизводимый локальный стенд, не физический сервер команды. Данные
синтетические. Веса RuBERT не менялись, Qwen не дообучалась.

## Сквозные проверки

- `verify-local-runtime.py --require-qwen` на свежем AI: введение и неполный
  запрос не загрузили RuBERT. Реальная Qwen спросила «Какую сумму вы хотите
  взять на закупку товара?» за **5,778 с**.
- Полный пакет включил настоящий RuBERT, категорию `working_capital` и продукты
  из backend API. Холодная классификация с каталогом — **4,737 с**.
- Повтор того же `request_id` вернул идентичный ответ за **0,002 с**.
- Контекстный HTTP-прогон квартиры/коротких ответов/магазина: **4/4** реальных
  генерации Qwen, 4,265–7,193 с. Подробные тексты и границы:
  [CONTEXTUAL_DIALOGUE_VERIFICATION.md](CONTEXTUAL_DIALOGUE_VERIFICATION.md).
- `local-stack.py smoke` прошёл гостевой frontend/backend чат, профиль из БД
  и выдачу рекомендаций. Отрисовка браузера этим не проверяется.
- Полный Python-набор: **793 passed**, одно предупреждение deprecated API
  Starlette TestClient. Windows host: **6** проверок, включая принудительную
  CP1251, кириллицу, emoji, пути с пробелами и выбор Compose v2.

## Память

| Процесс | CPU limit | Memory limit | Измеренный memory.peak |
|---|---:|---:|---:|
| Qwen 1.5B Q4 | 1,2 | 1280 MiB | 1186,59 MiB |
| AI / RuBERT | 0,5 | 640 MiB | 640,00 MiB |
| Backend / SQLite | 0,25 | 192 MiB | 121,54 MiB |
| Nginx / frontend | 0,05 | 48 MiB | 12,68 MiB |

Это пики отдельных cgroup, **не суммарный одновременный пик**. Лимиты не
резервируют память; их сумма 2160 MiB превышает 2 GiB VM. Сценарии прошли в
такой VM, но запас мал: AI достиг своего лимита, `memory.events.max=77`
(срабатывало освобождение/reclaim памяти); `oom=0`, `oom_kill=0` у AI и Qwen,
`OOMKilled:false` у всех четырёх контейнеров. Эти данные не гарантируют работу
на любом сервере с 2 ГБ или под параллельной нагрузкой. Для размещения нужен
отдельный замер на конечном хосте и запас ресурсов ОС/Docker.

AI и Qwen подключены только к внутренней Docker-сети `product`, внешнего
маршрута у неё нет. HTTP-вход с localhost предоставляет nginx через отдельную
сеть. В inference CPU-only PyTorch и llama.cpp, GPU layers=0. GGUF —
**1 117 320 736 байт**, SHA256
`6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`.
Размер файла не равен RAM. Ревизии/лицензии: [qwen/manifest.json](qwen/manifest.json).

Четыре исходника (`app.py`, `chat.py`, `local_intake.py`, `local_language.py`)
в работающем AI сверены с checkout по SHA256. Журналы измерений остаются в
игнорируемой `.unlazy/contextual-dialogue/`, секреты туда не записывались.

## Повторение

```bash
python3 scripts/local-stack.py up --build
# Для проверки ленивой загрузки нужен свежий AI-процесс:
docker compose --env-file .local-stack/product.env -f compose.product.yaml restart ai
python3 scripts/verify-local-runtime.py --require-qwen
python3 scripts/verify-contextual-dialogue.py --output .unlazy/contextual-dialogue/evaluation.json
python3 scripts/local-stack.py smoke
```

На Windows: [WINDOWS.md](../WINDOWS.md). Физический Windows и Linux amd64 в
этой сессии не запускались. Workflow проверяет host launcher на Windows
Python 3.11/3.13/3.14 и отдельно строит Linux amd64 образ AI; CI начнёт работу
после публикации. Изменения пока локальные, коммит/публикация не выполнялись.
