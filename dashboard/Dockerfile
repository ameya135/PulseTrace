FROM node:20-alpine AS builder
WORKDIR /app
# Must match api service PULSETRACE_API_KEY in docker-compose (default pulsetrace-local-dev).
ARG VITE_PULSETRACE_API_KEY=
ENV VITE_PULSETRACE_API_KEY=$VITE_PULSETRACE_API_KEY
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 3000
