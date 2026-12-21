#!/usr/bin/env bash
set -euo pipefail

dir=kubernetes/kustomizations/searxng
runtime=${CONTAINER_RUNTIME:-docker}
work=$(mktemp -d)
name=searxng-check-$$
trap '$runtime rm -f "$name" >/dev/null 2>&1 || true; rm -rf "$work"' EXIT

image=$(kubectl kustomize "$dir" | awk '/image: .*searxng/ {print $2; exit}')
sed -E 's/\{\{ *\.[a-z_]+ *\}\}/ci-placeholder/g' "$dir/settings.yml.tpl" > "$work/settings.yml"
chmod -R a+rX "$work"

echo "image: $image"
$runtime run -d --name "$name" -p 127.0.0.1:18080:8080 \
  -v "$work:/etc/searxng-settings:ro" \
  -e SEARXNG_SETTINGS_PATH=/etc/searxng-settings/settings.yml \
  "$image" >/dev/null

for _ in $(seq 60); do
  $runtime logs "$name" 2>&1 | grep -q 'Started worker' && break
  if [ "$($runtime inspect -f '{{.State.Running}}' "$name")" != true ]; then break; fi
  sleep 2
done

curl -fsS -o /dev/null http://127.0.0.1:18080/healthz || { $runtime logs "$name"; echo "::error::searxng did not become healthy"; exit 1; }

logs=$($runtime logs "$name" 2>&1)
if errors=$(grep -E 'ERROR:searx' <<<"$logs" | grep -v 'searx.botdetection'); then
  echo "$errors"
  echo "::error::searxng logged errors while loading settings"
  exit 1
fi
echo "searxng loaded settings with no errors"
