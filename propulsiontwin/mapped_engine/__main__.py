"""Standalone CLI entry point for Phase 11 mapped-engine analysis.

Usage:
    python -m propulsiontwin.mapped_engine <command> [options]

Commands:
    design-point   - Run design-point calibration
    off-design     - Run single off-design evaluation
    envelope       - Run full performance-envelope evaluation
    pycycle        - Run pyCycle design-point cross-validation
"""

import sys
from .cli import main

if __name__ == '__main__':
    sys.exit(main())