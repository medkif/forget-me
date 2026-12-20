"""Entry script for the PyInstaller build: the same as `python3 -m forgetme.desktop`."""

import sys

from forgetme.desktop import main

if __name__ == "__main__":
    sys.exit(main())
