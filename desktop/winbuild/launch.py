"""Entry point of the installed program (PyInstaller starts this file)."""

import sys

from eventlens_desktop.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
