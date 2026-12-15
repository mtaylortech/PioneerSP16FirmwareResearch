"""Build a disposable application-emulation root from verified firmware 1.60.

Copies files only. Never executes vendor startup, updater, or firmware utilities.
"""
from pathlib import Path
import hashlib
import json
import shutil

BASE = Path(__file__).resolve().parent
PROJECT = BASE.parents[1]
SOURCE = PROJECT / "decode/output/image2/payloads"
DEST = BASE / "rootfs"


def merge(src, dst):
    shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("unit_tests"))


def main():
    if DEST.exists():
        raise SystemExit("Root already exists; retain it as evidence rather than overwrite.")
    DEST.mkdir()
    for name in ("rootfs1", "rootfs2", "rootfs3", "rootfs4"):
        merge(SOURCE / name, DEST)
    for name in ("bin", "lib", "share"):
        merge(SOURCE / name, DEST / "usr" / name)
    merge(SOURCE / "pdj", DEST / "root")
    for name in ("dev", "proc", "sys", "tmp", "root/data", "mnt/emmc", "mnt/usb"):
        (DEST / name).mkdir(parents=True, exist_ok=True)
    # Qiling presents this as guest working directory, not the host workspace.
    app = DEST / "root/pdj/EP085_Main_R"
    original = SOURCE / "pdj/pdj/EP085_Main_R"
    hashes = {"source": hashlib.sha256(original.read_bytes()).hexdigest(),
              "copy": hashlib.sha256(app.read_bytes()).hexdigest()}
    assert hashes["source"] == hashes["copy"]
    manifest = {"firmware": "1.60", "application_sha256": hashes,
                "layers": ["rootfs1", "rootfs2", "rootfs3", "rootfs4", "usr/bin", "usr/lib", "usr/share", "root/pdj"],
                "rootfs": str(DEST), "vendor_scripts_executed": False}
    (BASE / "rootfs-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
