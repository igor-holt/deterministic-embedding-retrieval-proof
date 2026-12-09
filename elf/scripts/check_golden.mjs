// Independent positive-vector oracle. Uses Node built-ins, not the Python core.
// This checks fixed valid vectors only; it is not a second intake validator.
import fs from 'node:fs';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = fileURLToPath(new URL('../', import.meta.url));
const read = (name) => fs.readFileSync(path.join(root, name));
const raw = read('examples/conformance.jsonl');
const records = raw.toString('utf8').trimEnd().split('\n').map(JSON.parse);
const sorted = (value) => Array.isArray(value)
  ? value.map(sorted)
  : value && typeof value === 'object'
    ? Object.fromEntries(Object.keys(value).sort().map(key => [key, sorted(value[key])]))
    : value;
const sha256 = (bytes) => crypto.createHash('sha256').update(bytes).digest('hex');
const canonical = Buffer.from(records.map(record => JSON.stringify(sorted(record)) + '\n').join(''));
const hashes = JSON.parse(read('tests/golden/conformance.hashes.json'));

assert.equal(sha256(raw), hashes.source_sha256);
assert.equal(sha256(Buffer.concat([Buffer.from('ELF-C14N-1\0'), canonical])), hashes.canonical_sha256);
assert.deepEqual(canonical, read('tests/golden/conformance.canonical.jsonl'));

const plan = {
  plan_schema: 'ELF-PLAN-1',
  protocol_version: '0.1.0',
  record_schema: 'ESF-2026-GEN-V3',
  validation_profile: 'ELF-STRICT-1',
  canonicalization: 'ELF-C14N-1',
  mode: 'plan_only',
  manifest: {
    source_sha256: sha256(raw),
    canonical_sha256: hashes.canonical_sha256,
    fragment_count: records.length,
  },
  fragments: records.map((record, index) => {
    const match = record.directive.match(/^([A-Z][A-Z0-9_]*-[0-9]{2,}) for ([^:\r\n]+): ([^\r\n]+)$/);
    assert.ok(match);
    return {
      sequence: index + 1,
      record,
      parsed_directive: { code: match[1], target: match[2], work: match[3] },
    };
  }),
};
const encodedPlan = Buffer.from(JSON.stringify(sorted(plan)) + '\n');
assert.deepEqual(encodedPlan, read('tests/golden/conformance.plan.json'));
assert.equal(sha256(encodedPlan), hashes.plan_sha256);
console.log(JSON.stringify({ independent_node_oracle: 'PASS', node: process.version, ...hashes }));
