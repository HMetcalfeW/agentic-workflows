#!/usr/bin/env bash
# Checks codex/config.block.toml: it parses, it merges into an existing config
# without breaking TOML, Codex loads it, and (macOS) the sandbox enforces the denies
# (.env files), keeps the credential directories read-only and limits the network to the
# listed domains.
# Everything runs in throwaway dirs; the real ~/.codex is never read.
set -u

here=$(cd "$(dirname "$0")" && pwd)
block=$here/../config.block.toml

pass=0
fail=0
ok() { pass=$((pass + 1)); }
bad() { echo "FAIL  $1"; fail=$((fail + 1)); }

py=
for c in python3 /opt/homebrew/bin/python3 python3.13 python3.12 python3.11; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import tomllib' 2>/dev/null; then
    py=$c
    break
  fi
done
[ -n "$py" ] || { echo "config-block-check: need python 3.11+ (tomllib)" >&2; exit 2; }

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# toml_get FILE EXPR   prints the Python expression result for the parsed file as JSON
toml_get() {
  "$py" -I -c '
import json, sys, tomllib
d = tomllib.load(open(sys.argv[1], "rb"))
print(json.dumps(eval(sys.argv[2], {"d": d})))
' "$1" "$2" 2>&1
}

expect() { # LABEL FILE EXPR WANT
  local got
  got=$(toml_get "$2" "$3")
  if [ "$got" = "$4" ]; then ok; else bad "$1: $3 want=$4 got=$got"; fi
}

# 1. the fragment alone
expect "fragment" "$block" 'd["default_permissions"]' '"agentic"'
expect "fragment" "$block" 'd["approvals_reviewer"]' '"auto_review"'
expect "fragment" "$block" 'd["project_doc_fallback_filenames"]' '["CLAUDE.md"]'
expect "fragment" "$block" 'd["project_doc_max_bytes"]' '65536'
expect "fragment" "$block" 'd["permissions"]["agentic"]["extends"]' '":workspace"'
# shellcheck disable=SC2088 # the literal ~ is the TOML key
for p in '~/.ssh' '~/.aws' '~/.gnupg' '~/.config/gh'; do
  expect "fragment" "$block" "d['permissions']['agentic']['filesystem']['$p']" '"read"'
done
for g in '**/*.env' '**/.env' '**/.env.*'; do
  expect "fragment" "$block" "d['permissions']['agentic']['filesystem'][':workspace_roots']['$g']" '"deny"'
done
expect "fragment" "$block" "d['permissions']['agentic']['network']['enabled']" 'true'
expect "fragment" "$block" "d['permissions']['agentic']['network']['domains']['api.github.com']" '"allow"'
expect "fragment" "$block" "d['features']['network_proxy']" 'true'
# negative: only api.github.com is listed, no top-level filesystem entry is "deny" (the credential
# directories are "read"), and the three .env globs are all "deny"
expect "fragment" "$block" "list(d['permissions']['agentic']['network']['domains'])" '["api.github.com"]'
expect "fragment" "$block" "sorted(k for k, v in d['permissions']['agentic']['filesystem'].items() if v == 'deny')" '[]'
expect "fragment" "$block" "sorted(d['permissions']['agentic']['filesystem'][':workspace_roots'].values())" '["deny", "deny", "deny"]'

# 2. inserted at the top of a config that already has keys and tables
cat >"$tmp/existing.toml" <<'EOF'
model = "gpt-5"
approval_policy = "on-request"

[projects."/tmp/example"]
trust_level = "trusted"

[permissions.other.filesystem]
"~/other" = "read"
EOF
{ cat "$block"; echo; cat "$tmp/existing.toml"; } >"$tmp/merged.toml"
expect "merged" "$tmp/merged.toml" 'd["model"]' '"gpt-5"'
expect "merged" "$tmp/merged.toml" 'd["default_permissions"]' '"agentic"'
expect "merged" "$tmp/merged.toml" 'd["approvals_reviewer"]' '"auto_review"'
expect "merged" "$tmp/merged.toml" 'd["projects"]["/tmp/example"]["trust_level"]' '"trusted"'
expect "merged" "$tmp/merged.toml" 'd["permissions"]["other"]["filesystem"]["~/other"]' '"read"'
expect "merged" "$tmp/merged.toml" 'd["permissions"]["agentic"]["extends"]' '":workspace"'

# 3. a duplicate key must break parsing (why bootstrap checks before inserting)
{ cat "$block"; echo 'default_permissions = ":workspace"'; } >"$tmp/dup.toml"
if toml_get "$tmp/dup.toml" 'd' | grep -qi 'duplicate\|invalid\|error'; then ok; else bad "duplicate key was accepted"; fi

# 4. Codex loads it
if command -v codex >/dev/null 2>&1; then
  mkdir -p "$tmp/home-ok" "$tmp/home-bad"
  cp "$tmp/merged.toml" "$tmp/home-ok/config.toml"
  if CODEX_HOME=$tmp/home-ok codex features list >/dev/null 2>&1; then ok; else bad "codex failed to load merged config"; fi
  sed 's/":workspace"/":no-such-profile"/' "$block" >"$tmp/home-bad/config.toml"
  if CODEX_HOME=$tmp/home-bad codex features list >/dev/null 2>&1; then bad "codex accepted a bad profile (load check is not strict)"; else ok; fi

  # 5. sandbox enforcement (macOS only)
  if [ "$(uname)" = Darwin ]; then
    mkdir -p "$tmp/home-sb" "$tmp/fakehome/.ssh" "$tmp/fakehome/.aws" "$tmp/fakehome/.gnupg" "$tmp/fakehome/.config/gh" "$tmp/ws/sub"
    cp "$block" "$tmp/home-sb/config.toml"
    for f in .env .env.local .env.example prod.env sub/x.env normal.txt; do echo "v" >"$tmp/ws/$f"; done
    for f in .ssh/k .aws/credentials .gnupg/k .config/gh/hosts.yml; do echo "v" >"$tmp/fakehome/$f"; done
    sb() { HOME=$tmp/fakehome CODEX_HOME=$tmp/home-sb codex sandbox -P agentic -C "$tmp/ws" cat "$1" 2>/dev/null; }
    if [ "$(sb normal.txt)" = v ]; then
      for f in .env .env.local prod.env sub/x.env; do
        if [ -z "$(sb "$f")" ]; then ok; else bad "sandbox let cat read $f"; fi
      done
      # .env.example stays blocked: a read entry does not reopen a path under a glob deny
      if [ -z "$(sb .env.example)" ]; then ok; else bad ".env.example became readable; update the comments and docs"; fi
      # the credential directories are readable (tools read their configuration there) ...
      for f in .ssh/k .aws/credentials .gnupg/k .config/gh/hosts.yml; do
        if [ "$(sb "$tmp/fakehome/$f")" = v ]; then ok; else bad "sandbox could not read ~/$f"; fi
      done
      # ... but not writable (control: the same write works inside the workspace)
      # shellcheck disable=SC2016  # $1 is for the inner sh
      sbw() { HOME=$tmp/fakehome CODEX_HOME=$tmp/home-sb codex sandbox -P agentic -C "$tmp/ws" sh -c 'echo w >> "$1"' sh "$1" >/dev/null 2>&1; }
      sbw "$tmp/ws/normal.txt"
      if [ "$(wc -l <"$tmp/ws/normal.txt" | tr -d ' ')" = 2 ]; then ok; else bad "sandbox write control: the workspace write did not work"; fi
      for f in .ssh/k .aws/credentials .gnupg/k .config/gh/hosts.yml; do
        sbw "$tmp/fakehome/$f"
        if [ "$(cat "$tmp/fakehome/$f")" = v ]; then ok; else bad "sandbox wrote to ~/$f"; fi
      done
      # network: the listed domain is reachable and an unlisted one is not (needs network_proxy).
      # Probe outside the sandbox first; offline, count a skip, not a pass.
      if command -v curl >/dev/null 2>&1 && curl -sS -o /dev/null --max-time 10 https://api.github.com 2>/dev/null; then
        sbn() { HOME=$tmp/fakehome CODEX_HOME=$tmp/home-sb codex sandbox -P agentic -C "$tmp/ws" curl -sS -o /dev/null -w '%{http_code}' --max-time 15 "$@" 2>/dev/null; }
        case "$(sbn https://api.github.com)" in 2* | 3* | 4*) ok ;; *) bad "sandbox could not reach api.github.com" ;; esac
        case "$(sbn https://example.com)" in 2* | 3*) bad "sandbox reached example.com, which is not in the domain list" ;; *) ok ;; esac
        # a direct connection that skips the proxy must fail: the sandbox, not the proxy, closes the rest
        case "$(sbn --noproxy '*' https://api.github.com)" in 2* | 3* | 4*) bad "sandbox made a direct connection past the proxy" ;; *) ok ;; esac
        # the same block without network_proxy must open every host: proves the feature is what enforces the
        # list. Probe example.com outside the sandbox first, so a network that blocks it upstream skips.
        if curl -sS -o /dev/null --max-time 10 https://example.com 2>/dev/null; then
          mkdir -p "$tmp/home-np"
          grep -v '^features\.network_proxy' "$block" >"$tmp/home-np/config.toml"
          case "$(HOME=$tmp/fakehome CODEX_HOME=$tmp/home-np codex sandbox -P agentic -C "$tmp/ws" curl -sS -o /dev/null -w '%{http_code}' --max-time 15 https://example.com 2>/dev/null)" in
            2* | 3*) ok ;;
            *) bad "without network_proxy the sandbox should reach example.com (docs say the list is not enforced)" ;;
          esac
        else
          echo "SKIP  config-block-check: example.com is not reachable outside the sandbox, skipping the no-proxy control"
        fi
      else
        echo "SKIP  config-block-check: offline (or no curl), skipping the sandbox network checks"
      fi
    else
      echo "SKIP  config-block-check: sandbox not usable here, skipping the enforcement checks"
    fi
  fi
else
  echo "SKIP  config-block-check: codex not found, skipping the load and sandbox checks"
fi

echo "config-block-check: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
