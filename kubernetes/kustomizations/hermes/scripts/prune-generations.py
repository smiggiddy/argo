import json, pathlib, shutil, sys

for state in pathlib.Path("/opt/data/installs").glob("*/"):
    try:
        venv = json.loads((state / "facts.json").read_text())["packages"]["venv"]
        selected = pathlib.Path(venv["environment"]).parent
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"skip {state}: {exc!r}", file=sys.stderr)
        continue
    if selected.parent != state / "environments" or not (selected / "venv" / "pyvenv.cfg").is_file():
        print(f"skip {state}: selection {selected} not a local generation", file=sys.stderr)
        continue
    for gen in (state / "environments").iterdir():
        if gen.is_dir() and not gen.is_symlink() and gen != selected:
            shutil.rmtree(gen)
            shutil.rmtree(state / "leases" / "environments" / gen.name, ignore_errors=True)
            print(f"pruned {gen}")

uv_cache = pathlib.Path("/opt/data/cache/uv")
if uv_cache.is_dir():
    removed = 0
    for entry in uv_cache.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
        removed += 1
    if removed:
        print(f"cleared {uv_cache} ({removed} entries)")
