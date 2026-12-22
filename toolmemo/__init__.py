"""toolmemo: a caching proxy for MCP servers.

Tool results are reused only when the structured arguments match exactly; free-text
arguments may additionally match by meaning. TTLs and tag invalidation bound staleness.
"""

__version__ = "0.1.0"
