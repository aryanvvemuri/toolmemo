# toolmemo benchmark against a real upstream (Playwright MCP)

- **Generated:** 2026-12-22 00:08:17 UTC
- **Machine:** Darwin arm64, Python 3.10.2, mcp 2.3.0
- **Upstream:** `@playwright/mcp@0.0.86` (headless Chrome, isolated profile), a real third-party MCP server.
  Every upstream execution is a real page load of a public web page over the network. No delay is injected.
- **Cached call:** one `browser_run_code_unsafe` call that opens a new tab, loads the URL, returns the page text and closes the tab.
  `browser_navigate` is deliberately not cached: it changes the browser's current page, so a cached
  answer would leave the session on a different page than the caller expects.
- Numbers depend on the network and the sites at the time of the run; rerun to reproduce.

## Per-page latency

First load and median of 3 warm reloads without the proxy; first call (miss) and median of 30 cache hits through the proxy (separate browser process, so its first load is cold too).

| Page | Direct, first load | Direct, warm reload | Proxy, miss | Proxy, cache hit | Hit vs miss |
| :--- | ---: | ---: | ---: | ---: | ---: |
| https://example.com/ | 5.30 s | 579.3 ms | 1.10 s | 3.6 ms | 301x |
| https://www.iana.org/help/example-domains | 1.02 s | 607.3 ms | 914.8 ms | 3.0 ms | 302x |
| https://docs.python.org/3/library/asyncio.html | 770.6 ms | 605.0 ms | 2.16 s | 2.9 ms | 736x |
| https://docs.python.org/3/library/json.html | 631.1 ms | 634.9 ms | 662.0 ms | 3.0 ms | 220x |
| https://docs.python.org/3/library/functools.html | 653.8 ms | 611.7 ms | 660.0 ms | 3.2 ms | 208x |
| https://en.wikipedia.org/wiki/Cache_(computing) | 1.16 s | 632.4 ms | 764.4 ms | 3.1 ms | 246x |
| https://en.wikipedia.org/wiki/Memoization | 815.6 ms | 634.0 ms | 627.7 ms | 2.7 ms | 232x |
| https://en.wikipedia.org/wiki/Web_cache | 761.7 ms | 618.6 ms | 1.11 s | 3.1 ms | 354x |
| https://developer.mozilla.org/en-US/docs/Web/HTTP/Caching | 771.1 ms | 624.8 ms | 765.6 ms | 2.7 ms | 287x |
| https://www.rfc-editor.org/rfc/rfc9111.html | 1.16 s | 843.2 ms | 1.26 s | 2.6 ms | 484x |
| **Median of 10 pages** | 793.4 ms | 621.7 ms | 840.2 ms | 3.0 ms | **278x** |

Against a warm browser reload (the browser's own HTTP cache already populated), a cache hit is 206x faster (median 621.7 ms vs 3.0 ms).

## Coalesced fan-out

5 separate client sessions request the same uncached page (`https://docs.python.org/3/library/hashlib.html`) at the same moment.

| Concurrent sessions | Wall time | Upstream page loads | Same result to all |
| ---: | ---: | ---: | :---: |
| 5 | 814.8 ms | 1 | yes |

## Scripted multi-agent workload

4 agents run concurrently against a fresh proxy with an empty cache. Each reads 10 pages drawn from the 10-page pool with weights 1/rank (seed 7), so a few pages are popular.
**This is a scripted workload, not a recorded agent trace: the hit rate below is a property of that script's overlap and says nothing about any particular real agent.**

| Measure | Value |
| :--- | ---: |
| Page reads requested | 40 |
| Distinct pages requested | 8 |
| Upstream page loads | 8 |
| Served from cache | 28 |
| Coalesced onto an in-flight load | 4 |
| Page loads avoided | 32 of 40 (80%) |
| Wall time for all agents | 3.98 s |
| Sum of per-call latency seen by agents | 12.16 s |
