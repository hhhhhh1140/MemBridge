"""Read-only local adapter for the native TreeDataProvider."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from membridge.panel import projects

os.umask(0o077)
print(json.dumps(projects(Path.home() / ".membridge"), ensure_ascii=False))
