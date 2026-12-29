# Must stay readable by old Pythons, to explain the problem instead of crashing.
import sys

if sys.version_info < (3, 9):  # noqa: UP036
    sys.stderr.write("pdbackup: Python 3.9 or newer is required\n")
    sys.exit(1)

from pdbackup.cli import main

sys.exit(main())
