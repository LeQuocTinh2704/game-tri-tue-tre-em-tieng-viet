#!/usr/bin/env python3
"""Wrapper invoking synthesize_stamps.py in --mode ui (or --mode all if requested)."""
import sys
from synthesize_stamps import main

if __name__ == "__main__":
    if "--mode" not in sys.argv:
        sys.argv.extend(["--mode", "ui"])
    main()
