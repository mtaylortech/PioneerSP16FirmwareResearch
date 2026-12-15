"""H10: build the disposable emulation root in scratch/rootfs (copy of upstream/prepare_rootfs.py, paths changed).
Copies files only; executes nothing from the firmware. Source is read-only (other project)."""
from pathlib import Path
import hashlib, json, os, shutil

BASE = Path(__file__).resolve().parent
SOURCE = Path(os.environ["SP16_PAYLOADS"])  # decoded 1.60 payload tree (rootfs1..4, bin, lib, share, pdj); you supply it
DEST = BASE / "scratch" / "rootfs"
PINNED = "3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464"


def merge(src, dst):
    shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True, ignore=shutil.ignore_patterns("unit_tests"))


def main():
    if DEST.exists():
        raise SystemExit("rootfs already exists; move it to _to_delete/ first")
    DEST.mkdir(parents=True)
    for name in ("rootfs1", "rootfs2", "rootfs3", "rootfs4"):
        merge(SOURCE / name, DEST)
    for name in ("bin", "lib", "share"):
        merge(SOURCE / name, DEST / "usr" / name)
    merge(SOURCE / "pdj", DEST / "root")
    for name in ("dev", "proc", "sys", "tmp", "root/data", "mnt/emmc", "mnt/usb"):
        (DEST / name).mkdir(parents=True, exist_ok=True)
    app = DEST / "root/pdj/EP085_Main_R"
    hashes = {"source": hashlib.sha256((SOURCE / "pdj/pdj/EP085_Main_R").read_bytes()).hexdigest(),
              "copy": hashlib.sha256(app.read_bytes()).hexdigest()}
    assert set(hashes.values()) == {PINNED}, hashes
    manifest = {"firmware": "1.60", "application_sha256": hashes, "rootfs": str(DEST), "vendor_scripts_executed": False}
    (BASE / "scratch" / "rootfs-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
