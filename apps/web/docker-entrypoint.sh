#!/bin/sh
set -e

# Fix permissions on .next volume (created by Docker as root)
if [ -d "/monorepo/apps/web/.next" ]; then
  echo "Fixing permissions on /monorepo/apps/web/.next volume..."
  chown -R node:node /monorepo/apps/web/.next
fi

# Fix permissions on node_modules volume (created by Docker as root)
if [ -d "/monorepo/apps/web/node_modules" ]; then
  echo "Fixing permissions on /monorepo/apps/web/node_modules volume..."
  chown -R node:node /monorepo/apps/web/node_modules
fi

# The app volume survives recreation, but its links target root node_modules.
# Check every direct dependency against the mounted workspace lock, not two samples.
dependencies_ready() {
  su-exec node node /monorepo/apps/web/scripts/check-installed-lockfile.mjs
}

dependency_error() {
  echo "Development dependencies do not match the app. Rebuild the web image:" >&2
  echo "docker compose -f docker-compose.dev.yml up -d --build --no-deps web" >&2
  exit 1
}

if [ ! -f "/monorepo/apps/web/node_modules/.pnpm-workspace-state-v1.json" ] || ! dependencies_ready; then
  echo "Installing development dependencies from the workspace lockfile..."
  # Compose mounts the workspace inputs read-only. Installation can repair the
  # disposable dependency tree, never rewrite the person's manifests or lockfile.
  if ! (cd /monorepo && CI=true su-exec node pnpm install --filter @lia-assistant/web... --frozen-lockfile --store-dir /monorepo/.pnpm-store); then
    dependency_error
  fi
  if ! dependencies_ready; then
    dependency_error
  fi
fi

# Switch to node user and execute command
exec su-exec node "$@"
