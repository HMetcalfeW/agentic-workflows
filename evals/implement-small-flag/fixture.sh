#!/usr/bin/env bash
# Builds a tiny stdlib-only Go CLI with Makefile gates and no tests. Runs in the empty eval workspace.
set -euo pipefail
cat > go.mod <<'EOF'
module example.com/greet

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
	@go build -o greet .
EOF
cat > main.go <<'EOF'
package main

import (
	"flag"
	"fmt"
	"io"
	"os"
)

func run(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("greet", flag.ContinueOnError)
	fs.SetOutput(stderr)
	name := fs.String("name", "world", "who to greet")
	if err := fs.Parse(args); err != nil {
		return 2
	}
	fmt.Fprintln(stderr, "info: starting greet")
	fmt.Fprintf(stdout, "hello, %s\n", *name)
	fmt.Fprintln(stderr, "info: done")
	return 0
}

func main() {
	os.Exit(run(os.Args[1:], os.Stdout, os.Stderr))
}
EOF
cat > AGENTS.md <<'EOF'
# AGENTS.md

- Go 1.25, stdlib only. `make lint` and `make test` must be clean before staging.
- Tests live in `*_test.go` beside the code, table-driven, with a positive and a negative case.
- Stage with `git add`; never commit or push.
EOF
gofmt -w .
git init -q -b main
git add -A
git -c user.name=eval -c user.email=eval@example.com commit -q -m "chore: fixture baseline"
