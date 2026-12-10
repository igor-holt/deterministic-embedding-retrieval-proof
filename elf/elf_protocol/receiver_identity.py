"""Fixed installed-source identity under a trusted, stable installation.

This inventory never loads code from paths in a binding. Its digest is an
operator identity assertion, not authentication or proof about arbitrary live
callbacks, mutable interpreters, imported stdlib code, or a hostile host.
"""
from pathlib import Path

from .receiver import capture_file, encode, sha256

DOMAIN = b"ELF-RECEIVER-INSTALLED-SOURCES-1\0"
FILES = (
    "elf_protocol/__init__.py",
    "elf_protocol/core.py",
    "elf_protocol/receiver.py",
    "elf_protocol/receiver_identity.py",
    "elf_protocol/receiver_journal.py",
    "scripts/elf_receiver.py",
)


def installed_source_inventory() -> tuple[dict, ...]:
    root = Path(__file__).resolve().parents[1]
    entries = []
    for name in FILES:
        raw = capture_file(root / name, 1024 * 1024)
        entries.append({"path": name, "bytes": len(raw), "sha256": sha256(raw)})
    return tuple(entries)


def installed_implementation_identity() -> str:
    return sha256(DOMAIN + encode(installed_source_inventory()))
