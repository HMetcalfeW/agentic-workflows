# What the agents cost

`scripts/agent-usage.py` reads the session logs of Codex, Claude Code and Antigravity CLI on this
machine and prices them. It writes only to stdout and stderr, makes no network call and prints no
session titles or paths. It needs Python 3.9 or later.

**Costs are API list prices, not a bill.** A subscription is charged differently, so use the numbers
to compare one period with another.

## Weekly routine

Save a baseline, then compare each week with the one before. Dates are UTC days: `--since` is
included and `--until` is not.

```bash
mkdir -p ~/agent-usage
scripts/agent-usage.py --since 2026-03-02 --until 2026-03-09 --prs 5 --json > ~/agent-usage/2026-03-02.json

scripts/agent-usage.py --since 2026-03-09 --until 2026-03-16 --prs 7 \
  --compare ~/agent-usage/2026-03-02.json
```

Add `--json` to the second command to save that week as the next baseline.

The comparison shows each report's dates, days and cost per day. A period still in progress counts
only the time elapsed, and a warning says when the two reports cover different tools, either lacks
a fixed `--since` and `--until`, or a provider's prices were read on different dates.

Claude Code deletes old transcripts (after 30 days by default, set by `cleanupPeriodDays`), so a
week you did not save may be gone later. Saved reports hold your usage figures: keep them out of a
public repo.

`--prs N` adds cost per merged PR. Count them for each repo, with the first day of the period as
`DATE` (for a past week use `merged:DATE..LASTDAY`, which includes both days):

```bash
gh pr list -R OWNER/REPO --state merged --search "merged:>=DATE" --json number --jq length
```

`gh` lists at most 30 PRs unless you add `--limit`.

Other flags: `--tool codex|claude|agy` (repeatable) limits the report, and `--codex-home`,
`--claude-dir` and `--agy-dir` point at logs elsewhere. The defaults are `$CODEX_HOME` or
`~/.codex`, `$CLAUDE_CONFIG_DIR` or `~/.claude`, and `~/.gemini/antigravity-cli`.

## Terms

| Term | Meaning |
|---|---|
| request | One model response. It counts on the day of its own timestamp. |
| subagent | A thread another session started. Everything else is a main session. |
| context | All input tokens of a request, cached or not. |
| cached share | Part of the input read from the prompt cache. |
| compaction | The context was over 80,000 tokens and the next request's is under 60% of it. |
| idle re-write | After more than 5 minutes, a context over 20,000 tokens is sent again (at least 60% of it) with less than half of it read from cache. |
| extra cost | What the re-sent tokens cost above the cached-read price. |
| unpriced | Tokens of a model that is not in the price file. They are not in any cost. |
| assumed | Cost of a model with no published price, taken from the closest named one. |

Folders, files, lines, records and databases that cannot be read are skipped and counted on stderr.
Only lines that look like a usage or session record are checked. A record with more than 10^12 tokens
in one count, or a Codex record with more cached and written tokens than input, is skipped as bad.

Model and agent role names are printed without control characters, and a name containing `/` or `\`
is cut to its last part.

An Antigravity record with no token counts, from a request that failed or was cancelled, is left out
and counted apart from the undecodable ones. Its step time can still date a later record that has
none. A few are normal; a sudden large number may mean the format has changed.

## Prices

`scripts/agent-usage-prices.json` holds USD per million tokens for each provider, with the source
page and the date it was read. The report header gives that date, or one per provider when they
differ. To update a provider, read its source page, change the numbers and its date,
and update the table in `tests/test_agent_usage.py`. A `long` block applies to a whole request whose
context is over `over`. `same_as` reuses another entry's price, and `"assumed": true` marks a guess.
A model that is not listed is never guessed. A `[1m]` or `-YYYYMMDD` suffix is ignored.

## Antigravity

Its conversation databases hold undocumented data, decoded here without a schema, so a new version
of Antigravity CLI may change them. Records that no longer decode are counted. The databases are
opened read-only as they are on disk: if one has a non-empty `-wal` file, the report says that its
newest requests may be missing.
