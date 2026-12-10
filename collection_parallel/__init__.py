"""Shared, collector-neutral pieces for running rainfall and ET alongside groundwater (parallel mode).

- ``shared_pacer``: one India-WRIS request budget shared by the rainfall and ET processes (file lock + state
  file, works across processes on Windows), with a source-wide overload cool-down.
- ``source_gate``: the read-only safety gate that decides whether new traffic may start, and at what shared
  rate, given the operator's approval, the accepted traffic policy, groundwater's provable request ceiling,
  disk and RAM.

Groundwater never imports this package and is never signalled by it.
"""
