"""Public synthetic inputs for typed Notion receiver tests; no connector calls."""
from pathlib import Path
import json

from elf_protocol import notion_receiver as nr
from elf_protocol import notion_snapshot as ns
from elf_protocol import receiver as r
from elf_protocol import receiver_identity as identity

ROOT = Path(__file__).resolve().parents[1]


def fixture(*, blocked=False, missing=False, private=False):
    value = json.loads((ROOT / "examples/notion-synthetic.snapshot.json").read_bytes())
    if blocked:
        item = value["entities"][-1]
        for name in ("visibility", "revision", "truncated", "unknown_block_count"):
            item[name] = None
    if missing:
        value["scope"]["expected_ids"].append("demo-missing")
        value["scope"]["inventory_complete"] = False
        value["scope"]["limitations"].append("This synthetic source omits an expected entity.")
    if private:
        value["entities"][0]["visibility"] = "private"
    return value


def build(value=None):
    source = ns.encode(fixture() if value is None else value)
    snapshot = ns.load_snapshot(source)
    manifest = ns.manifest_bytes(snapshot)
    plan = ns.snapshot_plan_bytes(snapshot)
    trusted = {"trusted_receiver_implementation_sha256": identity.installed_implementation_identity(),
               "trusted_adapter_implementation_sha256": nr.installed_implementation_identity()}
    binding = nr.bind_snapshot(source, manifest, plan, **trusted)
    return {"source": source, "snapshot": snapshot, "manifest": manifest,
            "plan": plan, "binding": binding, "trusted": trusted}


def prepare(case, **kwargs):
    return nr.prepare_snapshot(case["source"], case["manifest"], case["plan"], case["binding"],
                               **case["trusted"], **kwargs)


def write_case(root, case):
    for key, name in (("source", "snapshot.json"), ("manifest", "manifest.jsonl"),
                      ("plan", "plan.json"), ("binding", "bindings.json")):
        (root / name).write_bytes(case[key])
    return [str(root / name) for name in ("snapshot.json", "manifest.jsonl", "plan.json", "bindings.json")]


def pending(journal):
    """Test-only durable intent injection; never a production retry path."""
    raw = journal._journal
    with raw._operation():
        raw._commit("intent", {"sequence": 1,
            "invocation_sha256": journal.prepared.receiver.invocations[0].invocation_sha256})
    return journal.receipt()["journal_observation"]["pending_intent_sha256"]
