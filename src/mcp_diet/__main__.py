"""Allow running via `python -m mcp_diet`."""

import sys
from .cli import main

if __name__ == "__main__":
    sys.exit(main())
