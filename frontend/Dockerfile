# BE-7: dashboard image. Build stage compiles the Vite app; nginx serves it and proxies /api to the
# backend service, so the browser talks to one origin (no CORS).
#   docker build -t ai-email-frontend frontend
FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# VITE_* values are baked into the bundle at build time (DASHBOARD.md). Defaults = real API via
# the nginx proxy below. Pass --build-arg VITE_USE_MOCKS=true for a mock-only image.
ARG VITE_API_BASE_URL=/api/v1
ARG VITE_USE_MOCKS=false
# Only when the backend sets API_KEY. It ends up in the JS bundle: local/demo use only.
ARG VITE_API_KEY=
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL VITE_USE_MOCKS=$VITE_USE_MOCKS VITE_API_KEY=$VITE_API_KEY
RUN npm run build

FROM nginx:1.29-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
