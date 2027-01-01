FROM node:24-bookworm-slim AS dashboard
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1 API_ORIGIN=http://backend:8000
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run lint && npm run typecheck && npm test && npm run build
CMD ["npm","start","--","-H","0.0.0.0"]

FROM dashboard AS browser
RUN npx playwright install --with-deps chromium

FROM dashboard AS local
USER node
