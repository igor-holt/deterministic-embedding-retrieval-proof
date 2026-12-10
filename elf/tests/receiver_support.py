"""Synthetic fixtures shared by receiver tests and fresh-process crash probes."""
from copy import deepcopy

from elf_protocol import core
from elf_protocol import receiver as r

TRUSTED = "b" * 64
TARGET = "Fixture verifier"


def case(count=2, *, callback=None, expected=b"fixed artifact\n", actual=b"fixed artifact\n",
         trusted=TRUSTED):
    if callback is None:
        callback = lambda invocation: r.AdapterResult("done", "fixture_verified")
    registry = (r.AdapterRegistration(TARGET, "fixture_adapter", "a" * 64,
                                      ("expected", "artifact"), callback),)
    manifest = b"".join(r.encode({
        "schema": core.SCHEMA, "module_id": f"FIX-{i:02d}", "vector_type": "artifact_verification",
        "status": "CRYSTALLINE", "directive": f"FIX-{i:02d} for {TARGET}: Verify the explicitly bound bytes.",
        "notes": "Owner decisions remain open; this prose is opaque, including import os and exit().",
    }) for i in range(1, count + 1))
    parsed = core.load_manifest(manifest)
    plan = core.plan_bytes(parsed)
    inputs = (r.InputBytes("artifact", actual), r.InputBytes("expected", expected))
    binding = {"schema": r.PROFILE, "receiver_implementation_sha256": trusted,
               "manifest_source_sha256": parsed.source_sha256,
               "manifest_canonical_sha256": parsed.canonical_sha256, "plan_sha256": r.sha256(plan),
               "inputs": [{"input_id": x.input_id, "bytes": len(x.data), "sha256": r.sha256(x.data)}
                          for x in inputs],
               "fragments": [{"sequence": i, "module_id": f"FIX-{i:02d}", "target": TARGET,
                              "adapter_id": registry[0].adapter_id,
                              "implementation_sha256": registry[0].implementation_sha256,
                              "inputs": [{"role": "expected", "input_id": "expected"},
                                         {"role": "artifact", "input_id": "artifact"}]}
                             for i in range(1, count + 1)]}
    return {"manifest": manifest, "plan": plan, "binding": binding, "inputs": inputs,
            "registry": registry, "trusted": trusted}


def prepare(value, *, binding_bytes=None, **kwargs):
    return r.preflight(value["manifest"], value["plan"],
                       r.encode(value["binding"]) if binding_bytes is None else binding_bytes,
                       value["inputs"], value["registry"],
                       trusted_implementation_sha256=value["trusted"], **kwargs)


def altered(value):
    result = dict(value)
    result["binding"] = deepcopy(value["binding"])
    return result
