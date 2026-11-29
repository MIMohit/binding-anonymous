FROM node:22-alpine
WORKDIR /app
RUN npm init -y >/dev/null 2>&1 \
 && npm install --no-audit --no-fund @trpc/server@10.45.2 zod@3.23.8
COPY server.mjs /app/server.mjs
ENV PORT=3007
CMD ["node", "/app/server.mjs"]
