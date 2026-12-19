#!/usr/bin/env python3
"""Build the Windows x64 portable archive with Python 3.10+.

Build Cueframe first, then supply either the original Isocast 0.0.11 Windows
installer (--installer, requires innoextract 1.13 with Inno Setup 7 support)
or its extracted app directory (--engine). No Windows binaries are executed.

    cargo build --locked --release --target x86_64-pc-windows-gnu
    python scripts/package.py --installer Isocast-0.0.11-windows-x64-setup.exe \
        --out dist/Cueframe-Windows-x64.zip

Source release: https://github.com/anomalyco/isocast/releases/tag/v0.0.11
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "target/x86_64-pc-windows-gnu/release/cueframe.exe"
INSTALLER = "da90ec8c5f18df2e767e81ca23f6498dda3e0cf9bd06c9252eb79268fb677193"
MANIFEST = "158be2fbbec63d0f007df2962fd3039052bad6a5a77b6325e77bb12c95aacf48"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular file at {path}")
    return path.read_bytes()


def engine_files(directory: Path):
    """Only include upstream files covered by the pinned manifest."""
    metadata = read(directory / "package.json")
    if sha256(metadata) != MANIFEST:
        raise ValueError("Expected the original Isocast 0.0.11 x64 package.json")
    files = json.loads(metadata)["files"]
    expected = {entry["name"] for entry in files} | {"package.json"}
    if {item.name for item in directory.iterdir()} != expected:
        raise ValueError("Engine folder has unexpected or missing entries")
    yield "engine/package.json", metadata
    for entry in sorted(files, key=lambda e: e["name"]):
        name = entry["name"]
        data = read(directory / name)
        if len(data) != entry["bytes"] or sha256(data) != entry["sha256"]:
            raise ValueError(f"Isocast payload mismatch for {name}")
        yield f"engine/{name}", data


def launcher(exe: Path) -> bytes:
    data = read(exe)
    if len(data) >= 64 and data[:2] == b"MZ":
        pe = struct.unpack_from("<I", data, 60)[0]
        if data[pe:pe + 6] == b"PE\0\0\x64\x86":
            return data
    raise ValueError("Cueframe.exe must be an x86-64 Windows executable")


def document_files():
    for name in ["START-HERE.txt", "README.md", "THIRD-PARTY.txt"]:
        yield name, read(ROOT / name)
    for name in ["Check-Windows.cmd", "Check-Windows.ps1", "Compare.cmd", "Compare.ps1", "Guide.txt"]:
        raw = read(ROOT / "bench" / name)
        yield f"bench/{name}", raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    for doc in sorted((ROOT / "docs").rglob("*")):
        if doc.suffix.lower() in {".md", ".txt"} and doc.is_file():
            yield doc.relative_to(ROOT).as_posix(), read(doc)


def add(archive: ZipFile, name: str, data: bytes):
    # Do not carry over the installer's unset file times or host attributes.
    info = ZipInfo(f"Cueframe/{name}", date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 0
    info.external_attr = 0x20  # DOS archive attribute, no read-only bit
    archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=6)


def package(engine: Path, exe: Path, output: Path):
    output.parent.mkdir(parents=True, exist_ok=True)
    digests = {}
    # The archive is moved into place only after the full readback succeeds.
    with tempfile.TemporaryDirectory(dir=output.parent) as staging:
        stage = Path(staging) / "build.zip"
        with ZipFile(stage, "w") as z:
            for batch in [[("Cueframe.exe", launcher(exe))],
                          document_files(), engine_files(engine)]:
                for name, data in batch:
                    add(z, name, data)
                    digests[name] = sha256(data)
            sums = "".join(f"{digest}  {path}\n" for path, digest in sorted(digests.items()))
            add(z, "SHA256SUMS.txt", sums.encode())
        with ZipFile(stage) as z:
            for name, digest in digests.items():
                if sha256(z.read(f"Cueframe/{name}")) != digest:
                    raise ValueError(f"Failed verification for {name}")
            if z.read("Cueframe/SHA256SUMS.txt") != sums.encode():
                raise ValueError("Failed checksum list verification")
        digest = sha256(stage.read_bytes())
        os.replace(stage, output)
    print(f"{digest}  {output}")


def main():
    parser = argparse.ArgumentParser(description="Package Cueframe for Windows x64")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--engine", type=Path, help="Extracted Isocast app directory")
    source.add_argument("--installer", type=Path, help="Original Windows x64 setup file")
    parser.add_argument("--exe", type=Path, default=EXE, help="Compiled Cueframe x64 binary")
    parser.add_argument("--out", type=Path, required=True, help="Destination .zip")
    args = parser.parse_args()
    if args.out.suffix.lower() != ".zip":
        parser.error("Use a .zip destination")
    try:
        if args.engine:
            package(args.engine, args.exe, args.out)
        else:
            if sha256(read(args.installer)) != INSTALLER:
                raise ValueError("Expected the official Isocast 0.0.11 x64 preview installer")
            with tempfile.TemporaryDirectory() as temp:
                subprocess.run(["innoextract", "-e", "-q", "-d", temp,
                                str(args.installer.resolve())], check=True)
                package(Path(temp) / "app", args.exe, args.out)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
