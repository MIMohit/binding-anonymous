# W24: build the PR #2630 SDK from source (untrusted clone, built only in Docker) and run a
# minimal MCP server on its real `requireDpopAuth`. Build context is a staging tree assembled by
# build.sh: the SDK source + examples/w24-dpop (our server) + fix.diff.
FROM node:24-slim
ENV CI=1
RUN apt-get update && apt-get install -y --no-install-recommends patch \
    && rm -rf /var/lib/apt/lists/*
RUN corepack enable && corepack prepare pnpm@10.26.1 --activate
WORKDIR /repo
COPY . /repo
ARG APPLY_FIX=0
RUN if [ "$APPLY_FIX" = "1" ]; then echo "APPLYING FIX" && patch -p1 < /repo/fix.diff; else echo "BASELINE (no fix)"; fi
# --ignore-scripts: the repo's root `prepare` runs lefthook (needs git) and some examples pull
# native postinstalls we don't need; the packages we build (core/server/express) are pure TS via
# tsdown/rolldown, whose native binary is an optional dep (not a postinstall).
RUN pnpm install --no-frozen-lockfile --ignore-scripts
# Build only the packages the server needs (topological order handled by pnpm).
RUN pnpm --filter @modelcontextprotocol/core \
         --filter @modelcontextprotocol/core-internal \
         --filter @modelcontextprotocol/server \
         --filter @modelcontextprotocol/express build
WORKDIR /repo/examples/w24-dpop
ENV HOST=0.0.0.0 PORT=3001 FIX_MODE=off AS_PUB_JWK=/keys/as_pub.jwk
EXPOSE 3001
CMD ["node","server.mjs"]
