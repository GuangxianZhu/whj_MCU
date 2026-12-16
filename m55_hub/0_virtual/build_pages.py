"""Assemble just the static demo. Pass the npm pyodide directory and an empty output directory."""
import shutil
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent


def build(runtime, dest):
    shutil.copytree(HERE / "web", dest)
    index = dest / "index.html"
    index.write_text(index.read_text(encoding="utf8").replace('data-runtime="local"', 'data-runtime="wasm"'),
                     encoding="utf8")
    (dest / "runtime").mkdir()
    for name in ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]:
        shutil.copyfile(runtime / name, dest / "runtime" / name)
    with ZipFile(dest / "sim.zip", "w", ZIP_DEFLATED) as archive:
        for path in [HERE / "web_sim.py", HERE / "web_host.py", HERE / "sim_hub.py", HERE / "dxl_sim.py",
                     HERE.parent / "1_phase1_pc_control/pc/hub_test.py",
                     HERE.parent / "1_phase1_pc_control/pc/m55hub.py",
                     HERE.parent / "2_phase2_buttons/pc/m55_poses.py"]:
            archive.write(path, path.name)
    (dest / ".nojekyll").touch()


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
