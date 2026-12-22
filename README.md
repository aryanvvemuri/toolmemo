# toolmemo

[![CI](https://github.com/aryanvvemuri/toolmemo/actions/workflows/ci.yml/badge.svg)](https://github.com/aryanvvemuri/toolmemo/actions/workflows/ci.yml)

**A caching proxy for MCP servers that knows September 4 is not September 5.**

Agents repeat slow tool calls, and a semantic cache looks like the fix. But "restrictions for
September 4" and "restrictions for September 5" are 0.98 similar, so a cache that trusts similarity
answers today's question with yesterday's data. toolmemo reuses a result only when the structured
arguments (dates, IDs, places) match exactly. Similarity only decides whether the free text is a
paraphrase.

![Five concurrent calls become one upstream execution, a paraphrase hits the cache, and a query for a different date misses](https://raw.githubusercontent.com/aryanvvemuri/toolmemo/main/docs/demo.gif)

<sub>Recorded from a real run against a mock upstream with a 3 s injected delay: `python scripts/demo_clip.py`.</sub>

## Quick start

This puts a cache in front of the reference [fetch server](https://github.com/modelcontextprotocol/servers/tree/main/src/fetch).
It needs [uv](https://docs.astral.sh/uv/).

```bash
curl -fsSL -o toolmemo.json https://raw.githubusercontent.com/aryanvvemuri/toolmemo/main/examples/fetch.json
claude mcp add toolmemo -- uvx --from git+https://github.com/aryanvvemuri/toolmemo toolmemo --config "$PWD/toolmemo.json"
```

To use your own servers, move their entries from your client's `mcpServers` block into
`toolmemo.json` and mark the tools that are safe to cache. **Nothing is cached until you say so.**

```json
{
  "mcpServers": {
    "fetch": {
      "command": "uvx",
      "args": ["mcp-server-fetch"],
      "tools": {
        "fetch": {"cache": true, "ttl_seconds": 300}
      }
    }
  }
}
```

### Other clients

Use the absolute path to your `toolmemo.json`.

**Cursor** (`~/.cursor/mcp.json`), **Claude Code** (`.mcp.json`) and other clients that use `mcpServers`:

```json
{
  "mcpServers": {
    "toolmemo": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/aryanvvemuri/toolmemo", "toolmemo", "--config", "/path/to/toolmemo.json"]
    }
  }
}
```

**Codex** (`~/.codex/config.toml`) and **Grok Build** (`~/.grok/config.toml`):

```toml
[mcp_servers.toolmemo]
command = "uvx"
args = ["--from", "git+https://github.com/aryanvvemuri/toolmemo", "toolmemo", "--config", "/path/to/toolmemo.json"]
startup_timeout_sec = 60  # the first run downloads packages
```

### Paraphrase matching

Matching free text by meaning needs an embedding model, and therefore torch, so it is an extra.
Without it, free text must match exactly, apart from case and spacing.

```bash
uvx --from "toolmemo[semantic] @ git+https://github.com/aryanvvemuri/toolmemo" toolmemo --version
```

Run that once before adding it to a client: it downloads torch, which can outlast the client's startup
timeout. Then use the same `--from` value in your client config, and name the free-text
arguments in the tool's policy. All the others must still match:

```json
"browser_lookup": {"cache": true, "ttl_seconds": 600, "semantic_args": ["query"]}
```

## Results

| Measurement | Result |
| :--- | ---: |
| Real page read through Playwright MCP, uncached (median of 10 pages) | 840.2 ms |
| The same reads served from cache | 3.0 ms |
| 5 agents requesting the same uncached page at once | 1 page load |
| Near-miss pairs wrongly matched by similarity alone | 12/20 (60.0%) |
| Near-miss pairs wrongly matched by toolmemo | 0/20 (0.0%) |
| Paraphrases recognized at threshold 0.75 | 90.0% of 20 |

The matching figures come from 60 hand-written pairs: 20 paraphrases, 20 near-misses such as changed
dates, IDs and entities, and 20 unrelated. The 0.75 threshold was chosen on those same pairs, so
treat them as a calibration, not an independent benchmark.

Reports: [real pages](https://github.com/aryanvvemuri/toolmemo/blob/main/docs/benchmark_real_report.md) · [mock upstream](https://github.com/aryanvvemuri/toolmemo/blob/main/docs/benchmark_report.md) ·
[matching, with every near-miss pair](https://github.com/aryanvvemuri/toolmemo/blob/main/docs/calibration_report.md) · [startup and memory](https://github.com/aryanvvemuri/toolmemo/blob/main/docs/footprint_report.md).
[Reproduce them](https://github.com/aryanvvemuri/toolmemo#development) with one command each.

## How it works

```text
agents ── stdio / HTTP ──▶ toolmemo ──▶ your MCP servers
                             │
                             ├─ tool not marked cacheable ──▶ forward
                             ├─ same arguments, fresh, text matches ──▶ cached result
                             └─ otherwise ──▶ one upstream call, shared by all concurrent callers
```

- **TTLs** limit how long a result can be reused.
- **Invalidation:** a write tool clears the entries it affects, by tag.
- **Single-flight:** identical calls in progress share one execution.
- **Fail-open:** if the cache breaks, calls go straight to the upstream.

More in [how it works](https://github.com/aryanvvemuri/toolmemo/blob/main/docs/how-it-works.md) and the [configuration reference](https://github.com/aryanvvemuri/toolmemo/blob/main/docs/configuration.md).

## Questions

**Does it proxy my existing MCP servers?**
Yes, any stdio or streamable HTTP server. Tools are forwarded with their schemas unchanged. Resources
and prompts are not proxied yet.

**Does coalescing work across agents?**
Yes, when they share one toolmemo process. A stdio client starts its own process, so to share across
agents run one HTTP server and point every client at `http://127.0.0.1:8000/mcp`:

```bash
uvx --from git+https://github.com/aryanvvemuri/toolmemo toolmemo --config toolmemo.json --transport http
```

Separate stdio processes can share cached results through SQLite (in WAL mode), but not calls in
progress.

**What does the embedding model cost?**
Nothing unless a tool uses `semantic_args`. On an Apple silicon Mac, with packages already downloaded:

| Configuration | Handshake done | First tool call done | Memory |
| :--- | ---: | ---: | ---: |
| Exact arguments only (model never loaded) | 0.6 s | 0.6 s | 82 MB |
| With `semantic_args` (`all-MiniLM-L6-v2` loaded) | 0.6 s | 2.8 s | 606 MB |

Over stdio the model loads in the background, so it doesn't delay the handshake. Over HTTP it loads
once, before the server accepts connections.

**How does it know a tool changed something?**
You tell it. A write tool's `invalidates` tags clear matching entries after it succeeds; nothing is
detected automatically. Changes made outside toolmemo stay invisible until the TTL expires, so
choose TTLs you can live with.

**Does it cache errors, secrets or personal data?**
Results a tool marks as errors are never cached. Anything else from a tool you mark `"cache": true` is,
including a "please log in" page returned as a normal result. By default all callers share cached
results, and SQLite storage isn't encrypted. Don't cache tools that return secrets, and read
[sensitive results](https://github.com/aryanvvemuri/toolmemo/blob/main/docs/configuration.md#sensitive-results) before caching per-user data.

**Can it still return a wrong answer?**
It is designed to prevent stale and false-positive hits, but it can't rule them out. If the detail
that matters appears only in free text, only similarity protects you. Leave that argument out of
`semantic_args`. See [what can go wrong](https://github.com/aryanvvemuri/toolmemo/blob/main/docs/how-it-works.md#what-can-go-wrong).

## Development

```bash
git clone https://github.com/aryanvvemuri/toolmemo.git
cd toolmemo
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,semantic]"
pytest
```

| Command | What it does |
| :--- | :--- |
| `python scripts/run_demo.py --fast` | Checks every behavior above end to end |
| `python scripts/calibrate_threshold.py` | Reproduces the matching figures |
| `python scripts/benchmark_real.py` | Times real pages; needs Node, Chrome and a network |
| `python scripts/benchmark.py` | Times the mock upstream, with an injected 8 s delay |
| `python scripts/measure_footprint.py` | Measures startup and memory |

There is also a Streamlit playground for trying lookups by hand. It uses its own in-process cache and
does not show a running proxy: `pip install -e ".[dashboard,semantic]"`, then `streamlit run dashboard/app.py`.

Found a call that hits when it should miss?
[Open an issue](https://github.com/aryanvvemuri/toolmemo/issues) with the two calls. Those are the most
useful reports.

MIT licensed.

<!-- mcp-name: io.github.aryanvvemuri/toolmemo -->
