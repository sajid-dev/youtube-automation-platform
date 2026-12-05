# Operator web application (Next.js). Interface only: reads PostgreSQL as the read-only role
# `ytauto_web` and changes data only through authenticated n8n `ui-` webhooks (constitution XII).
FROM node:24.23.0-alpine3.24 AS base
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /app

# --- dependencies from the committed lockfile ---
FROM base AS deps
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# --- test stage: `docker build --target test web/` runs lint, typecheck and unit tests ---
FROM deps AS test
COPY . .
RUN npm run lint && npm run typecheck && npm test

# --- production build ---
FROM deps AS build
COPY . .
RUN npm run build

# --- runtime: standalone server, non-root ---
FROM base AS runtime
ENV NODE_ENV=production \
    HOSTNAME=0.0.0.0 \
    PORT=3000
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
# Password hashing helper for scripts/set-web-password.sh (Node runs the TypeScript directly).
COPY --chown=node:node src/server/password.ts ./src/server/password.ts
COPY --chown=node:node scripts/hash-password.ts ./scripts/hash-password.ts
USER node
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:3000/api/health',{signal:AbortSignal.timeout(4000)}).then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", "server.js"]
