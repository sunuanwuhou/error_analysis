#!/usr/bin/env bash
set -euo pipefail
ROOT=/mnt/e/IdeaProject/git/xingce_v3_lab/frontend
mkdir -p "$ROOT/dist"
docker run --rm \
  -v "$ROOT:/src:ro" \
  -v "$ROOT/dist:/out" \
  node:20-bookworm \
  bash -lc '
    set -euo pipefail
    mkdir -p /app
    # 只拷构建所需，避开宿主机被锁的 node_modules
    cp -a /src/package.json /src/package-lock.json /src/index.html /src/vite.config.ts /app/ 2>/dev/null || true
    cp -a /src/tsconfig.json /src/tsconfig.app.json /src/tsconfig.node.json /app/ 2>/dev/null || true
    cp -a /src/src /app/src
    if [ -d /src/public ]; then cp -a /src/public /app/public; fi
    cd /app
    npm ci
    npm run build
    rm -rf /out/*
    cp -a dist/. /out/
    echo BUILD_OK
  '
ls -la "$ROOT/dist/assets"/HubPage* | head
