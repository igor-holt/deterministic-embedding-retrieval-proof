"""Whole-set identity, resource boundaries and adversarial capture-set tests."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from elf_protocol import ELFError
from elf_protocol import notion_snapshot as n
from elf_protocol import notion_capture_set as s

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    value = json.loads((ROOT / "examples/notion-synthetic.snapshot.json").read_bytes())
    value["schema"] = s.SOURCE_SCHEMA
    return value


class CaptureSetTests(unittest.TestCase):
    def setUp(self):
        self.value = fixture()
        self.raw = n.encode(self.value)
        self.bundle = s.build_capture_set(self.raw, max_part_entities=1)

    def test_every_part_uses_unchanged_snapshot_and_plan_validation(self):
        self.assertEqual(len(self.bundle.parts), 3)
        self.assertEqual(sum(len(part.entities) for part in self.bundle.parts), 3)
        files = self.bundle.file_map()
        for sequence, part in enumerate(self.bundle.parts, 1):
            prefix = f"part-{sequence:05d}"
            self.assertEqual(n.load_snapshot(files[prefix + ".snapshot.json"]).canonical_bytes,
                             part.canonical_bytes)
            self.assertTrue(n.verify_snapshot_bundle(part, files[prefix + ".manifest.jsonl"],
                                                     files[prefix + ".plan.json"]))
        self.assertTrue(s.verify_files(self.bundle, files))

    def test_generation_builds_each_validated_manifest_and_plan_once(self):
        with patch.object(n, "_snapshot_manifest", wraps=n._snapshot_manifest) as manifest, \
             patch.object(n, "_bounded_plan_bytes", wraps=n._bounded_plan_bytes) as plan:
            capture = s.build_capture_set(self.raw, max_part_entities=1)
        self.assertEqual(manifest.call_count, len(capture.parts))
        self.assertEqual(plan.call_count, len(capture.parts))
        self.assertEqual(capture.files, self.bundle.files)

    def test_input_order_formatting_and_child_set_order_preserve_part_bytes(self):
        value = deepcopy(self.value)
        value["entities"].reverse()
        value["scope"]["expected_ids"].reverse()
        for entity in value["entities"]:
            entity["child_ids"].reverse()
        second = s.build_capture_set(json.dumps(value, indent=2).encode(), max_part_entities=1)
        self.assertNotEqual(self.bundle.source_sha256, second.source_sha256)
        self.assertEqual(self.bundle.canonical_sha256, second.canonical_sha256)
        for name, raw in self.bundle.files:
            if name.startswith("part-"):
                self.assertEqual(raw, second.file_map()[name])

    def test_exact_string_distinctions_survive_partitioning(self):
        value = deepcopy(self.value)
        value["entities"][0]["content"] = "café e\u0301 \u2028 \u2029 🚀"
        bundle = s.build_capture_set(n.encode(value), max_part_entities=1)
        observed = {e.source_id: e.content for part in bundle.parts for e in part.entities}
        self.assertEqual(observed[value["entities"][0]["id"]], value["entities"][0]["content"])
        value["entities"][0]["content"] = "cafe\u0301 é \u2028 \u2029 🚀"
        changed = s.build_capture_set(n.encode(value), max_part_entities=1)
        self.assertNotEqual(bundle.canonical_sha256, changed.canonical_sha256)

    def test_cross_part_references_are_resolved_only_globally(self):
        self.assertTrue(any(n.capture_report(part)["missing_ids"] for part in self.bundle.parts))
        report = json.loads(self.bundle.report_bytes)
        self.assertEqual(report["missing_ids"], [])
        self.assertEqual(report["dangling_child_ids"], [])
        self.assertTrue(report["inventory_matches"])
        self.assertTrue(report["declared_scope_ready"])
        self.assertFalse(report["entire_workspace_coverage_verified"])
        self.assertFalse(report["full_use_case_publication_ready"])

    def test_global_missing_undeclared_and_dangling_ids_remain_blockers(self):
        value = deepcopy(self.value)
        value["scope"]["expected_ids"].remove(value["entities"][0]["id"])
        value["scope"]["expected_ids"].append("missing")
        value["entities"][-1]["child_ids"].append("dangling")
        report = json.loads(s.build_capture_set(n.encode(value), max_part_entities=1).report_bytes)
        self.assertEqual(report["missing_ids"], ["missing"])
        self.assertEqual(report["undeclared_ids"], [value["entities"][0]["id"]])
        self.assertEqual(report["dangling_child_ids"], ["dangling"])
        self.assertFalse(report["declared_scope_ready"])

    def test_duplicate_id_across_nominal_parts_rejects_entire_source(self):
        value = deepcopy(self.value)
        value["entities"].append(deepcopy(value["entities"][0]))
        with self.assertRaisesRegex(ELFError, "Duplicate source IDs"):
            s.build_capture_set(n.encode(value), max_part_entities=1)

    def test_duplicate_json_keys_are_rejected_before_partitioning(self):
        raw = self.raw.replace(b'"schema":', b'"schema":"discarded","schema":', 1)
        with self.assertRaises(ELFError):
            s.build_capture_set(raw, max_part_entities=1)

    def test_old_snapshot_schema_is_not_silently_widened(self):
        value = deepcopy(self.value)
        value["schema"] = n.SNAPSHOT_SCHEMA
        with self.assertRaisesRegex(ELFError, "distinct capture-source schema"):
            s.build_capture_set(n.encode(value))
        self.assertEqual(len(n.load_snapshot(n.encode(value)).entities), 3)

    def test_observed_block_kind_is_preserved_without_page_coercion(self):
        value = deepcopy(self.value)
        value["entities"][0].update(kind="block", title=None, revision=None,
                                    visibility=None, truncated=None, unknown_block_count=None)
        bundle = s.build_capture_set(n.encode(value), max_part_entities=1)
        entity = next(e for part in bundle.parts for e in part.entities
                      if e.source_id == value["entities"][0]["id"])
        self.assertEqual(entity.kind, "block")
        report = json.loads(bundle.report_bytes)
        self.assertFalse(report["capture_metadata_complete"])
        self.assertFalse(report["public_content_scope_clear"])

    def test_ten_thousand_and_one_entities_partition_without_lifting_original_limit(self):
        value = fixture()
        seed = value["entities"][-1]
        value["entities"] = [
            {**seed, "id": f"synthetic-{i:05d}", "url": f"https://example.invalid/{i}",
             "content": "synthetic", "child_ids": []} for i in range(10_001)]
        value["scope"]["expected_ids"] = [e["id"] for e in value["entities"]]
        raw = n.encode(value)
        bundle = s.build_capture_set(raw)
        self.assertEqual(bundle.entity_count, 10_001)
        self.assertEqual([len(part.entities) for part in bundle.parts], [2000] * 5 + [1])
        self.assertEqual(len({e.source_id for p in bundle.parts for e in p.entities}), 10_001)
        value["schema"] = n.SNAPSHOT_SCHEMA
        with self.assertRaisesRegex(ELFError, "1 to 10000"):
            n.load_snapshot(n.encode(value))

    def test_exact_part_byte_limit_is_inclusive(self):
        value = fixture()
        value["entities"] = value["entities"][:1]
        value["scope"]["expected_ids"] = [value["entities"][0]["id"]]
        normal = s.build_capture_set(n.encode(value))
        boundary = len(normal.parts[0].canonical_bytes)
        equal = s.build_capture_set(n.encode(value), max_part_bytes=boundary)
        self.assertEqual(len(equal.parts[0].canonical_bytes), boundary)
        with self.assertRaisesRegex(ELFError, "cannot fit"):
            s.build_capture_set(n.encode(value), max_part_bytes=boundary - 1)

    def test_byte_limit_partitions_before_count_limit(self):
        normal = s.build_capture_set(self.raw, max_part_entities=1)
        budget = max(len(part.canonical_bytes) for part in normal.parts)
        split = s.build_capture_set(self.raw, max_part_entities=10, max_part_bytes=budget)
        self.assertEqual(len(split.parts), 3)
        self.assertTrue(all(len(part.canonical_bytes) <= budget for part in split.parts))

    def test_invalid_limits_cannot_relax_snapshot_profile(self):
        for kwargs in ({"max_part_entities": 0}, {"max_part_entities": True},
                       {"max_part_entities": n.MAX_ENTITIES + 1},
                       {"max_part_bytes": 0}, {"max_part_bytes": True},
                       {"max_part_bytes": n.MAX_SNAPSHOT_BYTES + 1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ELFError):
                s.build_capture_set(self.raw, **kwargs)

    def test_source_and_output_budgets_fail_closed(self):
        with patch.object(s, "MAX_SOURCE_BYTES", len(self.raw) - 1), self.assertRaises(ELFError):
            s.build_capture_set(self.raw)
        with patch.object(s, "MAX_OUTPUT_BYTES", 1), self.assertRaises(ELFError):
            s.build_capture_set(self.raw)

    def test_malformed_source_types_unicode_and_tail_are_rejected(self):
        for raw in (b"", b"\xef\xbb\xbf" + self.raw, self.raw + b"x", b"\xff",
                    self.raw.replace(b'"unknown_block_count":0', b'"unknown_block_count":0.5', 1)):
            with self.subTest(raw=raw[:30]), self.assertRaises(ELFError):
                s.build_capture_set(raw)
        value = deepcopy(self.value)
        value["entities"][-1]["content"] = "\ud800"
        with self.assertRaises(ELFError):
            s.build_capture_set(json.dumps(value).encode())

    def test_unknown_metadata_and_restrictive_visibility_are_preserved(self):
        value = deepcopy(self.value)
        for entity in value["entities"]:
            entity.update(visibility=None, revision=None, truncated=None, unknown_block_count=None)
        report = json.loads(s.build_capture_set(n.encode(value), max_part_entities=1).report_bytes)
        self.assertFalse(report["capture_metadata_complete"])
        self.assertFalse(report["public_content_scope_clear"])
        self.assertFalse(report["declared_scope_ready"])
        self.assertTrue(all(f["status"] == "blocked" and len(f["blockers"]) == 4
                            for f in report["fragments"]))

    def test_part_index_report_and_plan_mutations_all_fail(self):
        for name in self.bundle.file_map():
            with self.subTest(name=name):
                files = self.bundle.file_map()
                files[name] += b" "
                with self.assertRaises(ELFError):
                    s.verify_files(self.bundle, files)

    def test_missing_extra_swapped_and_traversal_named_parts_fail(self):
        files = self.bundle.file_map()
        missing = dict(files)
        missing.pop(next(name for name in missing if name.endswith(".snapshot.json")))
        extra = {**files, "../outside": b"untrusted"}
        swapped = dict(files)
        a, b = "part-00001.snapshot.json", "part-00002.snapshot.json"
        swapped[a], swapped[b] = swapped[b], swapped[a]
        for changed in (missing, extra, swapped):
            with self.assertRaises(ELFError):
                s.verify_files(self.bundle, changed)

    def test_changed_source_rejects_previously_valid_set(self):
        value = deepcopy(self.value)
        value["entities"][-1]["content"] += "mutation"
        changed = s.build_capture_set(n.encode(value), max_part_entities=1)
        with self.assertRaises(ELFError):
            s.verify_files(changed, self.bundle.file_map())

    def test_immutable_result_and_defensive_file_map(self):
        with self.assertRaises(TypeError):
            s.CaptureSet()
        files = self.bundle.file_map()
        files["index.json"] = b"changed"
        self.assertNotEqual(files["index.json"], self.bundle.index_bytes)
        self.assertTrue(s.verify_files(self.bundle, self.bundle.file_map()))

    def test_directory_roundtrip_and_existing_destination_protection(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "bundle"
            s.write_directory(self.bundle, directory)
            self.assertTrue(s.verify_directory(self.bundle, directory))
            with self.assertRaises(FileExistsError):
                s.write_directory(self.bundle, directory)
            self.assertTrue(s.verify_directory(self.bundle, directory))
            (directory / "extra").write_bytes(b"x")
            with self.assertRaises(ELFError):
                s.verify_directory(self.bundle, directory)

    def test_symlink_artifact_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            directory = root / "bundle"
            s.write_directory(self.bundle, directory)
            path = directory / "index.json"
            outside = root / "outside.json"
            outside.write_bytes(path.read_bytes())
            path.unlink()
            try:
                path.symlink_to(outside)
            except (OSError, NotImplementedError):
                self.skipTest("Host cannot create a symlink fixture.")
            with self.assertRaises(ELFError):
                s.verify_directory(self.bundle, directory)

    def test_forged_index_paths_are_never_followed(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "bundle"
            s.write_directory(self.bundle, directory)
            index = json.loads(self.bundle.index_bytes)
            index["parts"][0]["files"][0]["path"] = "../secret"
            (directory / "index.json").write_bytes(n.encode(index))
            with self.assertRaises(ELFError):
                s.verify_directory(self.bundle, directory)

    def test_cli_late_invalid_entity_emits_nothing_and_creates_no_directory(self):
        value = deepcopy(self.value)
        value["entities"].sort(key=lambda e: e["id"])
        value["entities"][-1]["kind"] = "unsupported"
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "rejected"
            result = subprocess.run(
                [sys.executable, "-B", "-m", "elf_protocol.notion_capture_set",
                 "build", "-", str(directory), "--part-entities", "1"],
                input=n.encode(value), capture_output=True, cwd=ROOT)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")
            self.assertFalse(directory.exists())

    def test_cli_build_verify_and_modified_part(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "bundle"
            for command in ("build", "verify"):
                result = subprocess.run(
                    [sys.executable, "-B", "-m", "elf_protocol.notion_capture_set",
                     command, "-", str(directory), "--part-entities", "1"],
                    input=self.raw, capture_output=True, cwd=ROOT)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["part_count"], 3)
            path = directory / "part-00003.plan.json"
            path.write_bytes(path.read_bytes()[:-2])
            result = subprocess.run(
                [sys.executable, "-B", "-m", "elf_protocol.notion_capture_set",
                 "verify", "-", str(directory), "--part-entities", "1"],
                input=self.raw, capture_output=True, cwd=ROOT)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    unittest.main()
