"""Groundwater collector library. See level1_groundwater/README.md."""
import logging

CODE_VERSION = "level1_groundwater 0.2.4 (M2 Revision 7 evidence-integrity contract)"
# gw-parser-2: strict UTF-8 and envelope contract, type-aware fingerprints, unresolved station identity.
PARSER_VERSION = "gw-parser-2"
SCHEMA_VERSION = 1   # unchanged: the M2 corrections need no table change, so the M2 sample checkpoint stays readable

# Library logging goes to the per-invocation file handler the CLI attaches; without one it is silent.
logging.getLogger("groundwater").addHandler(logging.NullHandler())
