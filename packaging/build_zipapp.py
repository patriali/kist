"""Build the single-file zipapp: python3 packaging/build_zipapp.py OUTPUT"""

import shutil
import sys
import tempfile
import zipapp
from pathlib import Path

root = Path(__file__).resolve().parent.parent
output = Path(sys.argv[1])
output.parent.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as staging:
    shutil.copytree(
        root / "src" / "pdbackup",
        Path(staging) / "pdbackup",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copy(root / "packaging" / "zipapp_main.py", Path(staging) / "__main__.py")
    shutil.copy(root / "LICENSE", Path(staging) / "LICENSE")
    zipapp.create_archive(staging, output, interpreter="/usr/bin/env python3")
