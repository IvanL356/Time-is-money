# Фронтенд для стенда: сборка Vite → статика в nginx. Контекст сборки — папка frontend/,
# конфигурация nginx подключается томом из deploy/nginx.conf (см. docker-compose.yml).
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# Настоящий бэкенд, адреса относительные: /assistant/* и /api проксирует nginx
ENV VITE_ASSISTANT_MOCK=false \
    VITE_ASSISTANT_URL= \
    VITE_API_URL=/api \
    VITE_PUBLIC_URL=http://127.0.0.1:8080
RUN npm run build

FROM nginx:1.29-alpine
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
