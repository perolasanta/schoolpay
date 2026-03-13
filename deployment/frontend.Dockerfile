# school-dashboard/Dockerfile
#
# Stage 1: builds the React app with Vite
# Stage 2: serves the static files with nginx:alpine
#
# Final image is ~25MB

# ── Stage 1: build ───────────────────────────────────────────
FROM node:20-alpine AS builder

WORKDIR /build

# Install deps first (layer cache)
COPY school-dashboard/package.json school-dashboard/package-lock.json ./
RUN npm ci --silent

# Copy source and build
COPY school-dashboard/ ./

# VITE_API_URL is baked in at build time.
# Passed as --build-arg from docker-compose / GitHub Actions.
ARG VITE_API_URL
ENV VITE_API_URL=$VITE_API_URL

RUN npm run build
# Output is in /build/dist


# ── Stage 2: serve ───────────────────────────────────────────
FROM nginx:alpine AS runtime

# Remove default nginx config
RUN rm /etc/nginx/conf.d/default.conf

# SPA routing config — all routes serve index.html
COPY deployment/nginx-spa.conf /etc/nginx/conf.d/app.conf

# Copy built assets
COPY --from=builder /build/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD wget -qO- http://localhost:80/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
