package elf_test

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"

	elf "elf.local/protocol"
)

func fixture(t *testing.T, name string) []byte {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("..", name))
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func record(t *testing.T, module string, changes map[string]any) []byte {
	t.Helper()
	value := map[string]any{
		"schema": elf.Schema, "module_id": module, "vector_type": "protocol_test",
		"status": "CRYSTALLINE", "directive": "TST-01 for Test Agent: Preserve the specified artifact.",
	}
	for key, item := range changes {
		value[key] = item
	}
	raw, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return append(raw, '\n')
}

func mustLoad(t *testing.T, raw []byte) *elf.Manifest {
	t.Helper()
	m, err := elf.LoadManifest(raw)
	if err != nil {
		t.Fatal(err)
	}
	return m
}

func assertRejected(t *testing.T, raw []byte, code string) {
	t.Helper()
	m, err := elf.LoadManifest(raw)
	if err == nil || m != nil {
		t.Fatalf("expected complete rejection, got manifest=%v error=%v", m, err)
	}
	var rejection *elf.Error
	if !errors.As(err, &rejection) {
		t.Fatalf("unstructured error: %T", err)
	}
	if code != "" && rejection.Code != code {
		t.Fatalf("code=%q, want %q", rejection.Code, code)
	}
}

func TestGoldenConformance(t *testing.T) {
	source := fixture(t, "examples/conformance.jsonl")
	wantCanonical := fixture(t, "tests/golden/conformance.canonical.jsonl")
	wantPlan := fixture(t, "tests/golden/conformance.plan.json")
	var hashes struct {
		Source    string   `json:"source_sha256"`
		Canonical string   `json:"canonical_sha256"`
		Plan      string   `json:"plan_sha256"`
		Order     []string `json:"module_order"`
	}
	if err := json.Unmarshal(fixture(t, "tests/golden/conformance.hashes.json"), &hashes); err != nil {
		t.Fatal(err)
	}
	m := mustLoad(t, source)
	if !bytes.Equal(m.CanonicalBytes(), wantCanonical) {
		t.Fatal("canonical bytes differ from existing Python golden")
	}
	plan, err := elf.PlanBytes(m)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(plan, wantPlan) {
		t.Fatal("plan bytes differ from existing Python golden")
	}
	if m.SourceSHA256() != hashes.Source || m.CanonicalSHA256() != hashes.Canonical {
		t.Fatal("manifest digest mismatch")
	}
	sum := sha256.Sum256(plan)
	if hex.EncodeToString(sum[:]) != hashes.Plan {
		t.Fatal("plan digest mismatch")
	}
	fragments := m.Fragments()
	if len(fragments) != len(hashes.Order) {
		t.Fatal("fragment count mismatch")
	}
	for index, id := range hashes.Order {
		if fragments[index].ModuleID() != id {
			t.Fatal("source order changed")
		}
	}
	if err := elf.VerifyPlan(m, wantPlan); err != nil {
		t.Fatal(err)
	}
}

func TestStrictRejections(t *testing.T) {
	good := record(t, "EXAMPLE-01", nil)
	cases := []struct {
		name string
		raw  []byte
		code string
	}{
		{"empty", nil, "empty_manifest"},
		{"bom", append([]byte{0xEF, 0xBB, 0xBF}, good...), "utf8_bom"},
		{"invalid utf8", []byte{0xFF}, "invalid_utf8"},
		{"blank", []byte(" \t\r\n"), "blank_record"},
		{"terminal blank", append(append([]byte{}, good...), '\n'), "blank_record"},
		{"scalar", []byte(`"text"`), "not_object"},
		{"array", []byte(`[]`), "not_object"},
		{"null", []byte(`null`), "not_object"},
		{"trailing", append(append([]byte{}, good...), []byte(`{}`)...), "missing_field"},
		{"duplicate", bytes.Replace(good, []byte(`"module_id":`), []byte(`"module_id":"old","module_id":`), 1), "duplicate_key"},
		{"escaped duplicate", bytes.Replace(good, []byte(`"module_id":`), []byte(`"\u006dodule_id":"old","module_id":`), 1), "duplicate_key"},
		{"exact case", record(t, "A", map[string]any{"Schema": elf.Schema}), "unknown_field"},
		{"unknown", record(t, "A", map[string]any{"extension": "unsupported"}), "unknown_field"},
		{"wrong type", record(t, "A", map[string]any{"notes": true}), "field_type"},
		{"null notes", record(t, "A", map[string]any{"notes": nil}), "field_type"},
		{"schema", record(t, "A", map[string]any{"schema": "ESF-2026-GEN-V2"}), "schema_mismatch"},
		{"draft", record(t, "A", map[string]any{"status": "DRAFT"}), "unsupported_status"},
		{"superseded", record(t, "A", map[string]any{"status": "SUPERSEDED"}), "unsupported_status"},
		{"vector", record(t, "A", map[string]any{"vector_type": "has-dash"}), "vector_type"},
		{"directive", record(t, "A", map[string]any{"directive": "Do something"}), "directive_syntax"},
		{"NaN", bytes.Replace(good, []byte(`"CRYSTALLINE"`), []byte(`NaN`), 1), "non_finite_number"},
		{"Infinity", bytes.Replace(good, []byte(`"CRYSTALLINE"`), []byte(`Infinity`), 1), "non_finite_number"},
		{"nested", record(t, "A", map[string]any{"notes": []string{"nested"}}), "nested_value"},
		{"deep nesting", []byte(strings.Repeat("[", 100000) + "0" + strings.Repeat("]", 100000)), "nested_value"},
	}
	for _, test := range cases {
		t.Run(test.name, func(t *testing.T) { assertRejected(t, test.raw, test.code) })
	}
	assertRejected(t, append(append([]byte{}, good...), good...), "duplicate_module_id")
	for _, required := range []string{"schema", "module_id", "vector_type", "status", "directive"} {
		var value map[string]any
		if err := json.Unmarshal(good, &value); err != nil {
			t.Fatal(err)
		}
		delete(value, required)
		raw, err := json.Marshal(value)
		if err != nil {
			t.Fatal(err)
		}
		assertRejected(t, raw, "missing_field")
	}
}

func TestSurrogateAndUTF8Validation(t *testing.T) {
	base := record(t, "A", map[string]any{"notes": "MARKER"})
	for _, escaped := range []string{`\ud800`, `\udfff`, `\ud800x`, `\ud800\u0041`, `\ud800\ud800\udc00`} {
		t.Run(escaped, func(t *testing.T) {
			assertRejected(t, bytes.Replace(base, []byte("MARKER"), []byte(escaped), 1), "invalid_unicode")
		})
	}
	for _, escaped := range []string{`\uZZZZ`, `\u123`, `\q`} {
		assertRejected(t, bytes.Replace(base, []byte("MARKER"), []byte(escaped), 1), "invalid_json")
	}
	paired := mustLoad(t, bytes.Replace(base, []byte("MARKER"), []byte(`\ud83d\ude80`), 1))
	literal := mustLoad(t, bytes.Replace(base, []byte("MARKER"), []byte("🚀"), 1))
	if !bytes.Equal(paired.CanonicalBytes(), literal.CanonicalBytes()) {
		t.Fatal("valid surrogate pair differs from literal scalar")
	}
	notes, ok := paired.Fragments()[0].Notes()
	if !ok || notes != "🚀" {
		t.Fatal("surrogate pair not preserved")
	}
	assertRejected(t, bytes.Replace(base, []byte("MARKER"), []byte{0xED, 0xA0, 0x80}, 1), "invalid_utf8")
	_ = mustLoad(t, record(t, "A", map[string]any{"notes": "�"}))
}

func TestCanonicalEscapingAndUnicode(t *testing.T) {
	notes := "<>&\u2028\u2029é e\u0301 🚀 / \\\"\b\f\n\r\t\x00\x01\x1f\x7f"
	m := mustLoad(t, record(t, " A / module ", map[string]any{"notes": notes}))
	canonical := m.CanonicalBytes()
	for _, preserved := range []string{"<>&", "\u2028\u2029", "é e\u0301", "🚀", "/"} {
		if !bytes.Contains(canonical, []byte(preserved)) {
			t.Fatalf("literal text %q was not preserved", preserved)
		}
	}
	for _, escaped := range []string{`\u2028`, `\u2029`, `\u003c`, `\u003e`, `\u0026`} {
		if bytes.Contains(canonical, []byte(escaped)) {
			t.Fatalf("unexpected escape %q", escaped)
		}
	}
	if !bytes.Contains(canonical, []byte(`\b\f\n\r\t\u0000\u0001\u001f`)) {
		t.Fatal("control escaping differs")
	}
	var decoded map[string]string
	if err := json.Unmarshal(canonical, &decoded); err != nil {
		t.Fatal(err)
	}
	if decoded["notes"] != notes || decoded["module_id"] != " A / module " {
		t.Fatal("text was changed")
	}
	nfc := mustLoad(t, record(t, "A", map[string]any{"notes": "é"}))
	nfd := mustLoad(t, record(t, "A", map[string]any{"notes": "e\u0301"}))
	if nfc.CanonicalSHA256() == nfd.CanonicalSHA256() {
		t.Fatal("Unicode was normalized")
	}
}

func TestPythonWhitespaceCompatibility(t *testing.T) {
	spaces := []rune{0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x1C, 0x1D, 0x1E, 0x1F, 0x20, 0x85, 0xA0, 0x1680, 0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005, 0x2006, 0x2007, 0x2008, 0x2009, 0x200A, 0x2028, 0x2029, 0x202F, 0x205F, 0x3000}
	for _, r := range spaces {
		s := string(r)
		assertRejected(t, record(t, s, nil), "empty_field")
		assertRejected(t, record(t, "A", map[string]any{"directive": "TST-01 for " + s + "Agent: Build x."}), "directive_syntax")
		assertRejected(t, record(t, "A", map[string]any{"directive": "TST-01 for Agent: " + s}), "directive_syntax")
		_ = mustLoad(t, record(t, "A", map[string]any{"notes": s}))
	}
	for _, r := range []rune{0x180E, 0x200B, 0x2060, 0xFEFF} {
		_ = mustLoad(t, record(t, string(r), nil))
	}
}

func TestLimitsAndWholeManifestRejection(t *testing.T) {
	raw := record(t, "A", nil)
	limits := elf.Limits{MaxManifestBytes: len(raw), MaxLineBytes: len(raw) - 1, MaxRecords: 1}
	if _, err := elf.LoadManifestWithLimits(raw, limits); err != nil {
		t.Fatal(err)
	}
	for _, limits := range []elf.Limits{
		{}, {MaxManifestBytes: len(raw) - 1, MaxLineBytes: len(raw), MaxRecords: 1},
		{MaxManifestBytes: len(raw), MaxLineBytes: len(raw) - 2, MaxRecords: 1},
		{MaxManifestBytes: -1, MaxLineBytes: 1, MaxRecords: 1},
	} {
		m, err := elf.LoadManifestWithLimits(raw, limits)
		if err == nil || m != nil {
			t.Fatal("bad limit did not reject")
		}
	}
	two := append(append([]byte{}, raw...), record(t, "B", nil)...)
	m, err := elf.LoadManifestWithLimits(two, elf.Limits{MaxManifestBytes: len(two), MaxLineBytes: len(two), MaxRecords: 1})
	if err == nil || m != nil {
		t.Fatal("record bound ignored")
	}
	assertRejected(t, append(append([]byte{}, raw...), []byte("broken\n")...), "invalid_json")
	assertRejected(t, append(append([]byte{}, raw...), 0xFF), "invalid_utf8")
}

func TestCopySafetyAndConcurrentReads(t *testing.T) {
	raw := record(t, "A", map[string]any{"notes": "Open owner decision."})
	m := mustLoad(t, raw)
	want, err := elf.PlanBytes(m)
	if err != nil {
		t.Fatal(err)
	}
	raw[0] = '!'
	canonical := m.CanonicalBytes()
	canonical[0] = '!'
	fragments := m.Fragments()
	fragments[0] = elf.Fragment{}
	mapping := m.Fragments()[0].Record()
	mapping["directive"] = "changed"
	plan, err := elf.MakePlan(m)
	if err != nil {
		t.Fatal(err)
	}
	plan["fragments"].([]any)[0].(map[string]any)["record"].(map[string]string)["notes"] = "changed"
	got, err := elf.PlanBytes(m)
	if err != nil || !bytes.Equal(got, want) {
		t.Fatal("accessor or input aliases changed manifest")
	}
	var wg sync.WaitGroup
	for i := 0; i < 16; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := 0; j < 20; j++ {
				got, err := elf.PlanBytes(m)
				if err != nil || !bytes.Equal(got, want) {
					t.Error("concurrent plan mismatch")
				}
			}
		}()
	}
	wg.Wait()
}

func TestNotesPresenceOrderAndSourceFormatting(t *testing.T) {
	absent := mustLoad(t, record(t, "A", nil))
	empty := mustLoad(t, record(t, "A", map[string]any{"notes": ""}))
	if _, present := absent.Fragments()[0].Notes(); present {
		t.Fatal("absent notes defaulted")
	}
	if text, present := empty.Fragments()[0].Notes(); !present || text != "" {
		t.Fatal("empty notes lost")
	}
	if absent.CanonicalSHA256() == empty.CanonicalSHA256() {
		t.Fatal("notes presence not hashed")
	}
	raw := append(record(t, "B", nil), record(t, "A", nil)...)
	lf := mustLoad(t, raw)
	crlf := mustLoad(t, bytes.ReplaceAll(raw, []byte{'\n'}, []byte{'\r', '\n'}))
	if lf.Fragments()[0].ModuleID() != "B" || lf.Fragments()[1].ModuleID() != "A" {
		t.Fatal("record order changed")
	}
	if lf.SourceSHA256() == crlf.SourceSHA256() || lf.CanonicalSHA256() != crlf.CanonicalSHA256() {
		t.Fatal("source/content identities conflated")
	}
	plan, err := elf.PlanBytes(lf)
	if err != nil {
		t.Fatal(err)
	}
	if err := elf.VerifyPlan(crlf, plan); err == nil {
		t.Fatal("source-bound plan accepted different source formatting")
	}
}

func TestExactPlanVerificationAndInvalidManifest(t *testing.T) {
	m := mustLoad(t, record(t, "A", nil))
	plan, err := elf.PlanBytes(m)
	if err != nil {
		t.Fatal(err)
	}
	if err := elf.VerifyPlan(m, plan); err != nil {
		t.Fatal(err)
	}
	for _, tampered := range [][]byte{
		append(append([]byte{}, plan...), ' '), plan[:len(plan)-1], []byte("{}\n"),
		bytes.Replace(plan, []byte("Preserve"), []byte("Destroy"), 1),
		bytes.Replace(plan, []byte("plan_only"), []byte("done"), 1),
	} {
		if err := elf.VerifyPlan(m, tampered); err == nil {
			t.Fatal("tampered plan was accepted")
		}
	}
	for _, invalid := range []*elf.Manifest{nil, {}} {
		if plan, err := elf.MakePlan(invalid); err == nil || plan != nil {
			t.Fatal("unvalidated manifest accepted")
		}
	}
}
