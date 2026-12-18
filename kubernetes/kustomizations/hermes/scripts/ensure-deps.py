from pathlib import Path
import json, re, subprocess, sys

sys.path.insert(0, "/opt/hermes")
import pm
from pm.install import venv_is_current
extras = ["exa", "parallel-web"]
if venv_is_current(extras=extras, project_root=Path("/opt/hermes")):
    print("dependencies current")
else:
    pm.sync_venv(extras, explicit=True)

# Mirror the non-root-safe stage2 boot hooks since the main container bypasses s6.
if Path("/opt/data/config.yaml").is_file():
    r = subprocess.run([sys.executable, "/opt/hermes/scripts/docker_config_migrate.py"])
    if r.returncode != 0:
        print(f"warning: docker_config_migrate.py exited {r.returncode}", file=sys.stderr)
if Path("/opt/hermes/skills").is_dir():
    r = subprocess.run([sys.executable, "/opt/hermes/tools/skills_sync.py"])
    if r.returncode != 0:
        print(f"warning: skills_sync.py exited {r.returncode}", file=sys.stderr)

plugins = {"default": ["hermes-mobile-app-connector", "honcho"], "family": ["honcho"], "smigz": ["hermes-mobile-app-connector"]}
declined = []

def hermes(profile, *args, **kw):
    cmd = ["/opt/hermes/bin/hermes"] + (["-p", profile] if profile != "default" else []) + list(args)
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, text=True, **kw)

def leaves(node, path=()):
    if isinstance(node, dict):
        return {k: v for key, child in node.items() for k, v in leaves(child, (*path, key)).items()}
    return {".".join(path): node if isinstance(node, str) else json.dumps(node)}

if not Path("/opt/data/profiles/smigz").is_dir():
    hermes("default", "profile", "create", "smigz", "--no-alias", "--no-skills")

for profile in plugins:
    home = Path("/opt/data") if profile == "default" else Path("/opt/data/profiles") / profile
    if not home.is_dir():
        print(f"warning: {profile}: profile missing, config not applied", file=sys.stderr)
        continue
    wanted = leaves(json.loads(Path(f"/etc/hermes/profiles/{profile}.json").read_text()))
    state = home / ".applied-profile-config.json"
    applied = json.loads(state.read_text()) if state.is_file() else {}
    changes = [("unset", key) for key in applied if key not in wanted]
    changes += [("set", key, value) for key, value in wanted.items() if applied.get(key) != value]
    failed = [c[1] for c in changes if hermes(profile, "config", *c, stdout=subprocess.DEVNULL).returncode != 0]
    if failed:
        print(f"warning: {profile}: config not applied: {', '.join(failed)}", file=sys.stderr)
    elif changes:
        state.write_text(json.dumps(wanted, indent=2))
        print(f"{profile}: profile config applied")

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
