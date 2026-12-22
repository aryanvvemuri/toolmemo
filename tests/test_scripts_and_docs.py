"""Scripts run clean, the dashboard imports, and README numbers match the reports.

The script smoke tests regenerate benchmark_report.md / calibration_report.md; the files
are backed up first and restored afterwards so a fast smoke run never replaces the
published 8 s numbers.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess

import pytest

from tests.support.procs import PY, REPO, base_env

README = os.path.join(REPO, "README.md")
BENCH = os.path.join(REPO, "docs", "benchmark_report.md")
CALIB = os.path.join(REPO, "docs", "calibration_report.md")


def read(p: str) -> str:
    with open(p) as f:
        return f.read()


@pytest.fixture
def preserve_reports(tmp_path):
    saved = {}
    for p in (BENCH, CALIB):
        if os.path.exists(p):
            saved[p] = str(tmp_path / os.path.basename(p))
            shutil.copy(p, saved[p])
    yield
    for p, backup in saved.items():
        shutil.copy(backup, p)


def run_script(args, timeout):
    r = subprocess.run([PY] + args, cwd=REPO, env=base_env(), capture_output=True, text=True, timeout=timeout)
    assert r.returncode == 0, (r.stdout[-3000:], r.stderr[-3000:])
    return r


@pytest.mark.slow
@pytest.mark.timeout(240)
def test_run_demo_fast_exits_zero():
    run_script(["scripts/run_demo.py", "--fast"], 230)


@pytest.mark.slow
@pytest.mark.timeout(240)
def test_benchmark_exits_zero_with_reduced_latency(preserve_reports):
    r = run_script(["scripts/benchmark.py", "--latency", "0.3", "--uncached", "1", "--hits", "5", "--fanout", "5"], 230)
    report = read(BENCH)
    assert "injected delay of 0.3 s" in report
    assert re.search(r"\|\s*5\s*\|[^\n]*\|\s*1\s*\|\s*4\s*\|\s*yes\s*\|", report), report


@pytest.mark.slow
@pytest.mark.model
@pytest.mark.timeout(240)
def test_calibration_exits_zero_and_reproduces_the_committed_numbers(preserve_reports):
    committed = read(CALIB)
    r = subprocess.run([PY, "scripts/calibrate_threshold.py"], cwd=REPO, env=base_env(), capture_output=True,
                       text=True, timeout=230)
    if r.returncode != 0 and "load" in (r.stderr + r.stdout).lower() and "model" in (r.stderr + r.stdout).lower():
        pytest.skip("embedding model unavailable for calibration")
    assert r.returncode == 0, r.stderr[-3000:]
    fresh = read(CALIB)
    if "backend `fallback`" in fresh:
        pytest.skip("calibration ran on the fallback embedding backend")
    strip = lambda s: re.sub(r"Generated[^\n]*\n", "", s)  # noqa: E731
    assert strip(fresh) == strip(committed)


def test_dashboard_module_imports():
    r = subprocess.run([PY, "-c", "import ast,sys; ast.parse(open('dashboard/app.py').read());"
                        "from toolmemo.cache import ToolMemoCache; from toolmemo.telemetry import global_telemetry; import toolmemo.models"],
                       cwd=REPO, env=base_env(), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    try:
        import streamlit  # noqa: F401
    except ImportError:
        pytest.skip("streamlit not installed; dashboard checked for syntax and its toolmemo imports only")
    r = subprocess.run([PY, "-c", "import runpy; runpy.run_path('dashboard/app.py')"], cwd=REPO, env=base_env(),
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]


def test_readme_matching_numbers_match_calibration_report():
    readme, report = read(README), read(CALIB)
    sel = re.search(r"`0\.75` \*\*\(selected\)\*\* \| ([\d.]+%) \| ([\d.]+%) \|", report)
    naive = re.search(r"Naive semantic-only[^|]*\| (\d+/20) \| \*\*([\d.]+%)\*\*", report)
    hybrid = re.search(r"Hybrid \(canonical arg hash \+ semantic\) \| (\d+/20) \| \*\*([\d.]+%)\*\*", report)
    assert sel and naive and hybrid
    assert f"| Paraphrases recognized at threshold 0.75 | {sel.group(1)} of 20 |" in readme
    assert f"wrongly matched by similarity alone | {naive.group(1)} ({naive.group(2)}) |" in readme
    assert f"wrongly matched by toolmemo | {hybrid.group(1)} ({hybrid.group(2)}) |" in readme
    explained = read(os.path.join(REPO, "docs", "how-it-works.md"))
    mean = re.search(r"Equivalent similarity:\*\* mean `([\d.]+)`", report).group(1)
    assert f"{float(mean):.3f}" in explained
    for sim in ("0.981", "0.966", "0.984", "0.705", "0.742"):
        assert sim in report and sim in explained


def test_readme_real_upstream_numbers_match_report():
    readme, report = read(README), read(os.path.join(REPO, "docs", "benchmark_real_report.md"))
    m = re.search(r"\*\*Median of 10 pages\*\* \| [^|]+ \| [^|]+ \| ([^|]+) \| ([^|]+) \|", report)
    assert m, "median row missing from benchmark_real_report.md"
    miss, hit = (g.strip() for g in m.groups())
    assert f"uncached (median of 10 pages) | {miss} |" in readme
    assert f"| The same reads served from cache | {hit} |" in readme
    assert re.search(r"\| 5 \| [^|]+ \| 1 \| yes \|", report), "fan-out did not collapse to one page load"


def test_readme_footprint_table_matches_report():
    report = read(os.path.join(REPO, "docs", "footprint_report.md"))
    table = report[report.index("| Configuration |"):].strip()
    assert table in read(README)


def test_example_configs_are_valid_and_readme_quotes_the_fetch_one():
    from toolmemo.proxy_config import load_config

    examples = os.path.join(REPO, "examples")
    for name in os.listdir(examples):
        load_config(os.path.join(examples, name))
    assert read(os.path.join(examples, "fetch.json")).strip() in read(README)


def test_docs_have_no_stale_project_claims():
    pages = [README] + [os.path.join(REPO, "docs", f) for f in ("how-it-works.md", "configuration.md")]
    for page in pages:
        text = read(page)
        assert not re.search(r"axiom|grokbot|ngrok|requirements\.txt|Tool-Memoization-Layer", text, re.I), page
        for target in re.findall(r"\]\((?!https?:|#)([^)#]+)", text):
            assert os.path.exists(os.path.join(os.path.dirname(page), target)), (page, target)


def test_readme_links_work_on_pypi():
    # PyPI shows this README without the repo around it, so links must be absolute.
    readme = read(README)
    assert not re.findall(r"\]\((?!https?:)[^)]+\)", readme)
    ours = r"https://(?:github\.com/aryanvvemuri/toolmemo/blob|raw\.githubusercontent\.com/aryanvvemuri/toolmemo)/main/([^)#\s]+)"
    targets = re.findall(ours, readme)
    assert targets
    for target in targets:
        assert os.path.exists(os.path.join(REPO, target)), target
    # The MCP registry looks for this marker to confirm who owns the PyPI package.
    assert "<!-- mcp-name: io.github.aryanvvemuri/toolmemo -->" in readme
