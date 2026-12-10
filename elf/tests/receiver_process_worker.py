"""Fresh-process lock/crash probes. Never imported by the receiver runtime."""
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from elf_protocol import ELFError
from elf_protocol.receiver import AdapterResult, encode
from elf_protocol.receiver_journal import Journal
from receiver_support import case, prepare


def main():
    action, directory, anchor, effects = sys.argv[1:5]

    def callback(invocation):
        with open(effects, "ab") as stream:
            stream.write(str(invocation.sequence).encode("ascii") + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        if action == "crash_after_effect":
            os._exit(42)
        return AdapterResult("done", "fixture_verified")

    context = prepare(case(callback=callback))
    if action == "crash_after_intent":
        original = Journal._commit

        def commit(self, event, data, **kwargs):
            original(self, event, data, **kwargs)
            if event == "intent":
                os._exit(41)
        Journal._commit = commit
    opener = Journal.create if action in ("create", "hold_lock", "crash_after_intent", "crash_after_effect") else Journal.resume
    with opener(context, directory, anchor) as journal:
        if action == "hold_lock":
            print("locked", flush=True)
            sys.stdin.buffer.read(1)
            return 0
        if action == "inspect":
            result = journal.receipt()
        elif action == "reconcile":
            pending = journal.receipt()["journal_observation"]
            result = journal.reconcile(sequence=pending["pending_sequence"],
                                       intent_sha256=pending["pending_intent_sha256"],
                                       resolution=AdapterResult("done", "operator_verified"),
                                       evidence=b"explicit synthetic operator evidence\n")
        else:
            result = journal.run()
        sys.stdout.buffer.write(encode(result))
        return 4 if result["deterministic_evidence"]["dispatch_state"] == "in_doubt" else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ELFError as error:
        sys.stderr.buffer.write(encode({"error": error.as_dict()}))
        raise SystemExit(2)
