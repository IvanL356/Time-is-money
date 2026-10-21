# Operations Guide

Документ по эксплуатации проекта: окружения, деплой, CI/CD, мониторинг, troubleshooting. Для разработчиков, DevOps и тех, кто поддерживает прод.

> [!WARNING]
> Этот файл содержит **конфигурацию**, но **не секреты**. Пароли, API-ключи, SSH-ключи и JWT-секреты живут в защищённом хранилище (`.env.local` / менеджер секретов / vault). Если в этом файле появятся реальные секреты - это инцидент безопасности, немедленно ротировать всё.

## 📋 Содержание

- [Окружения](#environments)
- [Топология](#topology)
- [Требования](#requirements)
- [Локальная разработка](#local)
- [Production](#production)
- [Деплой: Vercel](#deploy-vercel)
- [Деплой: Netlify](#deploy-netlify)
- [Деплой: Self-hosted Nginx](#deploy-nginx)
- [CI/CD (GitHub Actions)](#ci-cd)
- [Переменные окружения: полная матрица](#env-matrix)
- [Мониторинг](#monitoring)
- [Бэкапы и восстановление](#backups)
- [Чек-лист перед деплоем](#pre-deploy)

<a id="environments"></a>
## Окружения

| Окружение | Назначение | URL | Ветка | Env-файл |
|---|---|---|---|---|
| **dev** | Локальная разработка | `http://localhost:5173` | любая | `.env.local` |
| **preview** | PR-превью | `*.vercel.app` (динамический) | PR | Vercel env |
| **staging** | Тестирование перед прод | `staging.<domain>` | `develop` | Vercel/Netlify env |
| **prod** | Боевой | `<domain>` | `main` | Vercel/Netlify env или `.env.production` |

<a id="topology"></a>
## Топология

```mermaid
flowchart TB
    User([👤 Пользователь])
    DNS["DNS<br/>(A/CNAME)"]

    subgraph Edge["🌐 CDN / Edge"]
        Vercel["Vercel<br/>или Netlify<br/>или Cloudflare"]
    end

    subgraph Frontend["📦 Frontend"]
        SPA["Vue 3 SPA<br/>(dist/, статика)"]
    end

    subgraph Backend["🖥️ Backend (Python)"]
        API["FastAPI<br/>/assistant/*"]
        ML["ML-модель<br/>(scikit-learn)"]
        LLM["LLM endpoint<br/>(опционально)"]
    end

    subgraph Data["💾 Данные"]
        DB[(PostgreSQL)]
    end

    User -->|HTTPS| DNS
    DNS --> Vercel
    Vercel --> SPA
    SPA -->|proxy /assistant/*| API
    API --> ML
    API -.->|опционально| LLM
    API --> DB

    style Edge fill:#5e35b1,color:#fff
    style Frontend fill:#1e6091,color:#fff
    style Backend fill:#2d6a4f,color:#fff
    style Data fill:#8b5a00,color:#fff
```

**Ключевые моменты:**

- Frontend - **чистая статика** (HTML/JS/CSS). Никакого Node.js-рантайма в проде.
- CDN кэширует ассеты (`*.js`, `*.css`, `*.woff2`) на 1 год (хэши в именах = безопасно).
- `index.html` - **никогда** не кэшируется (там пути к JS-чанкам с хэшем).

<a id="requirements"></a>
## Требования

### Для сборки (CI/CD)

- **Node.js** 20.19+ или 22.12+
- **npm** 10+

<a id="local"></a>
## Локальная разработка

### Запуск

```bash
git clone https://github.com/IvanL356/smart-credit-office-for-business/tree/frontendV1
cd alfa-credit-portal
npm install
cp .env.example .env.local
# отредактировать .env.local - VITE_ASSISTANT_MOCK=true
npm run dev
```

### Что происходит под капотом

- Vite поднимает dev-сервер на `:5173`.
- Proxy: `/api/*` и `/assistant/*` -> `http://127.0.0.1:8000` (если бэкенд запущен).
- `bypass` в proxy пропускает HTML-навигацию мимо прокси (см. `vite.config.ts`).
- SCSS компилируется на лету.
- HMR (горячая замена) работает для `.vue`, `.ts`, `.scss`.

### Остановка

`Ctrl+C` в терминале dev-сервера.

### Полная очистка кэша

Если после обновления видна старая версия или странные ошибки:

```bash
rm -rf node_modules/.vite
rm -rf dist
npm run dev
```

В браузере - `Ctrl+Shift+R` (hard-reload).

<a id="production"></a>
## Production

### Инфраструктура

| Компонент | Провайдер | URL | Управление |
|---|---|---|---|
| **Frontend CDN** | Vercel (или Netlify) | `<domain>` | Git push -> auto-deploy |
| **DNS** | Cloudflare (или registrar) | - | Cloudflare Dashboard |
| **Бэкенд** | Отдельный сервер / PaaS | `api.<domain>` | Отдельный деплой |
| **PostgreSQL** | Managed (Supabase/Neon/RDS) | - | Провайдер |

### Пути на сервере

| Назначение | Путь |
|---|---|
| Проект | `/opt/alfa-credit-portal` |
| `dist/` (статика) | `/var/www/alfa-credit-portal` |
| Nginx-конфиг | `/etc/nginx/sites-available/alfa-credit-portal` |
| SSL-сертификаты | `/etc/letsencrypt/live/<domain>/` |
| Логи Nginx | `/var/log/nginx/alfa-credit-portal-{access,error}.log` |

### Переменные окружения (prod)

Устанавливаются через панель Vercel/Netlify или в `/opt/alfa-credit-portal/.env.production`:

```env
VITE_API_URL=/api
VITE_ASSISTANT_URL=https://api.<domain>
VITE_ASSISTANT_MOCK=false
VITE_ASSISTANT_DEBUG=false
VITE_PUBLIC_URL=https://<domain>
```

> [!WARNING]
> `VITE_*` переменные **встраиваются в JS-бандл** на этапе сборки. Это публичные значения. **Никогда** не класть в `VITE_*` секреты (JWT-секреты, пароли БД). Только URL и флаги.

<a id="deploy-vercel"></a>
## Деплой: Vercel

### Первичная настройка

1. **Импорт репозитория** в Vercel Dashboard -> Add New Project -> Import Git Repository.
2. **Framework Preset**: Vite (определится автоматически).
3. **Build Command**: `npm run build` (по умолчанию).
4. **Output Directory**: `dist` (по умолчанию).
5. **Node.js Version**: 20.x (в Project Settings -> General).
6. **Environment Variables** - добавить все `VITE_*` из `env-matrix`.

### SPA-роутинг

Vercel по умолчанию отдаёт 404 на несуществующие пути. Для SPA нужно перенаправлять всё на `index.html`.

`vercel.json` в корне:

```json
{
    "rewrites": [
        { "source": "/api/(.*)", "destination": "https://api.<domain>/$1" },
        { "source": "/assistant/(.*)", "destination": "https://api.<domain>/assistant/$1" },
        { "source": "/(.*)", "destination": "/index.html" }
    ],
    "headers": [
        {
        "source": "/assets/(.*)",
        "headers": [
            {
                "key": "Cache-Control",
                "value": "public, max-age=31536000, immutable"
            }
        ]
        },
        {
        "source": "/index.html",
        "headers": [
            {
                "key": "Cache-Control",
                "value": "public, max-age=0, must-revalidate"
            }
        ]
        }
    ]
}
```

> [!NOTE]
> Порядок rewrites важен: сначала `/api/*` и `/assistant/*` (уходят на бэкенд), потом всё остальное - на `index.html` (SPA fallback). Если перепутать - API-запросы будут возвращать HTML.

### Деплой

- **Auto**: пуш в `main` -> автоматический деплой.
- **Manual**: `vercel --prod` (через CLI).

### Rollback

Vercel Dashboard -> Deployments -> выбрать старый деплой -> **Promote to Production**.

<a id="deploy-netlify"></a>
## Деплой: Netlify

### Первичная настройка

1. **Import from Git** -> выбрать репозиторий.
2. **Build command**: `npm run build`.
3. **Publish directory**: `dist`.
4. **Node version**: `.nvmrc` в корне с `20` (или `22`).

### SPA-роутинг

`netlify.toml` в корне:

```toml
[build]
    command = "npm run build"
    publish = "dist"

[[redirects]]
    from = "/api/*"
    to = "https://api.<domain>/:splat"
    status = 200
    force = true

[[redirects]]
    from = "/assistant/*"
    to = "https://api.<domain>/assistant/:splat"
    status = 200
    force = true

[[redirects]]
    from = "/*"
    to = "/index.html"
    status = 200

[[headers]]
    for = "/assets/*"
    [headers.values]
        Cache-Control = "public, max-age=31536000, immutable"

[[headers]]
    for = "/index.html"
    [headers.values]
        Cache-Control = "public, max-age=0, must-revalidate"
```

### Rollback

Netlify Dashboard -> Deploys -> выбрать старый -> **Publish deploy**.

<a id="deploy-nginx"></a>
## Деплой: Self-hosted Nginx

### Требования

- Ubuntu 22.04+ или Debian 12+
- Nginx 1.24+
- Certbot (Let's Encrypt)
- 1 CPU / 1 GB RAM достаточно (только статика)

### Установка

```bash
# 1. Клонирование
sudo mkdir -p /opt/alfa-credit-portal
sudo chown $USER:$USER /opt/alfa-credit-portal
git clone https://github.com/IvanL356/smart-credit-office-for-business.git /opt/alfa-credit-portal
cd /opt/alfa-credit-portal

# 2. Сборка
npm ci
cp .env.example .env.production
# секреты в .env.production
npm run build

# 3. Копирование статики
sudo mkdir -p /var/www/alfa-credit-portal
sudo cp -r dist/* /var/www/alfa-credit-portal/
sudo chown -R www-data:www-data /var/www/alfa-credit-portal
```

### Nginx-конфиг

`/etc/nginx/sites-available/alfa-credit-portal`:

```nginx
server {
    listen 80;
    server_name <domain> www.<domain>;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name <domain> www.<domain>;

    ssl_certificate     /etc/letsencrypt/live/<domain>/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/<domain>/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    ssl_ciphers         HIGH:!aNULL:!MD5;

    root /var/www/alfa-credit-portal;
    index index.html;

    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains; preload" always;

    gzip on;
    gzip_types text/plain text/css application/javascript application/json image/svg+xml;
    gzip_min_length 1024;

    location /assets/ {
        expires 1y;
        add_header Cache-Control "public, immutable";
        try_files $uri =404;
    }

    location = /index.html {
        add_header Cache-Control "public, max-age=0, must-revalidate";
    }

    location /api/ {
        proxy_pass https://api.<domain>/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /assistant/ {
        proxy_pass https://api.<domain>/assistant/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # Долгие ответы ассистента
        proxy_read_timeout 200s;
        proxy_send_timeout 200s;
    }

    location / {
        try_files $uri $uri/ /index.html;
    }
}
```

### Активация и SSL

```bash
sudo ln -s /etc/nginx/sites-available/alfa-credit-portal /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx

sudo certbot --nginx -d <domain> -d www.<domain>
```

Автопродление проверяется:

```bash
sudo certbot renew --dry-run
```

### Обновление

`deploy.sh` в корне:

```bash
#!/usr/bin/env bash
set -euo pipefail

cd /opt/alfa-credit-portal

echo "-> git pull"
git pull origin main

echo "-> npm ci"
npm ci

echo "-> build"
npm run build

echo "-> copy"
sudo rsync -av --delete dist/ /var/www/alfa-credit-portal/
sudo chown -R www-data:www-data /var/www/alfa-credit-portal

echo "-> reload nginx"
sudo systemctl reload nginx

echo "deploy complete"
```

```bash
chmod +x deploy.sh
./deploy.sh
```

<a id="ci-cd"></a>
## CI/CD (GitHub Actions)

### `.github/workflows/ci.yml`

```yaml
name: CI

on:
    push:
        branches: [main, develop]
    pull_request:
        branches: [main, develop]

concurrency:
    group: ${{ github.workflow }}-${{ github.ref }}
    cancel-in-progress: true

jobs:
    ci:
        name: Lint, Type-check, Test, Build
        runs-on: ubuntu-latest
        timeout-minutes: 15

        steps:
        - uses: actions/checkout@v4

        - uses: actions/setup-node@v4
            with:
            node-version: 20
            cache: 'npm'

        - name: Install dependencies
            run: npm ci

        - name: Type-check
            run: npm run type-check

        - name: Test
            run: npm test

        - name: Coverage
            run: npm run test:cov
            continue-on-error: true

        - name: Upload coverage
            if: always()
            uses: actions/upload-artifact@v4
            with:
            name: coverage
            path: coverage/
            retention-days: 7

        - name: Build
            run: npm run build
            env:
            VITE_PUBLIC_URL: https://<domain>

        - name: Upload dist
            uses: actions/upload-artifact@v4
            with:
            name: dist
            path: dist/
            retention-days: 7
```

### Что проверяется

| Шаг | Что ловит | Время |
|---|---|---|
| `type-check` | TS-ошибки, несоответствия типов | ~10 сек |
| `test` | Регрессии в логике | ~2 сек |
| `coverage` | Падение покрытия (если настроить threshold) | ~5 сек |
| `build` | Ошибки сборки, циклические импорты, размер бандла | ~15 сек |

### Deploy workflow

Если не Vercel/Netlify auto-deploy:

```yaml
name: Deploy

on:
    push:
        branches: [main]

jobs:
    deploy:
        runs-on: ubuntu-latest
        needs: ci
        steps:
        - uses: actions/checkout@v4
        - uses: actions/setup-node@v4
            with: { node-version: 20, cache: npm }
        - run: npm ci
        - run: npm run build
            env:
            VITE_ASSISTANT_URL: ${{ secrets.VITE_ASSISTANT_URL }}
            VITE_PUBLIC_URL: ${{ secrets.VITE_PUBLIC_URL }}
        - name: Deploy to server
            uses: easingthemes/ssh-deploy@v5
            with:
            SSH_PRIVATE_KEY: ${{ secrets.SSH_DEPLOY_KEY }}
            REMOTE_HOST: ${{ secrets.SSH_HOST }}
            REMOTE_USER: ${{ secrets.SSH_USER }}
            SOURCE: dist/
            TARGET: /var/www/alfa-credit-portal/
```

Секреты (`SSH_DEPLOY_KEY`, `SSH_HOST`, `SSH_USER`) - в `Settings -> Secrets and variables -> Actions`.

<a id="env-matrix"></a>
## Переменные окружения: полная матрица

| Переменная | dev | preview | staging | prod | Комментарий |
|---|:---:|:---:|:---:|:---:|---|
| `VITE_API_URL` | `/api` | `/api` | `/api` | `/api` | Обычно не меняется |
| `VITE_ASSISTANT_URL` | `''` | `''` | `https://staging-api.<domain>` | `https://api.<domain>` | Base URL ассистента |
| `VITE_ASSISTANT_MOCK` | `true` | `true` | `false` | `false` | Mock для UI без бэкенда |
| `VITE_ASSISTANT_DEBUG` | `true` | `false` | `false` | `false` | Debug-логи в консоль |
| `VITE_PUBLIC_URL` | `http://localhost:5173` | `*` | `https://staging.<domain>` | `https://<domain>` | Canonical, OG, sitemap |

### Правила работы с секретами

- **`VITE_*` - публичные.** Не класть туда ничего секретного (встраиваются в бандл).
- **`.env.local`** - в `.gitignore`. Проверка `git status` перед коммитом.
- **CI/CD секреты** - в GitHub Actions Secrets, не в файлах репо.
- **Ротация** - если секрет попал в историю гита: `git filter-repo` + force push + ротация.

<a id="monitoring"></a>
## Мониторинг

### Что мониторим

| Слой | Инструмент | Что смотрим |
|---|---|---|
| **Uptime** | UptimeRobot / Better Stack | 200 на `/<domain>` каждые 5 мин |
| **Errors** | Sentry (в Roadmap) | JS-ошибки в проде |
| **Performance** | Vercel Analytics / `web-vitals` | LCP, FID, CLS |
| **Backend** | Отдельный мониторинг | `/health`, логи FastAPI |
| **Deploy** | Vercel/Netlify уведомления | Успешность сборки |

### Настройка UptimeRobot

1. Sign up -> Add New Monitor.
2. **Type**: HTTP(s).
3. **URL**: `https://<domain>`.
4. **Interval**: 5 минут.
5. **Alert contacts**: email + Telegram (через интеграцию).

<a id="backups"></a>
## Бэкапы и восстановление

### Что бэкапить

| Компонент | Периодичность | Хранение | Где |
|---|---|---|---|
| **Код** | каждый коммит | вечно | GitHub |
| **Env-файлы (prod)** | после изменений | 30 дней | Менеджер секретов (1Password / Vault) |
| **База PostgreSQL** | ежедневно | 30 дней | Managed (Supabase/Neon auto-backup) |
| **Логи** | 30 дней | 90 дней | Панель хостинга / S3 |

<a id="pre-deploy"></a>
## Чек-лист перед деплоем

Перед каждым `git push --set-upstream origin main` в прод - проходиться по списку:

### Код

- [ ] `npm run type-check` - 0 ошибок
- [ ] `npm test` - всё зелёное
- [ ] `npm run build` - собирается
- [ ] `npm run build:analyze` - нет неожиданных тяжёлых чанков
- [ ] Нет `console.log` / `debugger`
- [ ] Нет закомментированного кода
- [ ] Prettier применён (`npx prettier --write "src/**/*.{vue,ts,scss}"`)

### Конфигурация

- [ ] `.env.production` / Vercel env содержит все нужные `VITE_*`
- [ ] `VITE_ASSISTANT_MOCK=false` в prod
- [ ] `VITE_PUBLIC_URL` = правильный домен (для canonical + sitemap)
- [ ] `VITE_ASSISTANT_DEBUG=false` в prod
- [ ] **Секретов нет** в `VITE_*` переменных

### SEO

- [ ] `npm run sitemap` - sitemap.xml пересобран
- [ ] `dist/sitemap.xml` содержит актуальные URL
- [ ] `dist/robots.txt` ссылается на правильный sitemap
- [ ] Проверил `<title>` / `<meta>` на 2-3 страницах в `npm run preview`

### Ручное тестирование

- [ ] Открыл `/` - редирект на `/cabinet/dashboard`
- [ ] Открыл `/cabinet/dashboard` - KPI + графики
- [ ] Сменил компанию - цифры обновились
- [ ] Открыл `/cabinet/products` - офферы + калькулятор + чат
- [ ] Отправил сообщение в чат - получил ответ (mock или real)
- [ ] Открыл `/assistant` - лендинг + чат
- [ ] Проверил `/foo` - 404-страница
- [ ] Мобильная вёрстка (DevTools device mode, iPhone SE)

### После деплоя

- [ ] Prod URL открывается, редирект работает
- [ ] DevTools -> Network -> все чанки загружаются (нет 404)
- [ ] Console - нет красных ошибок
- [ ] VK/Telegram превью ссылки показывает OG-картинку
- [ ] Lighthouse - Performance ≥ 85, SEO ≥ 95

---

## Ссылки

- [README.md](./README.md) - обзор проекта, установка, скрипты
- [ARCHITECTURE.md](./ARCHITECTURE.md) - слои, потоки данных, рецепты

---

_Последнее обновление: 2026-10-21_