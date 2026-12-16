"""Export the MIT orca_ui base-left motor centers and wrist/palm conduits."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REVISION = "a1b9607b2dd621296662bf01780a10452891bd5c"
DEST = Path(__file__).resolve().parent / "web/model"


def pack(repo):
    if subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip() != REVISION:
        raise ValueError(f"Check out {REVISION} first")
    source = repo / "frontend/src/components/assembly"

    def read(name):
        return (source / name).read_text(encoding="utf8")

    geo = json.loads(read("cadGeometry.json"))["base-left"]
    inventory = json.loads(read("../../../public/assembly/parts/base-left-dynamixel/inventory.json"))
    routes = json.loads(read("conduitRoutes.json"))["base-left"]
    spool = json.loads(read("spoolPaths.json"))
    names = read("guide.ts").split("export const TENDONS = [")[1].split("]")[0]
    labels = re.findall(r"'([^']+)'", names)
    mapping = read("driveMap.ts").split("const left:")[1].split("}")[0]
    ids = dict(re.findall(r"'([^']+)': (\d+)", mapping))
    assert len(ids) == 16 and len(labels) == 32

    def centers(label):
        nodes = next(p["nodes"] for p in inventory["parts"] if p["label"] == label)
        return [geo[n]["center"] for n in nodes]

    # Match the driveMap.ts column order, not CAD file traversal order.
    motors = {}
    for x, y, z in centers("Dynamixel XC330 motor"):
        row = sorted({v[1] for v in centers("Dynamixel XC330 motor")}, reverse=True).index(y)
        mid = (17-row if x < 0 else 10+row) if z < 0 else (2+row if x < 0 else 9-row)
        bottom = next(c for c in centers("Bottom spool") if c[1] == y and c[0]*x > 0 and c[2]*z > 0)
        motors[mid] = dict(center=[x, y, z], spindle=bottom, pair=[])
    for i, label in enumerate(labels):
        motor = motors[int(ids[label.rsplit("-", 1)[0]])]
        path = []
        for segment in ["wrist", "carpals"]:
            points = routes[segment][i][::-1]
            for p in points[:-1:6] + [points[-1]]:
                path.append([round(v, 3) for v in p])
        assert motor["spindle"][2] * path[0][2] > 0
        motor["pair"].append(dict(label=label, path=path))
    assert all(len(m["pair"]) == 2 for m in motors.values())
    model = dict(source=REVISION, radius=spool["bottom"]["radius"], motors=motors,
                 wrist=centers("Dynamixel XC430 wrist motor")[0])
    (DEST / "drives.json").write_text(json.dumps(model, separators=(",", ":"))+"\n", encoding="utf8")
    shutil.copyfile(repo / "LICENSE", DEST / "ORCA-UI-LICENSE.txt")


if __name__ == "__main__":
    pack(Path(sys.argv[1]))
