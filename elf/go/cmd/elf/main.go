// Command elf validates and plans ELF manifests. It never executes directives.
package main

import (
	"encoding/json"
	"errors"
	"io"
	"os"
	"strings"

	elf "elf.local/protocol"
)

const usage = "Usage: elf validate MANIFEST | canonicalize MANIFEST | plan MANIFEST | verify MANIFEST PLAN\nUse - for one input from standard input. No command executes directives.\n"

func arguments(message string) *elf.Error { return &elf.Error{Code: "arguments", Message: message} }

func readInput(path string, limit int, kind string, stdin io.Reader) ([]byte, error) {
	stream := stdin
	if path != "-" {
		file, err := os.Open(path)
		if err != nil {
			return nil, err
		}
		defer file.Close()
		stream = file
	}
	raw, err := io.ReadAll(io.LimitReader(stream, int64(limit)+1))
	if err != nil {
		return nil, err
	}
	if len(raw) > limit {
		return nil, &elf.Error{Code: kind + "_too_large", Message: "The " + kind + " exceeds its input byte limit."}
	}
	return raw, nil
}

func jsonLine(value any) ([]byte, error) {
	// CLI metadata/diagnostics contain only internal ASCII names/messages and
	// hex digests. All user string serialization is delegated to the core.
	raw, err := json.Marshal(value)
	if err != nil {
		return nil, err
	}
	return append(raw, '\n'), nil
}

func execute(args []string, stdin io.Reader) ([]byte, error) {
	if len(args) == 0 {
		return nil, arguments("Invalid CLI arguments; use --help for usage.")
	}
	if args[0] == "--help" || args[0] == "-h" {
		return []byte(usage), nil
	}
	command := args[0]
	count := 1
	switch command {
	case "validate", "canonicalize", "plan":
	case "verify":
		count = 2
	default:
		return nil, arguments("Invalid CLI arguments; use --help for usage.")
	}
	positionals := []string{}
	terminated := false
	for _, arg := range args[1:] {
		if !terminated && arg == "--" {
			terminated = true
			continue
		}
		if !terminated && (arg == "--help" || arg == "-h") {
			return []byte(usage), nil
		}
		if !terminated && strings.HasPrefix(arg, "-") && arg != "-" {
			return nil, arguments("Invalid CLI arguments; use --help for usage.")
		}
		positionals = append(positionals, arg)
	}
	if len(positionals) != count {
		return nil, arguments("Invalid CLI arguments; use --help for usage.")
	}
	if command == "verify" && positionals[0] == "-" && positionals[1] == "-" {
		return nil, arguments("Only one input may use standard input.")
	}
	raw, err := readInput(positionals[0], elf.DefaultLimits().MaxManifestBytes, "manifest", stdin)
	if err != nil {
		return nil, err
	}
	manifest, err := elf.LoadManifest(raw)
	if err != nil {
		return nil, err
	}
	switch command {
	case "canonicalize":
		return manifest.CanonicalBytes(), nil
	case "plan":
		return elf.PlanBytes(manifest)
	default:
		result, err := elf.ValidationResult(manifest)
		if err != nil {
			return nil, err
		}
		if command == "verify" {
			expected, err := readInput(positionals[1], elf.MaxPlanBytes, "plan", stdin)
			if err != nil {
				return nil, err
			}
			if err := elf.VerifyPlan(manifest, expected); err != nil {
				return nil, err
			}
			result["plan_verified"] = true
		}
		return jsonLine(result)
	}
}

func run(args []string, stdin io.Reader, stdout, stderr io.Writer) int {
	out, err := execute(args, stdin)
	if err == nil {
		written, writeErr := stdout.Write(out)
		if writeErr == nil && written == len(out) {
			return 0
		}
		err = writeErr
		if err == nil {
			err = io.ErrShortWrite
		}
	}
	var rejection *elf.Error
	code := 2
	if !errors.As(err, &rejection) {
		code = 3
		rejection = &elf.Error{Code: "io_error", Message: "Unable to read input or write output."}
	}
	diagnostic, _ := jsonLine(map[string]any{"ok": false, "error": rejection.Diagnostic()})
	_, _ = stderr.Write(diagnostic)
	return code
}

func main() { os.Exit(run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr)) }
