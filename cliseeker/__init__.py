"""CliSeeker — an agent-native CLI harness generator.

Generates argparse-based CLI wrappers and machine-readable skill
manifests from simple JSON specs, wraps existing Python tools as
skills, and audits / policy-checks the wrappers it produces.

Original concept: HKUDS/CLI-Anything — "Making ALL Software
Agent-Native" (Apache-2.0). CliSeeker is original code written from
that concept; it does not copy code from CLI-Anything and it does
not reverse-engineer GUI apps — it generates wrappers from specs.
"""

__version__ = "1.0.0"
__author__ = "CyberBoy50 (Jahanzaib Yousaf)"
__license__ = "Apache-2.0"

from .spec import SpecError, load_spec, validate_spec
from .generator import generate_harness
from .audit import audit_file, build_policy
from .check import check_wrapper

__all__ = [
    "__version__",
    "SpecError",
    "load_spec",
    "validate_spec",
    "generate_harness",
    "audit_file",
    "build_policy",
    "check_wrapper",
]
