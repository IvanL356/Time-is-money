# Сайт кредитного кабинета: сборка фронтенда (frontend/) и nginx, который отдаёт его и проксирует
# API бэкенда. Контекст сборки — папка фронтенда; конфиг nginx — из контекста web-config
# (docker/web рядом с этим файлом), см. docker-compose.yml в корне
FROM node:22.12-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# Сразу vite build, без vue-tsc: проверка типов — забота репозитория фронтенда, а не стенда
RUN node scripts/generate-sitemap.mjs && npx vite build

FROM nginx:1.29-alpine@sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de
COPY --from=web-config nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
