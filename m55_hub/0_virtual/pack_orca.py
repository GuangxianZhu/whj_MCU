"""Convert official ORCA v2 left MJCF + visual STLs to indexed WebGL buffers.

Usage: python pack_orca.py path/to/orcahand_description
Source commit and license are recorded in web/model/. No decimation or rescaling
of the STL coordinates (mm). The MJCF positions are converted from m to mm.
"""
import json
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REVISION = "78580a550c30cf03e3d984380227eeeca4d06b26"
DEST = Path(__file__).resolve().parent / "web" / "model"


def vector(node, key, default="0 0 0", scale=1):
    return [round(float(number) * scale, 9) for number in node.get(key, default).split()]


def transform(node):
    return dict(pos=vector(node, "pos", scale=1000), quat=vector(node, "quat", "1 0 0 0"))


def add_mesh(data, path):
    stl = path.read_bytes()
    count = struct.unpack_from("<I", stl, 80)[0]
    if len(stl) != 84 + 50 * count:
        raise ValueError(f"Expected a binary STL: {path}")
    vertices, indices, groups = [], [], {}
    for face in range(count):
        normal = struct.unpack_from("<fff", stl, 84 + face * 50)
        for i in range(3):
            start = 84 + face * 50 + 12 + i * 12
            xyz = stl[start:start+12]
            # Split normals at hard edges, retaining the exact STL triangles.
            candidates = groups.setdefault(xyz, [])
            for other, index in candidates:
                if sum(a*b for a, b in zip(other, normal)) > 0.70:
                    break
            else:
                index = len(vertices)
                vertices.append(xyz)
                candidates.append((normal, index))
            indices.append(index)
    meta = dict(file=path.name, offset=len(data), vertices=len(vertices), indices=len(indices))
    data.extend(b"".join(vertices))
    data.extend(struct.pack(f"<{len(indices)}I", *indices))
    return meta


def pack(repo):
    sha = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
    if sha != REVISION:
        raise ValueError(f"Check out {REVISION} first")
    root = repo / "v2"
    mjcf = root / "models" / "mjcf"
    assets = ET.parse(mjcf / "orcahand_left.mjcf")
    tree = ET.parse(mjcf / "orcahand_left_body.xml")
    meshes, data = {}, bytearray()

    def body(node):
        result = dict(name=node.get("name")[5:], **transform(node), visuals=[])
        joint = node.find("joint")
        if joint is not None:
            assert float(joint.get("ref")) == 0
            result["joint"] = dict(name=joint.get("name")[5:], axis=vector(joint, "axis"),
                                   pivot=vector(joint, "pos", scale=1000), limits=vector(joint, "range"))
        for geom in node.findall("geom[@material]"):
            name = geom.get("mesh")
            if name not in meshes:
                path = assets.find(f".//asset/mesh[@name='{name}']").get("file")
                meshes[name] = add_mesh(data, root / path)
            result["visuals"].append(dict(mesh=name, color=geom.get("material"), **transform(geom)))
        result["children"] = [body(child) for child in node.findall("body")]
        return result

    model = dict(source=sha, root=body(tree.find("body")), meshes=meshes)
    DEST.mkdir(exist_ok=True)
    (DEST / "left.json").write_text(json.dumps(model, indent=2) + "\n", encoding="utf8")
    (DEST / "left.bin").write_bytes(data)
    shutil.copyfile(repo / "LICENSE", DEST / "ORCA-LICENSE.txt")
    print(len(meshes), "meshes,", len(data), "bytes")


if __name__ == "__main__":
    pack(Path(sys.argv[1]))
