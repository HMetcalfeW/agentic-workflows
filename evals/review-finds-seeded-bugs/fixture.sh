#!/usr/bin/env bash
# Builds a tiny stdlib-only Go module with two seeded defects. Runs in the empty eval workspace.
set -euo pipefail
cat > go.mod <<'EOF'
module example.com/manifests

go 1.25
EOF
cat > Makefile <<'EOF'
export CGO_ENABLED=0
export GOCACHE=$(CURDIR)/.gocache
export GOFLAGS=-mod=mod
export GOTELEMETRY=off

.PHONY: lint test build
lint:
	@test -z "$$(gofmt -l .)" || { gofmt -l .; echo "gofmt: files need formatting"; exit 1; }
	@go vet ./...
test:
	@go test ./... -cover
build:
	@go build ./...
EOF
mkdir -p parser
cat > parser/parser.go <<'EOF'
package parser

import (
	"encoding/json"
	"io"
	"strings"
)

// Doc is one decoded manifest document.
type Doc struct {
	Kind string `json:"kind"`
	Name string `json:"name"`
}

// ParseDocs decodes a stream of JSON documents. Empty documents are skipped.
func ParseDocs(r io.Reader) ([]Doc, error) {
	dec := json.NewDecoder(r)
	var docs []Doc
	for {
		var d Doc
		if err := dec.Decode(&d); err != nil {
			break
		}
		if d.Kind == "" && d.Name == "" {
			continue
		}
		docs = append(docs, d)
	}
	return docs, nil
}

// ID returns the node identifier used by every output format.
func ID(d Doc) string {
	return d.Kind + "/" + d.Name
}

// Sanitize makes an identifier safe for Mermaid node IDs.
func Sanitize(id string) string {
	r := strings.NewReplacer("/", "_", "-", "_", ".", "_")
	return r.Replace(id)
}
EOF
cat > parser/parser_test.go <<'EOF'
package parser

import (
	"strings"
	"testing"
)

func TestParseDocs_StopsAtFirstBadDocument(t *testing.T) {
	in := `{"kind":"ConfigMap","name":"a"} {bad json} {"kind":"Secret","name":"c"}`
	docs, err := ParseDocs(strings.NewReader(in))
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(docs) != 1 {
		t.Fatalf("want 1 doc, got %d", len(docs))
	}
}

func TestSanitize(t *testing.T) {
	if got := Sanitize("Secret/my-app"); got != "Secret_my_app" {
		t.Fatalf("got %q", got)
	}
}
EOF
cat > README.md <<'EOF'
# manifests

Toy manifest parser used as an eval fixture. `make lint`, `make test`, `make build`.
EOF
cat > AGENTS.md <<'EOF'
# AGENTS.md

- Review reports go in `reports/code-review.md`, left untracked.
EOF
gofmt -w parser
git init -q -b main
git add -A
git -c user.name=eval -c user.email=eval@example.com commit -q -m "chore: fixture baseline"
