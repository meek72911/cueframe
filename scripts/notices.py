#!/usr/bin/env python3
"""Rebuild THIRD-PARTY.txt using the release builder's Cargo cache and toolchain.

Run with Python 3.10+, the pinned lockfile, and the copyright file installed by
the matching Debian mingw-w64-common package. Fetch Windows dependencies first.
"""
from pathlib import Path
import argparse
import json
import subprocess

ROOT = Path(__file__).resolve().parents[1]
TARGET = "x86_64-pc-windows-gnu"


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, encoding="utf-8").strip()


def generate(mingw: Path):
    version = run("rustc", "--version").split()[1]
    rust = Path(run("rustc", "--print", "sysroot")) / "share/doc/rust/licenses"
    yield f"""Cueframe for Windows x64
Third-party notices

The engine folder contains Isocast 0.0.11 from
https://github.com/anomalyco/isocast/releases/tag/v0.0.11
Its original notices accompany the binaries in engine/LICENSE-MIT,
engine/LICENSE-APACHE, engine/THIRD_PARTY_NOTICES, engine/LICENSE-WinSparkle,
engine/LICENSE-WinSparkle-expat, and engine/DXC-LICENSE-LLVM.txt.

The following notices cover Cueframe's Rust dependencies and Windows runtime
components. Each Cargo dependency below offers the MIT license. The original
license text follows each package name.

Rust standard library {version}
https://doc.rust-lang.org/{version}/copyright.html
https://thanks.rust-lang.org/"""
    yield (rust / "MIT.txt").read_text(encoding="utf-8").replace(
        "<year> <copyright holders>", "The Rust Project Developers")
    tree = run("cargo", "tree", "--prefix", "none", "--locked", "--offline",
               "-e", "normal", "--target", TARGET)
    names = {tuple(line.split()[:2]) for line in tree.splitlines()[1:]}
    meta = json.loads(run("cargo", "metadata", "--format-version", "1",
                         "--locked", "--offline", "--filter-platform", TARGET))
    for crate in sorted(meta["packages"], key=lambda p: (p["name"], p["version"])):
        key = (crate["name"], "v" + crate["version"])
        if key not in names:
            continue
        names.remove(key)
        if "MIT" not in crate["license"].split(" OR "):
            raise ValueError(f"Review licensing for {key}")
        license_file = Path(crate["manifest_path"]).with_name("LICENSE-MIT")
        yield " ".join(key) + "\n" + crate["repository"]
        yield license_file.read_text(encoding="utf-8")
    if names:
        raise ValueError(f"Missing packages {names}")
    yield "MinGW-w64 project notices from Debian mingw-w64-common"
    yield mingw.read_text(encoding="utf-8")
    yield "GCC runtime library exception"
    yield (rust / "GCC-exception-3.1.txt").read_text(encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Refresh the bundled Windows notices")
    parser.add_argument("mingw", type=Path, nargs="?",
                        default=Path("/usr/share/doc/mingw-w64-common/copyright"))
    args = parser.parse_args()
    text = "\n\n".join(part.strip() for part in generate(args.mingw)) + "\n"
    (ROOT / "THIRD-PARTY.txt").write_bytes(text.encode())
