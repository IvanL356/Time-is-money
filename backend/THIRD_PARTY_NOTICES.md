# Сторонние компоненты

Всё, на чём работает бэкенд, — открытое ПО без платных сервисов и закрытых моделей. Список пакетов
строится из lock-файлов и метаданных пакетов: `python tools/third_party_notices.py --write`.
Тексты лицензий — в дистрибутивах пакетов и на страницах проектов.

## Пакеты в образе (requirements.lock)

| Пакет | Версия | Лицензия | Проект |
|---|---|---|---|
| aiosqlite | 0.22.1 | MIT License |  |
| alembic | 1.20.0 | MIT | <https://alembic.sqlalchemy.org> |
| annotated-doc | 0.0.5 | MIT | <https://github.com/fastapi/annotated-doc> |
| annotated-types | 0.8.0 | MIT | <https://github.com/annotated-types/annotated-types> |
| anyio | 4.15.1 | MIT | <https://github.com/agronholm/anyio> |
| asyncpg | 0.31.0 | Apache-2.0 |  |
| bcrypt | 5.0.0 | Apache Software License | <https://github.com/pyca/bcrypt/> |
| certifi | 2026.10.18 | Mozilla Public License 2.0 (MPL 2.0) | <https://github.com/certifi/python-certifi> |
| click | 8.5.0 | BSD-3-Clause | <https://github.com/pallets/click/> |
| dnspython | 2.9.0 | ISC | <https://www.dnspython.org> |
| email-validator | 2.3.0 | The Unlicense (Unlicense) | <https://github.com/JoshData/python-email-validator> |
| fastapi | 0.142.2 | MIT | <https://github.com/fastapi/fastapi> |
| greenlet | 3.5.6 | MIT AND PSF-2.0 | <https://greenlet.readthedocs.io> |
| h11 | 0.16.0 | MIT License | <https://github.com/python-hyper/h11> |
| httpcore | 1.0.9 | BSD-3-Clause | <https://www.encode.io/httpcore/> |
| httpx | 0.28.1 | BSD License | <https://github.com/encode/httpx> |
| idna | 3.20 | BSD-3-Clause | <https://github.com/kjd/idna> |
| mako | 1.4.3 | MIT | <https://www.makotemplates.org/> |
| markupsafe | 3.0.4 | BSD-3-Clause | <https://github.com/pallets/markupsafe/> |
| opentelemetry-api | 1.45.1 | Apache-2.0 | <https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-api> |
| pydantic | 2.13.5 | MIT | <https://github.com/pydantic/pydantic> |
| pydantic-core | 2.46.5 | MIT | <https://github.com/pydantic> |
| pydantic-settings | 2.15.0 | MIT | <https://github.com/pydantic/pydantic-settings> |
| pyjwt | 2.15.1 | MIT | <https://github.com/jpadilla/pyjwt> |
| python-dotenv | 1.2.4 | BSD-3-Clause | <https://github.com/theskumar/python-dotenv> |
| python-multipart | 0.0.32 | Apache-2.0 | <https://github.com/Kludex/python-multipart> |
| sqlalchemy | 2.1.2 | MIT | <https://www.sqlalchemy.org> |
| starlette | 1.7.0 | BSD-3-Clause | <https://github.com/Kludex/starlette> |
| typing-extensions | 4.16.0 | PSF-2.0 | <https://github.com/python/typing_extensions> |
| typing-inspection | 0.4.4 | MIT | <https://github.com/pydantic/typing-inspection> |
| uvicorn | 0.54.0 | BSD-3-Clause | <https://uvicorn.dev/> |

## Только для разработки и проверок (requirements-dev.lock, в образ не входят)

| Пакет | Версия | Лицензия | Проект |
|---|---|---|---|
| colorama | 0.4.6 | BSD License | <https://github.com/tartley/colorama> |
| iniconfig | 2.3.1 | MIT | <https://github.com/pytest-dev/iniconfig> |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | <https://github.com/pypa/packaging> |
| pluggy | 1.7.0 | MIT License | <https://github.com/pytest-dev/pluggy> |
| pygments | 2.21.0 | BSD-2-Clause | <https://pygments.org> |
| pytest | 9.1.1 | MIT | <https://docs.pytest.org/en/latest/> |
| pytest-asyncio | 1.4.0 | Apache-2.0 | <https://github.com/pytest-dev/pytest-asyncio> |
| ruff | 0.16.10 | MIT | <https://github.com/astral-sh/ruff> |

## Образы и необязательные компоненты

| Компонент | Лицензия | Где используется |
|---|---|---|
| Python 3.13 (образ `python:3.13.16-slim-trixie`) | PSF-2.0 | среда выполнения API, воркера и моков |
| PostgreSQL 17 (образ `postgres:17.11-alpine`) | PostgreSQL | база данных стенда |
| Bruno | MIT | клиент для коллекции `bruno/`; ставится отдельно, в стенд не входит |
| Ollama | MIT | по желанию, профиль `ai` с `OLLAMA_URL`; в стенд не входит |
| Qwen2.5 (open weights) | Apache-2.0 | по желанию, модель для Ollama; веса в репозиторий и образ не входят |

Данные — синтетические, сгенерированы для проекта ([docs/TEST_DATA.md](docs/TEST_DATA.md));
названия компаний и имена людей вымышлены.
