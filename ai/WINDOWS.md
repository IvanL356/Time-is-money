# Запуск на Windows

На хосте нужны **Git for Windows, Python 3.11.8+ и Docker Desktop** с Linux
containers / WSL 2. Python 3.14 подходит: Windows запускает только стандартную
библиотеку установщика. Torch, Transformers, FastAPI и llama.cpp устанавливаются
в закреплённые Linux-образы, поэтому Windows-версии этих библиотек не нужны.

## Одна команда

Из корня Git-репозитория в cmd или PowerShell:

```bat
start-windows.cmd
```

В PowerShell для файла в текущей папке:

```powershell
.\start-windows.cmd
```

Это включает UTF-8, проверяет инструменты и Linux engine Docker, скачивает
проверенные веса и запускает `local-stack.py up --build`. Первой сборке нужны
интернет и время на компиляцию CPU-движка. Откройте:

- Сайт: http://127.0.0.1:18080/
- Тестер AI: http://127.0.0.1:18089/

Дополнительные команды:

```bat
start-windows.cmd doctor
start-windows.cmd smoke
start-windows.cmd down
```

Альтернативный прямой запуск:

```bat
py -X utf8 scripts\windows-stack.py up --build
```

Существующие `.env`, токены, Docker Desktop contexts и настройки Compose не
переписываются. Рабочие данные остаются в Docker volumes после `down`.
`--docker-context NAME` позволяет выбрать отдельный настроенный Linux engine.

Используйте Git checkout, чтобы установщик мог получить закреплённые версии
соседних веток команды. Для нового каталога:

```bat
git clone --branch ai https://github.com/IvanL356/smart-credit-office-for-business.git
cd smart-credit-office-for-business
start-windows.cmd
```

## Ошибка CP1251 со скриншота

`UnicodeDecodeError: 'charmap' codec can't decode byte 0x98` возникал потому,
что `Path.read_text()` выбирал системную CP1251 для UTF-8 HTML. Теперь все
текстовые файлы установщика читаются/пишутся с `encoding="utf-8"`; генерируемые
файлы используют LF, дочерний Python запускается в UTF-8. Менять системную
кодировку Windows или переводить HTML в CP1251 не нужно. Пути с кириллицей
и пробелами поддерживаются; пути в Compose env записываются с `/`.

Если Docker не готов, `doctor` объяснит, что исправить: запустить Docker Desktop,
выбрать Linux containers или установить актуальный Compose. Windows containers
не подходят для Linux-образов этого проекта. Настройки установки Docker:
https://docs.docker.com/desktop/setup/install/windows-install/

## Проверки

```bat
py -m unittest discover -s tests\windows_host -v
```

Проверяются настоящий Git-export в каталоге с кириллицей/пробелами при принудительной
CP1251, сохранение UTF-8 текста и эмодзи, приватных файлов, Docker Desktop context
и определение неподходящего engine. При наличии старого `docker-compose` приоритет получает plugin v2; Compose v1 отклоняется. Workflow
`.github/workflows/windows-launcher.yml` запускает эти проверки на
`windows-latest` с Python 3.11, 3.13 и 3.14, без AI pip-зависимостей на хосте. Отдельный Linux amd64 job собирает Docker-образ AI и проверяет CPU Torch, импорт API и контрольные суммы весов — это окружение Docker Desktop на x64 Windows.

Локально эти проверки выполнены на macOS с принудительной CP1251. Физический
Windows / Docker Desktop здесь не запускался; CI начнёт проверку после публикации
изменений. Сквозной Linux-runtime проверяется отдельно от host-launcher.
