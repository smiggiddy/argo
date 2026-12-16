# Hermes Config Notes

Operational notes and non-obvious invariants for the `hermes-agent` deployment.

## Architecture

- **Multiplexed profiles:** One gateway process serves `default` (Telegram + loopback `api_server`) and `family` (Mattermost). `multiplex_profiles: true` **must** be top-level in `hermes-config.yaml` (a nested `gateway.multiplex_profiles` is ignored by `load_gateway_config()`).
- **Direct Kubernetes supervision:** The container bypasses `s6-overlay` and runs `/opt/hermes/bin/hermes gateway run --no-supervise` with `workingDir: /opt/data` and `shareProcessNamespace: true` (the pod `pause` container acts as PID 1 for zombie reaping; note `/usr/bin/tini` in the upstream image is a shim that execs `s6-overlay`'s `/init`).
  - `startupProbe` / `readinessProbe` / `livenessProbe` check `http://127.0.0.1:8642/health` via `exec` (`curl -A kube-probe` so Fluent Bit's `kube-probe` exclusion drops probe access logs from VictoriaLogs).
  - `ensure-deps` handles `pm.sync_venv` (for `exa` + profile plugin deps), `docker_config_migrate.py`, and `skills_sync.py`.
  - `ensure-deps` also installs any missing plugin from its `plugins` list (per profile, at the live catalog pin) and logs `UNDECIDED default plugin: <name> <version>` for each `default: true` entry in the image's `plugin-catalog/` that is in neither `plugins` nor `declined`. Add the name to one list to decide.
  - `plugins.auto_apply: true`: the gateway applies code-only plugin updates (gateway start + every 24h). Updates that add or change Python dependencies are held; run `hermes [-p family] plugins update <name>` and restart.
  - `bootstrap-data` seeds runtime directories and `/opt/data/.no-bundled-skills` (freezes bundled skills).
  - `logs-default` and `logs-family` are Kubernetes native sidecars (`initContainers` with `restartPolicy: Always`) that run GNU `tail -n 0 -F` on each profile's rotating `agent.log` (reusing `nousresearch/hermes-agent` so rotation follows renames cleanly and each profile gets its own container stream in `kubectl logs` / VictoriaLogs).

## Credentials (`secret.yaml`)

All credentials come from OpenBao via two ExternalSecrets mounted under `/etc/hermes`:

| File | ExternalSecret | Read by |
|---|---|---|
| `/etc/hermes/.env` | `hermes-managed-env` | Every profile (shared model provider keys and service URLs only) |
| `/etc/hermes/profiles/default.env` | `hermes-profile-secrets` | `default` profile's `secrets.command` helper |
| `/etc/hermes/profiles/family.env` | `hermes-profile-secrets` | `family` profile's `secrets.command` helper |

- Keep platform tokens and `API_SERVER_KEY` per-profile (never in `hermes-managed-env`). `API_SERVER_KEY` lives only in `default.env`, so `/p/family/...` fails closed on the API server.
- Exception: the Webapp basic-auth keys (`HERMES_DASHBOARD_BASIC_AUTH_*`) live in `hermes-managed-env` because the Webapp sign-in is gateway-wide, not per-profile. Anyone signed in can switch between `default` and `family`.
- OpenBao overrides the PVC `.env` on startup. To rotate or add a key (including home channels), use `bao kv patch` (never `put`), then restart the pod or wait for the hourly refresh.

## Sandboxes (`sandbox-*.yaml`)

Terminal, file, and Python tools execute over SSH in a dedicated sandbox pod per profile (`images/hermes-sandbox`):

| Profile | Sandbox | Network |
|---|---|---|
| `default` | `hermes-sandbox-default` | Public internet only |
| `family` | `hermes-sandbox` | None |

`hermes-config.yaml` pins `terminal.backend: ssh` for every profile so a missing profile setting fails closed instead of running locally in the Hermes pod. SSH keys and certificates are issued by OpenBao (24h TTL, renewed hourly).

## Non-obvious config invariants

- **Honcho memory provider stays per-profile:** Keep `memory.provider: honcho` in each profile's PVC `config.yaml` rather than managed `hermes-config.yaml`. Upstream `pm/plugins_state.py` only reads `<home>/config.yaml` during dependency discovery (NousResearch/hermes-agent#161959), so a managed-only setting causes `ensure-deps` to build a venv without `honcho-ai`.
- **Auxiliary model overrides:** `auxiliary.<task>.base_url` requires `provider: "custom"` (or `api_key`); a bare `base_url` + `model` falls through to the main provider.
- **Model picker rows:** `/model` discovers providers from env vars and `providers:` blocks (`providers:` entries for custom endpoints, including `smig-mbp` for the llama-server on smig-mbp-llm; `OLLAMA_API_KEY=none` in `secret.yaml` enables the Ollama Cloud row).
- **Platform keys:** `platforms.mattermost.gateway_restart_notification: false` must be under top-level `platforms:`, not `display.platforms:`.

## PVC wipe / new-profile checklist

These per-profile settings live on the PVC (`config.yaml`) because `/etc/hermes/config.yaml` overlays all profiles:

1. Create the secondary profile:
   `hermes profile create family`
2. Wire each profile's secret helper (`default` and `family`):
   ```bash
   hermes [-p family] config set secrets.command.command "cat /etc/hermes/profiles/<profile>.env"
   hermes [-p family] config set secrets.command.enabled true
   hermes [-p family] config set secrets.command.override_existing true
   ```
3. Scope platforms per profile:
   - `default`: `hermes config set platforms.mattermost.enabled false`
   - `family`: `hermes -p family config set platforms.telegram.enabled false` and configure `platforms.mattermost` (`enabled: true`, `extra.url`, `extra.reply_mode`).
4. Point each profile at its SSH sandbox:
   ```bash
   hermes [-p family] config set terminal.ssh_host <sandbox-service>
   hermes [-p family] config set terminal.ssh_key /etc/hermes/profiles/<profile>_ssh_key
   ```
5. Enable Honcho memory per profile (`ensure-deps` installs the plugin):
   ```bash
   hermes [-p family] config set memory.provider honcho
   ```
