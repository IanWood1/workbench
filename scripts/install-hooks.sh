#!/usr/bin/env bash
# Keep hook tools separate from the project and review environments.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
common="$(git rev-parse --path-format=absolute --git-common-dir)"
tools="$common/workbench-hooks"
push_launcher='#!/bin/sh
exec python3 scripts/check-publication.py --pre-push'

if git config --get core.hooksPath >/dev/null; then
  echo "A custom core.hooksPath is active. Check it before installing hooks." >&2
  exit 1
fi
message_launcher='#!/bin/sh
exec python3 scripts/check-publication.py --commit-msg "$1"'
for name in pre-push commit-msg; do
  hook="$common/hooks/$name"
  launcher="$push_launcher"
  [[ "$name" != commit-msg ]] || launcher="$message_launcher"
  if [[ -e "$hook" || -L "$hook" ]]; then
    if [[ ! -f "$hook" || -L "$hook" || "$(cat "$hook")" != "$launcher" ]]; then
      echo "Existing $name hook. Integrate the publication check manually." >&2
      exit 1
    fi
  fi
done

version=8.30.1
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)
    platform=linux_x64
    sha=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
    ;;
  Linux-aarch64 | Linux-arm64)
    platform=linux_arm64
    sha=e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080
    ;;
  Darwin-x86_64)
    platform=darwin_x64
    sha=dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709
    ;;
  Darwin-arm64)
    platform=darwin_arm64
    sha=b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5
    ;;
  *)
    echo "Unsupported Gitleaks platform: $(uname -sm)" >&2
    exit 1
    ;;
esac

if [[ ! -x "$tools/bin/python" ]]; then
  if command -v uv >/dev/null; then
    uv venv --python python3 "$tools"
  else
    python3 -m venv "$tools"
  fi
fi
if command -v uv >/dev/null; then
  uv pip install --python "$tools/bin/python" pre-commit==4.7.0
else
  "$tools/bin/python" -m pip install pre-commit==4.7.0
fi

if [[ ! -x "$tools/bin/gitleaks" || "$("$tools/bin/gitleaks" version)" != "$version" ]]; then
  temp="$(mktemp -d "$tools/download.XXXXXXXX")"
  trap 'rm -rf -- "$temp"' EXIT
  curl --fail --silent --show-error --location --retry 3 --output "$temp/release.tar.gz" \
    "https://github.com/gitleaks/gitleaks/releases/download/v$version/gitleaks_${version}_$platform.tar.gz"
  python3 - "$temp/release.tar.gz" "$sha" <<'PY'
import hashlib
from pathlib import Path
import sys

if hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != sys.argv[2]:
    sys.exit("Gitleaks archive failed checksum verification")
PY
  tar -xzf "$temp/release.tar.gz" -C "$temp" gitleaks
  mv "$temp/gitleaks" "$tools/bin/gitleaks"
fi

"$tools/bin/pre-commit" install --hook-type pre-commit
for name in pre-push commit-msg; do
  hook="$common/hooks/$name"
  launcher="$push_launcher"
  [[ "$name" != commit-msg ]] || launcher="$message_launcher"
  if [[ ! -e "$hook" ]]; then
    (set -C; printf '%s\n' "$launcher" > "$hook")
  fi
  chmod +x "$hook"
  echo "Publication check installed at $hook"
done
