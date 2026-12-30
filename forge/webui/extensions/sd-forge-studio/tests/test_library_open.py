"""The library's file is opened by several threads at once (the scan, the Recent bar, the page): on the very first start
it does not exist yet, and one of them failed with "database is locked" (seen in an installation from nothing, 2026-12-30).

Run from the extension folder with Forge's Python:  ..\\..\\venv\\Scripts\\python.exe tests\\test_library_open.py
"""

import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from forgestudio import library, paths  # noqa: E402


class FirstOpen(unittest.TestCase):
    def test_many_threads_open_a_new_library(self):
        failed = []
        for _ in range(25):
            folder = tempfile.mkdtemp(prefix="forge-studio-open-")
            start = threading.Barrier(8)

            def use():
                start.wait()
                try:
                    library._db().execute("SELECT COUNT(*) FROM media").fetchone()
                except Exception as e:  # noqa: BLE001
                    failed.append(str(e))
                finally:
                    db = getattr(library._local, "db", None)
                    if db is not None:
                        db.close()

            with mock.patch.object(paths, "data_root", return_value=folder):
                threads = [threading.Thread(target=use) for _ in range(8)]
                [t.start() for t in threads]
                [t.join() for t in threads]
            shutil.rmtree(folder, ignore_errors=True)
        self.assertEqual(failed, [])


if __name__ == "__main__":
    unittest.main()
