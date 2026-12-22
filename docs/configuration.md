# Configuration

toolmemo reads one JSON file: the usual `mcpServers` block, a cache policy per tool, and an optional
`toolmemo` block. Pass it with `--config` or `TOOLMEMO_CONFIG`. Unknown fields are rejected.

```json
{
  "mcpServers": {
    "airspace": {
      "command": "python",
      "args": ["scripts/mock_upstream_server.py"],
      "tools": {
        "browser_lookup": {
          "cache": true,
          "ttl_seconds": 600,
          "semantic_args": ["query"],
          "normalize_args": ["site", "location", "date"],
          "tags": ["airspace:{location}:{date}"]
        },
        "update_airspace_notice": {"invalidates": ["airspace:{location}:{date}"]}
      }
    }
  },
  "toolmemo": {"similarity_threshold": 0.75, "storage": "memory"}
}
```

[`examples/mock-upstream.json`](../examples/mock-upstream.json) is a complete file you can run from the
repo root. Every field is defined in [`toolmemo/proxy_config.py`](../toolmemo/proxy_config.py).

## Tools

| Field | Meaning |
| :--- | :--- |
| `cache` | `true` to cache. Off by default |
| `ttl_seconds` | How long an entry stays fresh. Default 3600 |
| `semantic_args` | Free-text arguments matched by similarity. All others must match exactly |
| `normalize_args` | Arguments compared ignoring case, whitespace, URL form and date format. `["*"]` means all |
| `tags` | Labels for stored entries. `{arg}` is filled from the call |
| `invalidates` | Tags cleared after this tool succeeds |
| `scope` | `shared` (default) or `caller`, which keeps a separate cache per caller |

Cache only tools whose result depends on nothing but their arguments. A tool that changes state, such
as a browser's `navigate`, is not safe to cache.

## Sensitive results

- **Sharing.** With the default `scope: "shared"`, everyone using the same toolmemo process or SQLite
  file can be served the same cached result. For tools that return per-user data, leave caching off or
  set `scope: "caller"`. Over HTTP that is a security boundary only with
  [named tokens](#http-and-security).
- **Storage.** Arguments and results are stored unencrypted, in memory or in the SQLite file.
- **Errors.** Results marked `isError` are never cached. An error returned as a normal result, such as a
  login page, is cached until its TTL expires.
- **Secrets.** Don't cache tools that return credentials or tokens.

## Servers

| Field | Meaning |
| :--- | :--- |
| `command`, `args`, `env`, `cwd` | A stdio server |
| `url`, `headers` | A streamable HTTP server |
| `cache_read_only` | `true` caches every tool the server marks `readOnlyHint` |
| `scope`, `default_ttl_seconds` | Defaults for this server's tools |
| `call_timeout_seconds` | Fails a hung call for everyone waiting on it. Default 300 |

With more than one server, tools are exposed as `<server>__<tool>`.

## The `toolmemo` block

| Field | Default | Meaning |
| :--- | :--- | :--- |
| `similarity_threshold` | `0.75` | Minimum cosine similarity for `semantic_args` |
| `storage` | `memory` | `memory` or `sqlite` |
| `sqlite_path` | `toolmemo.db` | Use an absolute path; clients start servers from different folders |
| `max_records` | `10000` | Least recently used entries are dropped beyond this |
| `default_ttl_seconds` | `3600` | Used when neither the tool nor the server sets one |
| `admin_tools` | `false` | Adds the `toolmemo_stats` and `toolmemo_invalidate` tools |
| `annotate_hits` | `true` | Adds `_meta["toolmemo/cache"]` to results served from cache |

## Embedding model

`all-MiniLM-L6-v2` by default; change it with `TOOLMEMO_EMBEDDING_MODEL` and recalibrate the threshold.
If the model can't load, toolmemo logs one warning and matches free text exactly. Set
`TOOLMEMO_REQUIRE_MODEL=1` to refuse to start instead.

## HTTP and security

`--transport http` serves `http://127.0.0.1:8000/mcp`; change it with `--host` and `--port`.

- Binding a non-loopback address requires `TOOLMEMO_AUTH_TOKEN`, or
  `TOOLMEMO_AUTH_TOKENS="alice=tok1,bob=tok2"`. Every request then needs `Authorization: Bearer <token>`.
- `/health`, `/stats` and `/telemetry` are read-only. No CORS headers are sent.
- With `scope: "caller"`, the caller is the named token if there is one, otherwise the name the client
  gives itself. Without named tokens it is not a security boundary.
