"""Switch your existing orca_core to "through the M55M1" with one command.

Run it inside the orca_core environment (the one you run the hand with):

    python setup_orca.py <config.yaml>          # switch to the M55M1
    python setup_orca.py <config.yaml> --undo   # back to the 6 COM ports

What "switch" does, each step with a backup:
  1. orca_core/hardware/m55hub.py           copied in (new file)
  2. orca_core/hardware/multibus_client.py  replaced by the one of this
     repository (10 lines more; the old one is kept as multibus_client.py.bak)
  3. buses.yaml beside config.yaml          kept as buses_6com.yaml, and the
     M55M1 table (buses_m55.yaml, ports written "auto") put in its place

--undo only swaps buses.yaml back. The two code files stay: they handle both
ways of wiring, the port names in buses.yaml decide.

Nothing is sent to the hand. All messages are plain ASCII on purpose.
"""
from __future__ import annotations

import argparse
import filecmp
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
NEW_M55HUB = os.path.join(HERE, "m55hub.py")
NEW_CLIENT = os.path.join(REPO, "tools", "orca", "multibus", "multibus_client.py")
NEW_BUSES = os.path.join(HERE, "buses_m55.yaml")


def stop(message: str) -> int:
    print("STOP: " + message)
    return 1


def same(a: str, b: str) -> bool:
    return os.path.isfile(a) and os.path.isfile(b) and filecmp.cmp(a, b, shallow=False)


def is_m55_table(path: str) -> bool:
    with open(path, encoding="utf-8") as handle:
        return any("m55:" in line and not line.lstrip().startswith("#") for line in handle)


def put(source: str, target: str) -> None:
    """Copy ``source`` over ``target``; the first different old file is kept as .bak."""
    name = os.path.basename(target)
    if same(source, target):
        print(f"  [ok]   {name}: already the new one")
        return
    if os.path.isfile(target):
        backup = target + ".bak"
        if os.path.exists(backup):
            print(f"  [keep] {name}.bak exists already, left as it is")
        else:
            shutil.copy2(target, backup)
            print(f"  [bak]  old {name} kept as {name}.bak")
    shutil.copy2(source, target)
    print(f"  [new]  {target}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", help="the config.yaml you run the hand with")
    ap.add_argument("--undo", action="store_true", help="put the 6 COM port buses.yaml back")
    args = ap.parse_args()

    config = os.path.abspath(args.config)
    if not os.path.isfile(config):
        return stop(f"{config} does not exist. Give the path of your config.yaml.")
    folder = os.path.dirname(config)
    buses = os.path.join(folder, "buses.yaml")
    old_buses = os.path.join(folder, "buses_6com.yaml")

    if args.undo:
        if not os.path.isfile(old_buses):
            return stop(f"no {old_buses}: nothing to put back.")
        shutil.copy2(old_buses, buses)
        print(f"[ OK ] buses.yaml is the 6 COM port table again (copied from buses_6com.yaml).")
        return 0

    try:
        import orca_core
    except ImportError:
        return stop("orca_core is not installed in this Python. Run this script the same "
                    "way you run the orca scripts (same environment).")
    hardware = os.path.join(os.path.dirname(os.path.abspath(orca_core.__file__)), "hardware")
    if not os.path.isfile(os.path.join(hardware, "multibus_client.py")):
        return stop(f"{hardware} has no multibus_client.py. This orca_core does not have the "
                    "November multibus addition yet (tools/orca/multibus in this repository).")
    for needed in (NEW_M55HUB, NEW_CLIENT, NEW_BUSES):
        if not os.path.isfile(needed):
            return stop(f"{needed} is missing. Run this script from inside the repository.")
    if os.path.isfile(buses) and not is_m55_table(buses) and os.path.isfile(old_buses) \
            and not same(buses, old_buses):
        return stop(f"{old_buses} exists already and differs from buses.yaml. Move one of "
                    "them away first, so that no table is lost.")

    print("orca_core: " + hardware)
    put(NEW_M55HUB, os.path.join(hardware, "m55hub.py"))
    put(NEW_CLIENT, os.path.join(hardware, "multibus_client.py"))

    print("settings:  " + folder)
    if os.path.isfile(buses) and is_m55_table(buses):
        print("  [ok]   buses.yaml is an M55M1 table already, left as it is")
    else:
        if os.path.isfile(buses):
            shutil.copy2(buses, old_buses)
            print("  [bak]  old buses.yaml kept as buses_6com.yaml")
        shutil.copy2(NEW_BUSES, buses)
        print("  [new]  buses.yaml (M55M1 table, ports written 'auto')")

    with open(config, encoding="utf-8") as handle:
        if not any(line.split("#")[0].replace(" ", "").strip() == "port:multibus" for line in handle):
            print("  [WARN] config.yaml has no line 'port: multibus'. Set it, or orca_core "
                  "will not read buses.yaml.")
    print("[ OK ] done. Back to the 6 COM ports: python setup_orca.py <config.yaml> --undo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
