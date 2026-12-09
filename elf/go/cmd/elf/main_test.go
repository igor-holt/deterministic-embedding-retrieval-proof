package main

import (
	"bytes"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"testing"

	elf "elf.local/protocol"
)

func fixture(t *testing.T, name string) []byte {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("..", "..", "..", name))
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func TestCLIOutputsMatchGolden(t *testing.T) {
	source := fixture(t, "examples/conformance.jsonl")
	for _, item := range []struct{ command, expected string }{{"canonicalize", "tests/golden/conformance.canonical.jsonl"}, {"plan", "tests/golden/conformance.plan.json"}} {
		var out, errout bytes.Buffer
		code := run([]string{item.command, "-"}, bytes.NewReader(source), &out, &errout)
		if code != 0 || errout.Len() != 0 || !bytes.Equal(out.Bytes(), fixture(t, item.expected)) {
			t.Fatalf("%s failed: code=%d stderr=%s", item.command, code, errout.String())
		}
	}
	var out, errout bytes.Buffer
	if code := run([]string{"validate", "-"}, bytes.NewReader(source), &out, &errout); code != 0 {
		t.Fatal(code, errout.String())
	}
	var metadata map[string]any
	if err := json.Unmarshal(out.Bytes(), &metadata); err != nil {
		t.Fatal(err)
	}
	if metadata["ok"] != true || metadata["fragment_count"] != float64(2) {
		t.Fatal(metadata)
	}
}

func TestCLILateFailureHasNoStdout(t *testing.T) {
	raw := append(fixture(t, "examples/conformance.jsonl"), []byte("broken\n")...)
	for _, command := range []string{"validate", "canonicalize", "plan"} {
		var out, errout bytes.Buffer
		code := run([]string{command, "-"}, bytes.NewReader(raw), &out, &errout)
		if code != 2 || out.Len() != 0 {
			t.Fatalf("partial output: code=%d bytes=%d", code, out.Len())
		}
		var diagnostic map[string]any
		if err := json.Unmarshal(errout.Bytes(), &diagnostic); err != nil {
			t.Fatal(err)
		}
		if diagnostic["ok"] != false {
			t.Fatal(diagnostic)
		}
	}
}

func TestCLIVerifyFilesAndStdin(t *testing.T) {
	dir := t.TempDir()
	sourcePath := filepath.Join(dir, "source.jsonl")
	planPath := filepath.Join(dir, "plan.json")
	source := fixture(t, "examples/conformance.jsonl")
	plan := fixture(t, "tests/golden/conformance.plan.json")
	if err := os.WriteFile(sourcePath, source, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(planPath, plan, 0600); err != nil {
		t.Fatal(err)
	}
	for _, test := range []struct {
		args  []string
		input []byte
	}{{[]string{"verify", sourcePath, planPath}, nil}, {[]string{"verify", "-", planPath}, source}, {[]string{"verify", sourcePath, "-"}, plan}} {
		var out, errout bytes.Buffer
		if code := run(test.args, bytes.NewReader(test.input), &out, &errout); code != 0 {
			t.Fatal(code, errout.String())
		}
		var result map[string]any
		if err := json.Unmarshal(out.Bytes(), &result); err != nil {
			t.Fatal(err)
		}
		if result["plan_verified"] != true {
			t.Fatal(result)
		}
	}
}

func TestCLIArgumentIOAndBounds(t *testing.T) {
	for _, args := range [][]string{nil, {"verify", "-", "-"}, {"invalid"}, {"plan"}, {"plan", "-", "extra"}} {
		var out, errout bytes.Buffer
		if code := run(args, bytes.NewReader(nil), &out, &errout); code != 2 || out.Len() != 0 {
			t.Fatal(args, code)
		}
	}
	var out, errout bytes.Buffer
	missing := filepath.Join(t.TempDir(), "private-path.jsonl")
	if code := run([]string{"validate", missing}, bytes.NewReader(nil), &out, &errout); code != 3 || out.Len() != 0 {
		t.Fatal(code)
	}
	if bytes.Contains(errout.Bytes(), []byte("private-path")) {
		t.Fatal("path disclosed")
	}
	out.Reset()
	errout.Reset()
	tooLarge := bytes.Repeat([]byte{' '}, elf.DefaultLimits().MaxManifestBytes+1)
	if code := run([]string{"validate", "-"}, bytes.NewReader(tooLarge), &out, &errout); code != 2 || out.Len() != 0 {
		t.Fatal("bound ignored", code)
	}
}

type shortWriter struct{}

func (shortWriter) Write(p []byte) (int, error) { return 0, io.ErrShortWrite }

func TestCLIOutputFailureReturnsIOError(t *testing.T) {
	var errout bytes.Buffer
	code := run([]string{"validate", "-"}, bytes.NewReader(fixture(t, "examples/conformance.jsonl")), shortWriter{}, &errout)
	if code != 3 {
		t.Fatal(code)
	}
}
