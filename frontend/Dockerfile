FROM node:22-bookworm-slim
WORKDIR /app
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG NEXT_PUBLIC_API_BASE_URL
ARG NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY
ARG NEXT_PUBLIC_CONTACT_HREF
ENV NEXT_PUBLIC_USE_MOCK=false NEXT_TELEMETRY_DISABLED=1
RUN npm run build
RUN chown -R node:node .next
USER node
CMD ["npm","run","start"]
