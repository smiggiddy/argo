from pathlib import Path
import json, re, subprocess, sys

# Mirror the non-root-safe stage2 boot hooks since the main container bypasses s6.
if Path("/opt/data/config.yaml").is_file():
    r = subprocess.run([sys.executable, "/opt/hermes/scripts/docker_config_migrate.py"])
    if r.returncode != 0:
        print(f"warning: docker_config_migrate.py exited {r.returncode}", file=sys.stderr)

sys.path.insert(0, "/opt/hermes")
import pm
from pm.extras import extra_supported
from pm.install import venv_is_current
from pm.lock import Facts
from pm.paths import facts_path

root = Path("/opt/hermes")
# Pull supported extras from the image's baked baseline (filtering out platform/Python-gated
# extras like neutts that pm.recovery.refresh_dependencies currently fails to skip on Python 3.14),
# and fail loudly via pm.sync_venv rather than silently falling back without plugin deps.
shipped = (Facts(facts_path()).get("venv") or {}).get("extras") or []
extras = sorted({e for e in shipped if extra_supported(e, importable=lambda _: False)} | {"exa", "parallel-web"})
if venv_is_current(extras=extras, project_root=root):
    print("dependencies current", flush=True)
else:
    pm.sync_venv(extras, explicit=True)

if Path("/opt/hermes/skills").is_dir():
    r = subprocess.run([sys.executable, "/opt/hermes/tools/skills_sync.py"])
    if r.returncode != 0:
        print(f"warning: skills_sync.py exited {r.returncode}", file=sys.stderr)

plugins = {"default": ["hermes-mobile-app-connector", "honcho"], "family": ["honcho"], "smigz": ["hermes-mobile-app-connector"]}
declined = []

def hermes(profile, *args, **kw):
    cmd = ["/opt/hermes/bin/hermes"] + (["-p", profile] if profile != "default" else []) + list(args)
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, text=True, **kw)

if not Path("/opt/data/profiles/smigz").is_dir():
    hermes("default", "profile", "create", "smigz", "--no-alias", "--no-skills")

for profile in plugins:
    home = Path("/opt/data") if profile == "default" else Path("/opt/data/profiles") / profile
    if not home.is_dir():
        print(f"warning: {profile}: profile missing, config not applied", file=sys.stderr)
        continue
    wanted = json.loads(Path(f"/etc/hermes/profiles/{profile}.json").read_text())
    state = home / ".applied-profile-sections.json"
    applied = json.loads(state.read_text()) if state.is_file() else {}
    changes = [("unset", section) for section in applied if section not in wanted]
    changes += [("set", "--force", section, json.dumps(value)) for section, value in wanted.items() if applied.get(section) != value]
    print(f"{profile}: {len(changes)} config sections to apply", flush=True)
    failed = False
    for change in changes:
        section = change[1] if change[0] == "unset" else change[2]
        r = hermes(profile, "config", *change, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print(f"{profile}: {change[0]} {section}: {'ok' if r.returncode == 0 else 'FAILED'}", flush=True)
        if r.returncode != 0:
            failed = True
            print(r.stdout, file=sys.stderr, flush=True)
    if changes and not failed:
        state.write_text(json.dumps(wanted, indent=2))

for profile, names in plugins.items():
    if not names:
        continue
    r = hermes(profile, "plugins", "list", "--json", capture_output=True)
    try:
        installed = {p["name"] for p in json.loads(r.stdout)}
    except (ValueError, KeyError, TypeError):
        print(f"warning: {profile}: could not list plugins (exit {r.returncode})", file=sys.stderr)
        continue
    for name in names:
        if name in installed:
            continue
        try:
            rc = hermes(profile, "plugins", "install", name, "--yes-deps", "--enable", timeout=900).returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
        if rc != 0:
            print(f"warning: {profile}: install {name} failed ({rc})", file=sys.stderr)

decided = {n for names in plugins.values() for n in names} | set(declined)
for entry in sorted(Path("/opt/hermes/plugin-catalog").glob("*.yaml")):
    text = entry.read_text()
    if not re.search(r"(?m)^default:\s*true\s*$", text):
        continue
    m = re.search(r"(?m)^name:\s*(\S+)", text)
    name = m.group(1) if m else entry.stem
    if name not in decided:
        v = re.search(r"(?m)^version:\s*\"?([^\"\s]+)", text)
        print(f"UNDECIDED default plugin: {name} {v.group(1) if v else ''}".rstrip(), file=sys.stderr)
