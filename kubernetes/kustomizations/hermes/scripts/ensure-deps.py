from pathlib import Path
import json, os, re, shutil, subprocess, sys
import yaml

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

plugins = {"default": ["hermes-mobile-app-connector", "honcho"], "family": ["honcho"], "smigz": ["hermes-mobile-app-connector", "honcho"]}
declined = []

def hermes(profile, *args, **kw):
    cmd = ["/opt/hermes/bin/hermes"] + (["-p", profile] if profile != "default" else []) + list(args)
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, text=True, **kw)

def merge(base, overlay):
    if not (isinstance(base, dict) and isinstance(overlay, dict)):
        return overlay
    return {**base, **{k: merge(base.get(k), v) for k, v in overlay.items()}}

if not Path("/opt/data/profiles/smigz").is_dir():
    hermes("default", "profile", "create", "smigz", "--no-alias", "--no-skills")

for profile in plugins:
    home = Path("/opt/data") if profile == "default" else Path("/opt/data/profiles") / profile
    if not home.is_dir():
        print(f"warning: {profile}: profile missing, config not applied", file=sys.stderr)
        continue
    config = home / "config.yaml"
    current = (yaml.safe_load(config.read_text()) or {}) if config.is_file() else {}
    wanted = merge(current, yaml.safe_load(Path(f"/etc/hermes/profiles/{profile}.yaml").read_text()))
    if wanted == current:
        continue
    tmp = config.with_name("config.yaml.tmp")
    tmp.write_text(yaml.safe_dump(wanted, sort_keys=False, allow_unicode=True))
    tmp.chmod(0o600)
    if config.is_file():
        shutil.copymode(config, tmp)
    os.replace(tmp, config)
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
