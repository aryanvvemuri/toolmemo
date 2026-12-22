"""Startup cost: the embedding model is loaded only when a cached tool needs it, and never
holds up a stdio client's handshake. Also covers the CLI and SQLite sharing between processes."""

from __future__ import annotations

import subprocess
import sys
import threading
import time

import pytest

from toolmemo import __version__
from toolmemo.cache import ToolMemoCache
from toolmemo.embeddings import EmbeddingEngine
from toolmemo.proxy import ToolMemoProxy
from toolmemo.proxy_config import ProxyConfig

from tests.support.procs import (
    PY,
    REPO,
    base_env,
    cache_meta,
    connect,
    counts,
    payload,
    stdio_proxy_params,
    stdio_upstream,
    write_config,
)

EXACT = {"flight_status": {"cache": True, "ttl_seconds": 600}}
SEMANTIC = {"browser_lookup": {"cache": True, "semantic_args": ["query"]}}


class SlowEngine(EmbeddingEngine):
    """Records load attempts; the load blocks until `release` is set, then reports no model."""

    def __init__(self, require_model: bool = False):
        super().__init__(model_name="unused", require_model=require_model)
        self.loads = 0
        self.release = threading.Event()

    def load(self):
        self.loads += 1
        self.release.wait(30)
        self._load_attempted = True
        return None


def proxy_with(engine: EmbeddingEngine, tools, **kw) -> ToolMemoProxy:
    cfg = ProxyConfig.model_validate({"mcpServers": {"air": stdio_upstream(latency=0, **tools)}})
    return ToolMemoProxy(cfg, cache=ToolMemoCache(embedding_engine=engine), **kw)


async def test_model_is_not_loaded_when_no_cached_tool_uses_semantic_args():
    engine = SlowEngine()
    async with proxy_with(engine, EXACT) as proxy:
        args = {"flight": "UA1", "date": "2026-12-01"}
        await proxy.call_tool("flight_status", args)
        assert cache_meta(await proxy.call_tool("flight_status", args))["hit"]
        assert (await proxy.health())["embedding_backend"] == "not_loaded"
        assert proxy.stats()["embedding"]["backend"] == "not_loaded"
    assert engine.loads == 0


async def test_background_load_does_not_block_startup():
    engine = SlowEngine()
    proxy = proxy_with(engine, SEMANTIC, background_model_load=True)
    t0 = time.perf_counter()
    try:
        await proxy.start()  # a blocking load would hold this until SlowEngine gives up (30 s)
        assert time.perf_counter() - t0 < 20
        assert (await proxy.health())["embedding_backend"] == "not_loaded"
    finally:
        engine.release.set()
        await proxy.aclose()
    assert engine.loads >= 1


async def test_foreground_load_finishes_before_startup_does():
    engine = SlowEngine()
    threading.Timer(0.3, engine.release.set).start()
    async with proxy_with(engine, SEMANTIC) as proxy:
        assert engine.release.is_set()
        assert (await proxy.health())["embedding_backend"] == "fallback"


def test_missing_semantic_extra_names_the_install_command(monkeypatch):
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)  # makes the import fail
    engine = EmbeddingEngine(require_model=False)
    assert engine.backend == "fallback"
    assert "toolmemo[semantic]" in engine.load_error


def test_cli_reports_its_version():
    r = subprocess.run([PY, "-m", "toolmemo", "--version"], cwd=REPO, env=base_env(), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip() == f"toolmemo {__version__}"


@pytest.mark.timeout(120)
async def test_two_stdio_proxies_share_entries_and_invalidations_through_sqlite(tmp_path):
    tools = {
        "snapshot_notice": {"cache": True, "tags": ["notice:{location}:{date}"]},
        "update_airspace_notice": {"invalidates": ["notice:{location}:{date}"]},
    }
    cfg = {"mcpServers": {"air": stdio_upstream(**tools)},
           "toolmemo": {"storage": "sqlite", "sqlite_path": str(tmp_path / "shared.db")}}
    path = write_config(cfg, str(tmp_path))
    args = {"location": "Boca Chica", "date": "2026-12-01"}
    async with connect(stdio_proxy_params(path), "a") as a, connect(stdio_proxy_params(path), "b") as b:
        first = await a.call_tool("snapshot_notice", args)
        shared = await b.call_tool("snapshot_notice", args)
        assert cache_meta(first) is None
        assert cache_meta(shared)["hit"] and payload(shared) == payload(first)
        assert (await counts(b)).get("snapshot_notice", 0) == 0

        await b.call_tool("update_airspace_notice", {**args, "status": "lifted"})
        assert cache_meta(await a.call_tool("snapshot_notice", args)) is None
