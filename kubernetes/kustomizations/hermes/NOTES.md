# Hermes Config Notes

## Layout

- One gateway process serves every profile. `multiplex_profiles: true` must stay top-level in `hermes-config.yaml`.
- `hermes-config.yaml` overrides every profile, so only put settings there that all profiles share.
- `profile-local.yaml` (`default`, `family`) and `profile-smigz.yaml` hold per-profile settings. `ensure-deps` merges them into each profile's `config.yaml` at startup; removing a key from the file does not remove it from the profile.
- The container bypasses `s6-overlay`, so `scripts/ensure-deps.py` runs the upstream boot hooks.
- `ensure-deps` installs missing plugins from its `plugins` list and logs `UNDECIDED default plugin` for new upstream defaults. Add those to `plugins` or `declined`.
- Plugin updates that change Python dependencies are held. Run `hermes [-p <profile>] plugins update <name>` and restart.

## Profiles

| Profile | Sandbox | Sandbox network |
|---|---|---|
| `default` | `hermes-sandbox-default` | Public internet only |
| `family` | `hermes-sandbox` | None |
| `smigz` | `hermes-sandbox-smigz` | Public internet only |

`terminal.backend: ssh` is pinned for all profiles so a missing setting fails closed instead of running in the Hermes pod.

## Credentials

- Shared keys go in `hermes-managed-env`. Platform tokens and `API_SERVER_KEY` stay per-profile.
- The webapp sign-in is gateway-wide: anyone signed in can use every profile.
- Add or rotate keys with `bao kv patch` (never `put`), then restart the pod.

## Gotchas

- Set `memory.provider` per profile, not in `hermes-config.yaml`, or its dependencies are not installed (NousResearch/hermes-agent#161959).
- `auxiliary.<task>.base_url` needs `provider: "custom"` or an `api_key`; otherwise the main provider is used.
- `platforms.mattermost.gateway_restart_notification` belongs under top-level `platforms:`, not `display.platforms:`.

## After a PVC wipe

`smigz` is created and configured from git, except Honcho: run `hermes -p smigz memory setup honcho` and give it its own workspace.

For `default` and `family`:

1. `hermes profile create family`, then restart the pod to apply its model settings.
2. For each profile:
   ```bash
   hermes [-p family] config set secrets.command.command "cat /etc/hermes/profiles/<profile>.env"
   hermes [-p family] config set secrets.command.enabled true
   hermes [-p family] config set secrets.command.override_existing true
   hermes [-p family] config set terminal.ssh_host <sandbox-service>
   hermes [-p family] config set terminal.ssh_key /etc/hermes/profiles/<profile>_ssh_key
   hermes [-p family] config set memory.provider honcho
   ```
3. Disable `platforms.mattermost` on `default` and `platforms.telegram` on `family`, then configure `platforms.mattermost` on `family` (`enabled`, `extra.url`, `extra.reply_mode`).
4. Restart the pod.
