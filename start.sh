#!/usr/bin/env bash
set -euo pipefail

if ! command -v doctl >/dev/null 2>&1; then
  DOCTL_VERSION="${DOCTL_VERSION:-1.146.0}"
  INSTALL_DIR="${HOME}/.local/bin"
  mkdir -p "${INSTALL_DIR}"
  curl -fsSL "https://github.com/digitalocean/doctl/releases/download/v${DOCTL_VERSION}/doctl-${DOCTL_VERSION}-linux-amd64.tar.gz" \
    | tar -xz -C /tmp
  mv /tmp/doctl "${INSTALL_DIR}/doctl"
  chmod +x "${INSTALL_DIR}/doctl"
fi

export PATH="${HOME}/.local/bin:${PATH}"
exec python bot.py
