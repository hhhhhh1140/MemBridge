"""Local plugin entrypoint, launched over stdio by the host."""
import os
from pathlib import Path

from membridge import panel, server

if __name__ == "__main__":
    os.umask(0o077)
    server.serve(Path.home() / ".membridge", False, panel=panel)
