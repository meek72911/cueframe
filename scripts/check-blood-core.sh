#!/bin/sh
# Local-only source checks, native executable and MCP transport.
set -eu
cd "$(dirname "$0")/.."
blood --version | grep 'blood 0.0.23'
blood test --release --engine native
blood check
blood lint
mkdir -p target/blood
BLOOD_CPU=generic blood build cueframe_agent.main -o target/blood/cueframe-core
CUEFRAME_CORE_BIN="$(pwd)/target/blood/cueframe-core" python3 tests/blood_core_mcp.py
