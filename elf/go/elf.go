// Package elf independently implements the existing ELF-STRICT-1, ELF-C14N-1,
// and ELF-PLAN-1 local profiles. It validates data and produces plans; it never
// executes a directive or authenticates an author. It uses only the standard
// library and preserves the owner's five unresolved protocol decisions.
package elf

import (
	"bytes"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"regexp"
	"unicode/utf8"
)

const (
	Schema           = "ESF-2026-GEN-V3"
	ProtocolVersion  = "0.1.0"
	Profile          = "ELF-STRICT-1"
	Canonicalization = "ELF-C14N-1"
	CanonicalDomain  = "ELF-C14N-1\x00"
	PlanSchema       = "ELF-PLAN-1"
	MaxPlanBytes     = 64 * 1024 * 1024
)

var (
	vectorPattern    = regexp.MustCompile(`\A[a-z][a-z0-9]*(?:_[a-z0-9]+)*\z`)
	directivePattern = regexp.MustCompile(
		`\A([A-Z][A-Z0-9_]*-[0-9]{2,}) for ([^:\r\n]+): ([^\r\n]+)\z`,
	)
	requiredFields = [...]string{"schema", "module_id", "vector_type", "status", "directive"}
	allFields      = [...]string{"schema", "module_id", "vector_type", "status", "directive", "notes"}
)

// Error is a structured whole-input rejection. No raw input or local path is
// included in its diagnostic. Line is one-based; zero means not applicable.
type Error struct {
	Code    string
	Message string
	Line    int
	Field   string
}

func (e *Error) Error() string { return e.Message }

// Diagnostic returns a fresh map compatible with the Python CLI error schema.
func (e *Error) Diagnostic() map[string]any {
	result := map[string]any{"code": e.Code, "message": e.Message}
	if e.Line != 0 {
		result["line"] = e.Line
	}
	if e.Field != "" {
		result["field"] = e.Field
	}
	return result
}

func reject(code, message string, line int, field string) *Error {
	return &Error{Code: code, Message: message, Line: line, Field: field}
}

// Limits are explicit, inclusive resource bounds. Each must be positive.
// Passing a zero Limits value is an error; it does not substitute defaults.
type Limits struct {
	MaxManifestBytes int
	MaxLineBytes     int
	MaxRecords       int
}

// DefaultLimits returns a value copy, avoiding mutable global policy.
func DefaultLimits() Limits {
	return Limits{MaxManifestBytes: 8 * 1024 * 1024, MaxLineBytes: 1024 * 1024, MaxRecords: 10000}
}

// Fragment is an immutable record. All backing fields are private. Record
// returns a new mapping, and Notes distinguishes absent notes from empty notes.
type Fragment struct {
	schema, moduleID, vectorType, status, directive string
	notes                                           string
	hasNotes                                        bool
	code, target, work                              string
}

func (f Fragment) Schema() string        { return f.schema }
func (f Fragment) ModuleID() string      { return f.moduleID }
func (f Fragment) VectorType() string    { return f.vectorType }
func (f Fragment) Status() string        { return f.status }
func (f Fragment) Directive() string     { return f.directive }
func (f Fragment) DirectiveCode() string { return f.code }
func (f Fragment) Target() string        { return f.target }
func (f Fragment) Work() string          { return f.work }
func (f Fragment) Notes() (string, bool) { return f.notes, f.hasNotes }

func (f Fragment) Record() map[string]string {
	result := map[string]string{
		"schema": f.schema, "module_id": f.moduleID, "vector_type": f.vectorType,
		"status": f.status, "directive": f.directive,
	}
	if f.hasNotes {
		result["notes"] = f.notes
	}
	return result
}

// Manifest has no exported mutable backing data. Its zero value is not a
// validated manifest and is rejected by planning functions. Callers must own
// the input slice while LoadManifest copies it; no input aliases are retained.
type Manifest struct {
	fragments                     []Fragment
	sourceSHA256, canonicalSHA256 string
	canonical                     []byte
	validated                     bool
}

func (m *Manifest) SourceSHA256() string    { return m.sourceSHA256 }
func (m *Manifest) CanonicalSHA256() string { return m.canonicalSHA256 }
func (m *Manifest) FragmentCount() int      { return len(m.fragments) }
func (m *Manifest) CanonicalBytes() []byte  { return append([]byte(nil), m.canonical...) }
func (m *Manifest) Fragments() []Fragment   { return append([]Fragment(nil), m.fragments...) }

func digest(raw []byte) string {
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}

// pythonSpace pins Python 3's str.isspace/strip character set for this profile.
// Go unicode.IsSpace/strings.TrimSpace omit U+001C-U+001F and cannot replace it.
func pythonSpace(r rune) bool {
	return (r >= 0x09 && r <= 0x0D) || (r >= 0x1C && r <= 0x20) ||
		r == 0x85 || r == 0xA0 || r == 0x1680 || (r >= 0x2000 && r <= 0x200A) ||
		r == 0x2028 || r == 0x2029 || r == 0x202F || r == 0x205F || r == 0x3000
}

func blank(s string) bool {
	for _, r := range s {
		if !pythonSpace(r) {
			return false
		}
	}
	return true
}

func surroundingSpace(s string) bool {
	if s == "" {
		return false
	}
	first, _ := utf8.DecodeRuneInString(s)
	last, _ := utf8.DecodeLastRuneInString(s)
	return pythonSpace(first) || pythonSpace(last)
}

func allowedField(field string) bool {
	for _, allowed := range allFields {
		if field == allowed {
			return true
		}
	}
	return false
}

func validateRecord(value jsonValue, line int) (Fragment, error) {
	if value.kind != objectValue {
		return Fragment{}, reject("not_object", "Each record must be one JSON object.", line, "")
	}
	record := value.object
	for field := range record {
		if !allowedField(field) {
			return Fragment{}, reject("unknown_field", "The record contains a field unsupported by ELF-STRICT-1.", line, "")
		}
	}
	for _, field := range requiredFields {
		if _, present := record[field]; !present {
			return Fragment{}, reject("missing_field", "A required record field is missing.", line, field)
		}
	}
	for _, field := range allFields {
		item, present := record[field]
		if !present {
			continue
		}
		if item.kind != stringValue {
			return Fragment{}, reject("field_type", "ELF-STRICT-1 requires string field values.", line, field)
		}
		if !utf8.ValidString(item.text) {
			return Fragment{}, reject("invalid_unicode", "Unpaired Unicode surrogates are not accepted.", line, field)
		}
		if field != "notes" && blank(item.text) {
			return Fragment{}, reject("empty_field", "A required field must not be empty or whitespace-only.", line, field)
		}
	}
	if record["schema"].text != Schema {
		return Fragment{}, reject("schema_mismatch", "The record schema must be ESF-2026-GEN-V3.", line, "schema")
	}
	if record["status"].text != "CRYSTALLINE" {
		return Fragment{}, reject("unsupported_status", "Only the owner-defined CRYSTALLINE status is admitted by ELF-STRICT-1.", line, "status")
	}
	if !vectorPattern.MatchString(record["vector_type"].text) {
		return Fragment{}, reject("vector_type", "Vector types must use lowercase ASCII snake_case.", line, "vector_type")
	}
	parts := directivePattern.FindStringSubmatch(record["directive"].text)
	if len(parts) != 4 || surroundingSpace(parts[2]) || blank(parts[3]) {
		return Fragment{}, reject("directive_syntax", "Directives require CODE-NN for target: work, with a nonblank target and work.", line, "directive")
	}
	notes, hasNotes := record["notes"]
	return Fragment{
		schema: record["schema"].text, moduleID: record["module_id"].text,
		vectorType: record["vector_type"].text, status: record["status"].text,
		directive: record["directive"].text, notes: notes.text, hasNotes: hasNotes,
		code: parts[1], target: parts[2], work: parts[3],
	}, nil
}

// LoadManifest copies and validates the entire bounded input before returning
// a manifest. It never returns a partial result alongside an error.
func LoadManifest(raw []byte) (*Manifest, error) {
	return LoadManifestWithLimits(raw, DefaultLimits())
}

func LoadManifestWithLimits(raw []byte, limits Limits) (*Manifest, error) {
	if limits.MaxManifestBytes <= 0 || limits.MaxLineBytes <= 0 || limits.MaxRecords <= 0 {
		return nil, reject("invalid_limits", "All resource limits must be positive integers.", 0, "")
	}
	if len(raw) > limits.MaxManifestBytes {
		return nil, reject("manifest_too_large", "The manifest exceeds the input byte limit.", 0, "")
	}
	if len(raw) == 0 {
		return nil, reject("empty_manifest", "A manifest must contain at least one record.", 0, "")
	}
	snapshot := append([]byte(nil), raw...)
	if bytes.HasPrefix(snapshot, []byte{0xEF, 0xBB, 0xBF}) {
		return nil, reject("utf8_bom", "A UTF-8 byte-order mark is not accepted.", 1, "")
	}
	if !utf8.Valid(snapshot) {
		line := 1
		for remaining := snapshot; len(remaining) > 0; {
			r, size := utf8.DecodeRune(remaining)
			if r == utf8.RuneError && size == 1 {
				break
			}
			if r == '\n' {
				line++
			}
			remaining = remaining[size:]
		}
		return nil, reject("invalid_utf8", "The manifest must use strict UTF-8.", line, "")
	}
	count := bytes.Count(snapshot, []byte{'\n'})
	if snapshot[len(snapshot)-1] != '\n' {
		count++
	}
	if count > limits.MaxRecords {
		return nil, reject("too_many_records", "The manifest exceeds the record-count limit.", 0, "")
	}
	lines := bytes.Split(snapshot, []byte{'\n'})
	if len(lines[len(lines)-1]) == 0 {
		lines = lines[:len(lines)-1]
	}
	fragments := make([]Fragment, 0, len(lines))
	moduleIDs := make(map[string]struct{}, len(lines))
	var canonical bytes.Buffer
	for index, source := range lines {
		line := index + 1
		if len(source) > limits.MaxLineBytes {
			return nil, reject("line_too_large", "The record exceeds the line byte limit.", line, "")
		}
		if len(bytes.Trim(source, " \t\r")) == 0 {
			return nil, reject("blank_record", "Blank records are not accepted.", line, "")
		}
		value, err := parseRecord(source, line)
		if err != nil {
			return nil, err
		}
		fragment, err := validateRecord(value, line)
		if err != nil {
			return nil, err
		}
		if _, duplicate := moduleIDs[fragment.moduleID]; duplicate {
			return nil, reject("duplicate_module_id", "Module IDs must be unique within a manifest.", line, "module_id")
		}
		moduleIDs[fragment.moduleID] = struct{}{}
		fragments = append(fragments, fragment)
		encoded, err := canonicalJSON(fragment.Record())
		if err != nil {
			return nil, err
		}
		canonical.Write(encoded)
	}
	encoded := canonical.Bytes()
	contentHash := sha256.New()
	contentHash.Write([]byte(CanonicalDomain))
	contentHash.Write(encoded)
	return &Manifest{
		fragments: fragments, sourceSHA256: digest(snapshot),
		canonicalSHA256: hex.EncodeToString(contentHash.Sum(nil)),
		canonical:       encoded, validated: true,
	}, nil
}

// MakePlan returns fresh maps and slices, with no aliases to manifest storage.
func MakePlan(manifest *Manifest) (map[string]any, error) {
	if manifest == nil || !manifest.validated {
		return nil, reject("invalid_manifest", "Manifest must be returned by LoadManifest.", 0, "")
	}
	fragments := make([]any, len(manifest.fragments))
	for index, fragment := range manifest.fragments {
		fragments[index] = map[string]any{
			"sequence": index + 1, "record": fragment.Record(),
			"parsed_directive": map[string]any{
				"code": fragment.code, "target": fragment.target, "work": fragment.work,
			},
		}
	}
	return map[string]any{
		"plan_schema": PlanSchema, "protocol_version": ProtocolVersion,
		"record_schema": Schema, "validation_profile": Profile,
		"canonicalization": Canonicalization, "mode": "plan_only",
		"manifest": map[string]any{
			"source_sha256":    manifest.sourceSHA256,
			"canonical_sha256": manifest.canonicalSHA256,
			"fragment_count":   len(manifest.fragments),
		},
		"fragments": fragments,
	}, nil
}

// PlanBytes serializes the complete plan using the same bytes as Python.
func PlanBytes(manifest *Manifest) ([]byte, error) {
	plan, err := MakePlan(manifest)
	if err != nil {
		return nil, err
	}
	return canonicalJSON(plan)
}

// VerifyPlan compares all bytes with a reconstructed complete plan. It is an
// integrity check, not an author signature or an execution-success receipt.
func VerifyPlan(manifest *Manifest, expected []byte) error {
	if len(expected) > MaxPlanBytes {
		return reject("plan_too_large", "The plan exceeds the plan byte limit.", 0, "")
	}
	actual, err := PlanBytes(manifest)
	if err != nil {
		return err
	}
	if subtle.ConstantTimeCompare(actual, expected) != 1 {
		return reject("plan_mismatch", "The plan does not match the complete reconstructed plan.", 0, "")
	}
	return nil
}

// ValidationResult returns only deterministic validation metadata for the CLI.
func ValidationResult(manifest *Manifest) (map[string]any, error) {
	if manifest == nil || !manifest.validated {
		return nil, reject("invalid_manifest", "Manifest must be returned by LoadManifest.", 0, "")
	}
	return map[string]any{
		"ok": true, "schema": Schema, "validation_profile": Profile,
		"canonicalization": Canonicalization, "fragment_count": len(manifest.fragments),
		"source_sha256": manifest.sourceSHA256, "canonical_sha256": manifest.canonicalSHA256,
	}, nil
}
