FROM node:22-alpine
WORKDIR /app
RUN npm init -y >/dev/null 2>&1 \
 && npm install --no-audit --no-fund graphql@16.9.0 graphql-yoga@5.10.11
COPY server.mjs /app/server.mjs
ENV PORT=3003
CMD ["node", "/app/server.mjs"]
