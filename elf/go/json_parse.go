package elf

import (
	"bytes"
	"unicode/utf8"
)

type valueKind uint8

const (
	primitiveValue valueKind = iota
	stringValue
	objectValue
	arrayValue
)

type jsonValue struct {
	kind   valueKind
	text   string
	object map[string]jsonValue
}

type member struct {
	key   string
	value jsonValue
}
type parser struct {
	raw      []byte
	at, line int
}

func (p *parser) invalid() *Error {
	return reject("invalid_json", "The record is not valid JSON.", p.line, "")
}

func jsonSpace(c byte) bool { return c == ' ' || c == '\t' || c == '\r' || c == '\n' }
func (p *parser) space() {
	for p.at < len(p.raw) && jsonSpace(p.raw[p.at]) {
		p.at++
	}
}
func (p *parser) take(c byte) bool {
	if p.at < len(p.raw) && p.raw[p.at] == c {
		p.at++
		return true
	}
	return false
}

// Nesting is impossible in valid string-only records. This preflight bounds
// decoder depth while treating every token inside a quoted string as data.
func rejectNesting(raw []byte, line int) error {
	quoted, escaped, depth := false, false, 0
	for _, c := range raw {
		if quoted {
			if escaped {
				escaped = false
			} else if c == '\\' {
				escaped = true
			} else if c == '"' {
				quoted = false
			}
		} else if c == '"' {
			quoted = true
		} else if c == '{' || c == '[' {
			depth++
			if depth > 1 {
				return reject("nested_value", "Nested JSON containers are not accepted by ELF-STRICT-1.", line, "")
			}
		} else if c == '}' || c == ']' {
			depth--
		}
	}
	return nil
}

func parseRecord(raw []byte, line int) (jsonValue, error) {
	if err := rejectNesting(raw, line); err != nil {
		return jsonValue{}, err
	}
	p := parser{raw: raw, line: line}
	p.space()
	value, err := p.value()
	if err != nil {
		return jsonValue{}, err
	}
	p.space()
	if p.at != len(raw) {
		return jsonValue{}, p.invalid()
	}
	return value, nil
}

func (p *parser) value() (jsonValue, error) {
	if p.at >= len(p.raw) {
		return jsonValue{}, p.invalid()
	}
	for _, token := range []string{"NaN", "Infinity", "-Infinity"} {
		if bytes.HasPrefix(p.raw[p.at:], []byte(token)) {
			return jsonValue{}, reject("non_finite_number", "Non-finite JSON number constants are not accepted.", p.line, "")
		}
	}
	switch p.raw[p.at] {
	case '"':
		text, err := p.string()
		return jsonValue{kind: stringValue, text: text}, err
	case '{':
		return p.object()
	case '[':
		return p.array()
	}
	for _, token := range []string{"true", "false", "null"} {
		if bytes.HasPrefix(p.raw[p.at:], []byte(token)) {
			p.at += len(token)
			return jsonValue{kind: primitiveValue}, nil
		}
	}
	if err := p.number(); err != nil {
		return jsonValue{}, err
	}
	return jsonValue{kind: primitiveValue}, nil
}

func (p *parser) number() error {
	p.take('-')
	if p.at >= len(p.raw) {
		return p.invalid()
	}
	if p.take('0') {
		// A subsequent digit is rejected by the surrounding delimiter check.
	} else {
		if p.raw[p.at] < '1' || p.raw[p.at] > '9' {
			return p.invalid()
		}
		for p.at < len(p.raw) && p.raw[p.at] >= '0' && p.raw[p.at] <= '9' {
			p.at++
		}
	}
	if p.take('.') {
		start := p.at
		for p.at < len(p.raw) && p.raw[p.at] >= '0' && p.raw[p.at] <= '9' {
			p.at++
		}
		if p.at == start {
			return p.invalid()
		}
	}
	if p.take('e') || p.take('E') {
		if !p.take('+') {
			p.take('-')
		}
		start := p.at
		for p.at < len(p.raw) && p.raw[p.at] >= '0' && p.raw[p.at] <= '9' {
			p.at++
		}
		if p.at == start {
			return p.invalid()
		}
	}
	return nil
}

func (p *parser) object() (jsonValue, error) {
	p.at++
	p.space()
	pairs := []member{}
	if !p.take('}') {
		for {
			if p.at >= len(p.raw) || p.raw[p.at] != '"' {
				return jsonValue{}, p.invalid()
			}
			key, err := p.string()
			if err != nil {
				return jsonValue{}, err
			}
			p.space()
			if !p.take(':') {
				return jsonValue{}, p.invalid()
			}
			p.space()
			value, err := p.value()
			if err != nil {
				return jsonValue{}, err
			}
			pairs = append(pairs, member{key: key, value: value})
			p.space()
			if p.take('}') {
				break
			}
			if !p.take(',') {
				return jsonValue{}, p.invalid()
			}
			p.space()
		}
	}
	result := make(map[string]jsonValue, len(pairs))
	for _, pair := range pairs {
		if _, duplicate := result[pair.key]; duplicate {
			return jsonValue{}, reject("duplicate_key", "Repeated JSON object keys are not accepted.", p.line, "")
		}
		result[pair.key] = pair.value
	}
	return jsonValue{kind: objectValue, object: result}, nil
}

func (p *parser) array() (jsonValue, error) {
	p.at++
	p.space()
	if p.take(']') {
		return jsonValue{kind: arrayValue}, nil
	}
	for {
		if _, err := p.value(); err != nil {
			return jsonValue{}, err
		}
		p.space()
		if p.take(']') {
			return jsonValue{kind: arrayValue}, nil
		}
		if !p.take(',') {
			return jsonValue{}, p.invalid()
		}
		p.space()
	}
}

func hexValue(c byte) (rune, bool) {
	switch {
	case c >= '0' && c <= '9':
		return rune(c - '0'), true
	case c >= 'a' && c <= 'f':
		return rune(c - 'a' + 10), true
	case c >= 'A' && c <= 'F':
		return rune(c - 'A' + 10), true
	default:
		return 0, false
	}
}

func (p *parser) hex4() (rune, error) {
	if len(p.raw)-p.at < 4 {
		return 0, p.invalid()
	}
	var result rune
	for i := 0; i < 4; i++ {
		n, valid := hexValue(p.raw[p.at+i])
		if !valid {
			return 0, p.invalid()
		}
		result = result*16 + n
	}
	p.at += 4
	return result, nil
}

// appendCodePoint preserves unpaired surrogate identity only in parser-local
// invalid UTF-8. Validation rejects it before returning any manifest. This
// matches Python's field-validation order without replacing it by U+FFFD.
func appendCodePoint(out []byte, r rune) []byte {
	if r >= 0xD800 && r <= 0xDFFF {
		return append(out, byte(0xE0|(r>>12)), byte(0x80|((r>>6)&0x3F)), byte(0x80|(r&0x3F)))
	}
	return utf8.AppendRune(out, r)
}

func (p *parser) string() (string, error) {
	if !p.take('"') {
		return "", p.invalid()
	}
	out := []byte{}
	for p.at < len(p.raw) {
		c := p.raw[p.at]
		p.at++
		if c == '"' {
			return string(out), nil
		}
		if c < 0x20 {
			return "", p.invalid()
		}
		if c != '\\' {
			out = append(out, c)
			continue
		}
		if p.at >= len(p.raw) {
			return "", p.invalid()
		}
		escape := p.raw[p.at]
		p.at++
		switch escape {
		case '"', '\\', '/':
			out = append(out, escape)
		case 'b':
			out = append(out, '\b')
		case 'f':
			out = append(out, '\f')
		case 'n':
			out = append(out, '\n')
		case 'r':
			out = append(out, '\r')
		case 't':
			out = append(out, '\t')
		case 'u':
			r, err := p.hex4()
			if err != nil {
				return "", err
			}
			if r >= 0xD800 && r <= 0xDBFF && len(p.raw)-p.at >= 6 && p.raw[p.at] == '\\' && p.raw[p.at+1] == 'u' {
				start := p.at
				p.at += 2
				low, err := p.hex4()
				if err != nil {
					return "", err
				}
				if low >= 0xDC00 && low <= 0xDFFF {
					r = 0x10000 + (r-0xD800)*0x400 + (low - 0xDC00)
				} else {
					p.at = start
				}
			}
			out = appendCodePoint(out, r)
		default:
			return "", p.invalid()
		}
	}
	return "", p.invalid()
}
