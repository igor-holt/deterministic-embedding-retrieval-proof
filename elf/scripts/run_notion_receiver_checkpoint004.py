#!/usr/bin/env python3
"""Execute the fixed private checkpoint 004 through seven independent journals.

This is an explicitly scoped experiment, not a multipart transaction protocol.
All 23 pinned artifacts and all seven typed contexts pass preflight before the
output directory or any journal is created. Entity receipts and state are private.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import sys
import time

EXPECTED_INDEX = 'eee56d11d3b21c1e2096cd8896899ff524fef89e0fb0ce3c654293cad3a860d5'
EXPECTED_RECEIVER = '84c064d1e9430acc4971ff4b4d888f7bfd76aa8dd7537b46ce1c004c3c48b524'
EXPECTED_ADAPTER = 'f1acbea80d0978b6e0341b92c7bbbf7adfcd54bbfd7bb0d3b64ba7316b0b0bcf'
EVIDENCE_DOMAIN = b'ELF-NOTION-RECEIVER-CAPTURE-EXPERIMENT-1\0'
FULL_EVIDENCE_DOMAIN = b'ELF-NOTION-RECEIVER-ALL-PART-EVIDENCE-1\0'
MAX_TOTAL_INPUT_BYTES = 512 * 1024 * 1024


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--implementation-root', required=True)
    parser.add_argument('--capture-set', required=True)
    parser.add_argument('--output-dir', required=True)
    args = parser.parse_args()
    implementation = Path(args.implementation_root).resolve()
    source = Path(args.capture_set).resolve()
    output = Path(args.output_dir).resolve()
    if output.exists():
        raise ValueError('Fresh experiment output must not exist; no implicit resume or overwrite.')
    sys.path.insert(0, str(implementation))
    from elf_protocol import notion_receiver as n
    from elf_protocol import notion_snapshot as snapshot
    from elf_protocol import receiver as r
    from elf_protocol import receiver_identity as identity

    if identity.installed_implementation_identity() != EXPECTED_RECEIVER:
        raise ValueError('Generic receiver differs from the explicitly pinned experiment.')
    if n.installed_implementation_identity() != EXPECTED_ADAPTER:
        raise ValueError('Typed adapter differs from the explicitly pinned experiment.')
    runner_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    inventory = n.installed_source_inventory()
    started = time.monotonic_ns()
    index_raw = r.capture_file(source / 'index.json', 1024 * 1024)
    if r.sha256(index_raw) != EXPECTED_INDEX:
        raise ValueError('Capture index differs from the pinned checkpoint 004.')
    index = r.decode(index_raw, 1024 * 1024)
    if (index['schema'] != 'ELF-NOTION-CAPTURE-SET-1'
            or index['entity_count'] != 12185 or len(index['parts']) != 7):
        raise ValueError('The experiment requires the complete seven-part checkpoint 004.')
    total_bytes = len(index_raw)
    files = [{'path': 'index.json', 'bytes': len(index_raw), 'sha256': EXPECTED_INDEX}]

    def captured(entry, name, limit):
        nonlocal total_bytes
        if (set(entry) != {'path', 'bytes', 'sha256'} or entry['path'] != name
                or type(entry['bytes']) is not int or not 0 <= entry['bytes'] <= limit):
            raise ValueError('Pinned artifact description is outside the experiment contract.')
        if total_bytes + entry['bytes'] > MAX_TOTAL_INPUT_BYTES:
            raise ValueError('Complete artifact inventory exceeds the explicit experiment limit.')
        data = r.capture_file(source / name, limit)
        if len(data) != entry['bytes'] or r.sha256(data) != entry['sha256']:
            raise ValueError('A complete source artifact differs from its pinned identity.')
        total_bytes += len(data)
        files.append(dict(entry))
        return data

    coverage_raw = captured(index['coverage'], 'coverage.private.json', 64 * 1024 * 1024)
    coverage = r.decode(coverage_raw, 64 * 1024 * 1024)
    if (coverage['entity_count'] != 12185 or coverage['part_count'] != 7
            or coverage['source_sha256'] != index['source_sha256']
            or coverage['canonical_source_sha256'] != index['canonical_source_sha256']
            or coverage['entire_workspace_coverage_verified'] is not False
            or coverage['full_use_case_publication_ready'] is not False):
        raise ValueError('Global coverage must remain bound and explicitly incomplete.')
    rows = {(row['part_sequence'], row['module_id']): row for row in coverage['fragments']}
    if len(rows) != 12185 or len(coverage['fragments']) != 12185:
        raise ValueError('Every global coverage row must have a unique explicit identity.')
    expected_sizes = [2000, 2000, 2000, 2000, 2000, 2000, 185]
    prepared_parts = []
    trusted = {'trusted_receiver_implementation_sha256': EXPECTED_RECEIVER,
               'trusted_adapter_implementation_sha256': EXPECTED_ADAPTER}
    for sequence, part in enumerate(index['parts'], 1):
        if part['sequence'] != sequence or part['entity_count'] != expected_sizes[sequence - 1]:
            raise ValueError('Part order or entity count differs from the pinned workload.')
        entries = part['files']
        if len(entries) != 3:
            raise ValueError('Each part must bind one snapshot, manifest and complete plan.')
        prefix = f'part-{sequence:05d}'
        raw = captured(entries[0], prefix + '.snapshot.json', r.DEFAULT_LIMITS.max_input_file_bytes)
        manifest = captured(entries[1], prefix + '.manifest.jsonl', r.DEFAULT_LIMITS.max_manifest_bytes)
        plan = captured(entries[2], prefix + '.plan.json', r.DEFAULT_LIMITS.max_plan_bytes)
        bindings = n.bind_snapshot(raw, manifest, plan, **trusted)
        prepared = n.prepare_snapshot(raw, manifest, plan, bindings, **trusted)
        if (prepared.snapshot.canonical_sha256 != part['canonical_snapshot_sha256']
                or len(prepared.outcomes) != part['entity_count']):
            raise ValueError('Prepared context differs from the frozen part.')
        for entity, verdict in zip(prepared.snapshot.entities, prepared.outcomes):
            row = rows[(sequence, entity.module_id)]
            original = {key: value for key, value in row.items() if key != 'part_sequence'}
            details = dict(verdict.details)
            if (row['source_id'] != entity.source_id or verdict.status != row['status']
                    or details['content_sha256'] != row['content_sha256']
                    or details['entity_binding_sha256'] != row['binding_sha256']
                    or json.loads(details['blockers']) != row['blockers']
                    or details['work'] != row['work']
                    or details['fragment_report_sha256'] != r.sha256(n.FRAGMENT_REPORT_DOMAIN + snapshot.encode(original))):
                raise ValueError('Typed result differs from the independently frozen coverage row.')
        prepared_parts.append((prefix, prepared, bindings))
    expected_paths = {entry['path'] for entry in files}
    if (len(files) != 23 or expected_paths != {path.name for path in source.iterdir()}
            or any(not path.is_file() or path.is_symlink() for path in source.iterdir())):
        raise ValueError('The complete frozen artifact inventory must match exactly.')
    if n.installed_implementation_identity() != EXPECTED_ADAPTER:
        raise ValueError('Implementation changed during complete preflight.')
    preflight_ns = time.monotonic_ns() - started

    # Persistent state begins only after all seven independent contexts passed.
    output.mkdir(parents=True, mode=0o700)
    part_reports = []
    full_evidence = []
    instance_ids = []
    for sequence, (prefix, prepared, bindings) in enumerate(prepared_parts, 1):
        part_output = output / prefix
        part_output.mkdir(mode=0o700)
        (part_output / 'bindings.private.json').write_bytes(bindings)
        directory = part_output / 'journal'
        anchor = part_output / 'anchor.json'
        begin = time.monotonic_ns()
        with n.NotionJournal.create(prepared, directory, anchor) as journal:
            receipt = journal.run()
        created_ns = time.monotonic_ns() - begin
        complete_bytes = r.encode(receipt)

        def state_bytes():
            paths = sorted(part_output.rglob('*'))
            if any(path.is_symlink() for path in paths):
                raise ValueError('Unexpected symlink in private journal state.')
            return {str(path.relative_to(part_output)): path.read_bytes() for path in paths if path.is_file()}

        committed = state_bytes()
        with n.NotionJournal.resume(prepared, directory, anchor) as journal:
            if r.encode(journal.receipt()) != complete_bytes:
                raise ValueError('Fresh inspection changed the complete typed receipt.')
        if state_bytes() != committed:
            raise ValueError('Inspection changed committed state bytes.')
        begin = time.monotonic_ns()
        with n.NotionJournal.resume(prepared, directory, anchor) as journal:
            if r.encode(journal.run()) != complete_bytes:
                raise ValueError('Completed resume changed the complete typed receipt.')
        resumed_ns = time.monotonic_ns() - begin
        if state_bytes() != committed:
            raise ValueError('Completed resume changed committed state bytes.')
        evidence = receipt['deterministic_evidence']
        actual_rows = evidence['journal_evidence']['fragments']
        if (evidence['dispatch_state'] != 'complete' or evidence['all_done'] is not False
                or evidence['full_use_case_publication_ready'] is not False
                or len(actual_rows) != len(prepared.outcomes)):
            raise ValueError('Complete dispatch must retain all blocked metadata outcomes.')
        for actual, expected in zip(actual_rows, prepared.outcomes):
            if actual['dispatch_state'] != 'committed' or actual['result'] != expected.as_record():
                raise ValueError('A durable entity outcome differs from the validated typed result.')
        counts = dict(Counter(row['result']['status'] for row in actual_rows))
        if counts != {'blocked': len(prepared.outcomes)}:
            raise ValueError('This real frozen workload must retain all metadata blockers.')
        if receipt['evidence_sha256'] != r.sha256(n.RECEIPT_DOMAIN + r.encode(evidence)):
            raise ValueError('Typed evidence digest does not match its complete object.')
        (part_output / 'receipt.private.json').write_bytes(complete_bytes)
        instance_ids.append(receipt['journal_observation']['instance_id'])
        full_evidence.append(evidence)
        part_reports.append({'sequence': sequence, 'entities': len(actual_rows),
            'context_sha256': prepared.receiver.context_sha256,
            'typed_evidence_sha256': receipt['evidence_sha256'],
            'capture_report_sha256': prepared.report_sha256, 'outcome_counts': counts,
            'complete_inspection_receipt_equal': True, 'complete_resume_receipt_equal': True,
            'all_committed_state_bytes_unchanged': True,
            'create_ns': created_ns, 'complete_resume_ns': resumed_ns})
    if (identity.installed_implementation_identity() != EXPECTED_RECEIVER
            or n.installed_implementation_identity() != EXPECTED_ADAPTER
            or n.installed_source_inventory() != inventory
            or hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != runner_sha):
        raise ValueError('Execution or experiment source changed; no passing report is emitted.')
    deterministic_parts = [{k: v for k, v in part.items() if k not in ('create_ns', 'complete_resume_ns')}
                           for part in part_reports]
    deterministic = {'schema': 'ELF-NOTION-RECEIVER-CAPTURE-EXPERIMENT-1', 'checkpoint': '004',
        'source_sha256': index['source_sha256'], 'canonical_source_sha256': index['canonical_source_sha256'],
        'index_sha256': EXPECTED_INDEX, 'coverage_sha256': index['coverage']['sha256'],
        'receiver_implementation_sha256': EXPECTED_RECEIVER, 'adapter_implementation_sha256': EXPECTED_ADAPTER,
        'experiment_source_sha256': runner_sha, 'part_count': 7, 'entity_count': 12185,
        'all_artifacts_rehashed': len(files), 'all_parts_preflight_before_first_state': True,
        'outcome_counts': {'blocked': 12185}, 'existing_frozen_coverage_rows_match': True,
        'complete_part_evidence_sha256': r.sha256(FULL_EVIDENCE_DOMAIN + r.encode(full_evidence)),
        'parts': deterministic_parts, 'entire_workspace_coverage_verified': False,
        'full_use_case_publication_ready': False, 'multipart_atomicity_claimed': False}
    if len(set(instance_ids)) != len(instance_ids):
        raise ValueError('Fresh independent journal instances unexpectedly repeat.')
    public_report = {'deterministic_evidence': deterministic,
        'evidence_sha256': r.sha256(EVIDENCE_DOMAIN + r.encode(deterministic)),
        'observations': {'python': platform.python_version(), 'platform': platform.system(),
            'machine': platform.machine(), 'preflight_ns': preflight_ns,
            'total_ns': time.monotonic_ns() - started,
            'part_times': [{'sequence': v['sequence'], 'create_ns': v['create_ns'],
                            'complete_resume_ns': v['complete_resume_ns']} for v in part_reports],
            'timing_scope': 'single shared-host experiment; no latency or causal comparison guarantee'},
        'assertions_passed': True, 'raw_entity_evidence_private': True,
        'all_instances_distinct_within_run': len(set(instance_ids)) == len(instance_ids)}
    (output / 'experiment-summary.json').write_bytes(r.encode(public_report))
    (output / 'operational-instances.private.json').write_bytes(r.encode(instance_ids))
    print(json.dumps({'python': platform.python_version(), 'parts': 7, 'entities': 12185,
                      'outcomes': {'blocked': 12185}, 'evidence_sha256': public_report['evidence_sha256'],
                      'assertions_passed': True, 'publication_ready': False}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
