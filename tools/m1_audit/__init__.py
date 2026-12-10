"""M1 (Existing Code and Data Reuse) read-only audit library.

Every function here only READS legacy locations. All outputs go through
``common.ensure_output_path`` which refuses any path outside the project root
or inside a registered legacy root.
"""
