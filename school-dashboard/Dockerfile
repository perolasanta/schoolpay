# school-dashboard/Dockerfile
#
# Stage 1 (builder): installs node_modules, runs vite build → /build/dist
# Stage 2 (runtime): nginx:alpine serves /dist — final image ~25MB

# ── Stage 1: build ───────────────────────────────────────────
FROM node:20-alpine AS builder

WORKDIR /build

# Install deps first (cached unless package.json changes)
COPY package.json package-lock.json ./
RUN npm ci --silent

COPY . .

# VITE_API_URL is baked into the JS bundle at build time.
# Passed via --build-arg in docker-compose / GitHub Actions.
ARG VITE_API_URL
ENV VITE_API_URL=$VITE_API_URL

RUN npm run build
# Output: /build/dist


# ── Stage 2: serve ───────────────────────────────────────────
FROM nginx:alpine AS runtime

# Install curl first so it's available for the health check
RUN apk add --no-cache curl
# Remove default nginx site
RUN rm /etc/nginx/conf.d/default.conf

# SPA routing — all paths serve index.html
COPY nginx-spa.conf /etc/nginx/conf.d/app.conf

COPY --from=builder /build/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -f http://localhost:80/ || exit 1


CMD ["nginx", "-g", "daemon off;"]


