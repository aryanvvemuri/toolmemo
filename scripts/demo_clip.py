"""The README clip: five agents share one execution, a paraphrase hits, a near-miss misses.

Every line reports a real call: official `mcp.Client` sessions -> toolmemo over HTTP -> the
mock upstream (3 s injected delay). Execution counts come from the upstream itself, and the
script exits non-zero if any of them is not what the line claims.

    python scripts/demo_clip.py
    python scripts/render_gif.py docs/demo.gif -- python scripts/demo_clip.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from contextlib import AsyncExitStack

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from _harness import REPO, agent, cache_meta, execution_counts, http_proxy, make_config, timed_call, write_config  # noqa: E402

sys.path.insert(0, REPO)
from toolmemo.embeddings import EmbeddingEngine  # noqa: E402

LATENCY = 3.0
BASE = {"site": "faa.gov", "location": "Boca Chica"}
Q_SEPT_4 = "Find FAA restrictions around Boca Chica for September 4"
Q_PARAPHRASE = "Are there FAA airspace restrictions around Boca Chica for September 4?"
Q_SEPT_5 = "Find FAA restrictions around Boca Chica for September 5"

DIM, BOLD, GREEN, YELLOW, CYAN, OFF = "\033[90m", "\033[1m", "\033[32m", "\033[33m", "\033[36m", "\033[0m"


def say(text: str = "", pause: float = 0.0) -> None:
    print(text, flush=True)
    time.sleep(pause)


async def with_timer(label: str, work):
    """Await `work` while a live timer runs on the current line."""
    task = asyncio.ensure_future(work)
    t0 = time.perf_counter()
    while not task.done():
        print(f"\r  {DIM}{label} {time.perf_counter() - t0:.1f}s{OFF}", end="", flush=True)
        await asyncio.wait([task], timeout=0.1)
    print("\r" + " " * 70 + "\r", end="", flush=True)
    return task.result()


async def main() -> None:
    engine = EmbeddingEngine(require_model=True)
    near_miss = engine.cosine_similarity(engine.embed(Q_SEPT_4), engine.embed(Q_SEPT_5))
    path = write_config(make_config(LATENCY))
    try:
        async with http_proxy(path) as url, AsyncExitStack() as stack:
            clients = [await stack.enter_async_context(agent(url, f"agent-{i + 1}")) for i in range(5)]
            sept4 = {**BASE, "date": "2026-09-04"}

            say(f"{BOLD}toolmemo{OFF} {DIM}· mock upstream, {LATENCY:g}s injected delay{OFF}", 1.0)
            say()
            say(f"{CYAN}1. Five agents make the same call at the same moment{OFF}", 0.8)
            results = await with_timer("upstream running", asyncio.gather(
                *(timed_call(c, "browser_lookup", {**sept4, "query": Q_SEPT_4}) for c in clients)))
            runs = (await execution_counts(clients[0]))["browser_lookup"]
            assert runs == 1 and len({str(r.structured_content) for r, _ in results}) == 1
            for i, (_, ms) in enumerate(results):
                say(f"  agent-{i + 1}  result after {ms / 1000:.2f}s", 0.12)
            say(f"  {GREEN}{BOLD}5 calls -> {runs} upstream execution{OFF}", 2.2)

            say()
            say(f"{CYAN}2. Another agent words it differently{OFF}", 0.8)
            say(f"  \"{Q_PARAPHRASE}\"", 0.8)
            r, ms = await timed_call(clients[1], "browser_lookup", {**sept4, "query": Q_PARAPHRASE})
            hit = cache_meta(r)
            assert hit and hit["hit"]
            say(f"  {GREEN}{BOLD}HIT in {ms:.1f} ms{OFF}  {DIM}similarity {hit['similarity']:.2f}, same date and place{OFF}", 2.4)

            say()
            say(f"{CYAN}3. Same words, September 5 instead of September 4{OFF}", 0.8)
            say(f"  similarity {near_miss:.2f} {DIM}- a similarity-only cache would answer with Sept 4{OFF}", 1.4)
            r, ms = await with_timer("upstream running", timed_call(
                clients[2], "browser_lookup", {**BASE, "date": "2026-09-05", "query": Q_SEPT_5}))
            assert cache_meta(r) is None and r.structured_content["result"]["date"] == "2026-09-05"
            assert (await execution_counts(clients[0]))["browser_lookup"] == 2
            say(f"  {YELLOW}{BOLD}MISS{OFF}  {DIM}the date argument differs -> fetched fresh Sept 5 data{OFF}", 3.0)
    finally:
        os.unlink(path)


if __name__ == "__main__":
    asyncio.run(main())
