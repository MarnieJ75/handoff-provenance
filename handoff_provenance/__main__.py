"""Module entry point for `python -m handoff_provenance`."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
