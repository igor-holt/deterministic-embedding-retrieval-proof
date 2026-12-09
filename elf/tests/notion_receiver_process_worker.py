"""Test-only actual process exit after the typed receiver commits its intent."""
from pathlib import Path
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from elf_protocol import notion_receiver as n
from elf_protocol import receiver_identity as identity

snapshot, manifest, plan, binding, directory, anchor = sys.argv[1:]
prepared = n.prepare_snapshot(*(Path(path).read_bytes() for path in (snapshot, manifest, plan, binding)),
    trusted_receiver_implementation_sha256=identity.installed_implementation_identity(),
    trusted_adapter_implementation_sha256=n.installed_implementation_identity())
with n.NotionJournal.create(prepared, directory, anchor) as journal:
    original = journal._journal._commit

    def commit(kind, value):
        original(kind, value)
        if kind == "intent":
            os._exit(61)

    journal._journal._commit = commit
    journal.run()
raise SystemExit("The crash control did not exit at its intended point.")
