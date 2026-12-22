# toolmemo Proxy Benchmark Report

- **Generated:** 2026-12-22 00:07:16 UTC
- **Command:** `python scripts/benchmark.py`
- **Host:** Darwin 25.6.0 arm64, Python 3.10.2, mcp 2.3.0
- **Upstream:** `scripts/mock_upstream_server.py`, a **local mock MCP server with an injected delay of 8 s per tool execution** (`TOOLMEMO_MOCK_LATENCY_SEC`). It stands in for a slow browser/API tool; these numbers do not measure any real external service.
- **Path measured:** official `mcp.Client` -> toolmemo proxy process (`python -m toolmemo.server`, streamable HTTP on 127.0.0.1 unless noted) -> mock upstream process (stdio). Client-observed wall time per `call_tool`.

## Latency

| Scenario | Samples | Median | p95 | Notes |
| :--- | ---: | ---: | ---: | :--- |
| Direct to upstream (no proxy, stdio) | 3 | 8.01 s | 8.09 s | baseline |
| Through proxy, cache miss | 3 | 8.01 s | 8.24 s | proxy overhead vs direct: -0.6 ms (median) |
| Through proxy, cache hit, exact-args tool (`flight_status`) | 50 | 4.0 ms | 5.3 ms | hash index only, no embedding |
| Through proxy, cache hit, paraphrased `query` (repeated text) | 50 | 3.2 ms | 5.3 ms | similarity [0.9133]; query embedding served from the proxy's LRU after the first call |
| Through proxy, cache hit, first-seen paraphrase | 8 | 9.8 ms | 13.0 ms | new text embedded on each call; 8/8 paraphrases hit (similarities 0.884-0.980), 0 missed (below threshold, forwarded) |
| Through proxy over **stdio**, cache hit, exact-args tool | 50 | 3.6 ms | 9.4 ms | first (miss) call 8.54 s |

Speed-up of a cache hit over an uncached call through the proxy (ratio of medians):

- exact-args hit: 8.01 s / 4.0 ms = **2,005x**
- paraphrased-query hit: 8.01 s / 3.2 ms = **2,472x**

## Coalesced fan-out (single-flight)

N separate client sessions are opened first, then all send the identical `browser_lookup` call (a key not yet cached) at the same moment.

| Concurrent sessions | Wall time (all N) | Slowest caller | Upstream executions | Executions avoided | Same result to all |
| ---: | ---: | ---: | ---: | ---: | :---: |
| 5 | 8.03 s | 8.03 s | 1 | 4 | yes |
| 10 | 8.10 s | 8.10 s | 1 | 9 | yes |

Without coalescing each of the N callers would trigger its own upstream execution (N x 8 s of upstream work); with it the upstream runs once and every caller waits for that one execution.

