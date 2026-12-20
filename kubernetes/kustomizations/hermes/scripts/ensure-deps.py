from pathlib import Path
import json, os, re, subprocess, sys, time

t0 = time.monotonic()

def log(msg, *, err=False):
    print(f"[{time.monotonic() - t0:6.1f}s] {msg}", file=sys.stderr if err else sys.stdout, flush=True)

# Mirror the non-root-safe stage2 boot hooks since the main container bypasses s6.
if Path("/opt/data/config.yaml").is_file():
    log("migrating config")
    r = subprocess.run([sys.executable, "/opt/hermes/scripts/docker_config_migrate.py"])
    if r.returncode != 0:
        log(f"warning: docker_config_migrate.py exited {r.returncode}", err=True)

log("checking dependencies")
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
    log("dependencies current")
else:
    log("syncing dependencies")
    pm.sync_venv(extras, explicit=True)

if Path("/opt/hermes/skills").is_dir():
    log("syncing bundled skills")
    r = subprocess.run([sys.executable, "/opt/hermes/tools/skills_sync.py"])
    if r.returncode != 0:
        log(f"warning: skills_sync.py exited {r.returncode}", err=True)

plugins = {"default": ["hermes-mobile-app-connector", "honcho"], "family": ["honcho"], "smigz": ["hermes-mobile-app-connector"]}
declined = []

def profile_home(profile):
    return Path("/opt/data") if profile == "default" else Path("/opt/data/profiles") / profile

def hermes(profile, *args, **kw):
    cmd = ["/opt/hermes/bin/hermes"] + (["-p", profile] if profile != "default" else []) + list(args)
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, text=True, **kw)

if not Path("/opt/data/profiles/smigz").is_dir():
    log("creating smigz profile")
    hermes("default", "profile", "create", "smigz", "--no-alias", "--no-skills")

APPLY_CONFIG_SCRIPT = """
import contextlib, io, json, sys
sys.path.insert(0, "/opt/hermes")
from hermes_cli.config import set_config_value, unset_config_value

profile, changes = json.load(sys.stdin)
failed = False
for op, section, value in changes:
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            if op == "unset":
                unset_config_value(section)
            else:
                set_config_value(section, json.dumps(value), force=True)
        print(f"{profile}: {op} {section}: ok", flush=True)
    except (SystemExit, RuntimeError) as exc:
        failed = True
        print(f"{profile}: {op} {section}: FAILED", flush=True)
        out = buf.getvalue().strip()
        if out:
            print(out, file=sys.stderr, flush=True)
        elif str(exc):
            print(exc, file=sys.stderr, flush=True)
sys.exit(1 if failed else 0)
"""

log("applying profile configs")
for profile in plugins:
    home = profile_home(profile)
    if not home.is_dir():
        log(f"warning: {profile}: profile missing, config not applied", err=True)
        continue
    wanted = json.loads(Path(f"/etc/hermes/profiles/{profile}.json").read_text())
    state = home / ".applied-profile-sections.json"
    applied = json.loads(state.read_text()) if state.is_file() else {}
    changes = [("unset", section, None) for section in applied if section not in wanted]
    changes += [("set", section, value) for section, value in wanted.items() if applied.get(section) != value]
    log(f"{profile}: {len(changes)} config sections to apply")
    if not changes:
        continue
    r = subprocess.run(
        [sys.executable, "-c", APPLY_CONFIG_SCRIPT],
        input=json.dumps([profile, changes]),
        env={**os.environ, "HERMES_HOME": str(home)},
        text=True,
    )
    if r.returncode == 0:
        state.write_text(json.dumps(wanted, indent=2))
    else:
        log(f"warning: {profile}: config apply failed (exit {r.returncode})", err=True)

log("checking plugins")
for profile, names in plugins.items():
    if not names:
        continue
    home = profile_home(profile)
    if not home.is_dir():
        log(f"warning: {profile}: profile missing, plugins not checked", err=True)
        continue
    missing = [n for n in names if not (home / "plugins" / n / "plugin.yaml").is_file()]
    if not missing:
        log(f"{profile}: plugins present ({', '.join(names)})")
        continue
    for name in missing:
        log(f"{profile}: installing plugin {name}")
        try:
            rc = hermes(profile, "plugins", "install", name, "--yes-deps", "--enable", timeout=900).returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
        if rc != 0:
            log(f"warning: {profile}: install {name} failed ({rc})", err=True)

log("checking default plugin catalog")
decided = {n for names in plugins.values() for n in names} | set(declined)
for entry in sorted(Path("/opt/hermes/plugin-catalog").glob("*.yaml")):
    text = entry.read_text()
    if not re.search(r"(?m)^default:\s*true\s*$", text):
        continue
    m = re.search(r"(?m)^name:\s*(\S+)", text)
    name = m.group(1) if m else entry.stem
    if name not in decided:
        v = re.search(r"(?m)^version:\s*\"?([^\"\s]+)", text)
        log(f"UNDECIDED default plugin: {name} {v.group(1) if v else ''}".rstrip(), err=True)

log("done")
