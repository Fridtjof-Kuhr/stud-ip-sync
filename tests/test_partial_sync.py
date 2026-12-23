"""Syncing only some courses must not hide new files of the others.

    python -m unittest discover tests
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Stands in for the Stud.IP server; every course was last changed at CHANGED.
SCRIPT = textwrap.dedent("""
    import sys
    sys.path.insert(0, {root!r})
    from studip_sync import studip_rsync

    class Session:
        def __init__(self, **_): pass
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def login(self, *_): pass
        def get_courses(self, recent):
            names = ["Statistik II"] if recent else ["Statistik II", "Machine Learning"]
            return [dict(course_id=n[:2], save_as=n, semester="S", semester_id=1) for n in names]
        def check_course_new_files(self, course_id, last_sync):
            return {changed} > last_sync
        def get_files_index_from_api(self, course_id, folder_id):
            print("SYNCED", course_id)
            return [], []

    studip_rsync.Session = Session
    studip_rsync.time.time = lambda: {now}
    from studip_sync.arg_parser import ARGS
    with studip_rsync.StudIPRSync() as s:
        sys.exit(s.sync(ARGS.full, ARGS.recent, True))
""")


class PartialSyncTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.config = os.path.join(self.dir.name, "config.json")
        self.write(last_sync=100)

    def write(self, **values):
        with open(self.config, "w") as f:
            json.dump({"user": {"login": "x", "password": "y"},
                       "files_destination": os.path.join(self.dir.name, "files"), **values}, f)

    def read(self):
        with open(self.config) as f:
            return json.load(f)

    def sync(self, *args, now, changed=150):
        """Runs one sync and returns the ids of the courses it opened."""
        result = subprocess.run(
            [sys.executable, "-c", SCRIPT.format(root=ROOT, now=now, changed=changed),
             "-c", self.config, *args], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [line.split()[1] for line in result.stdout.splitlines() if line.startswith("SYNCED")]

    def test_filter_keeps_changes_of_other_courses(self):
        self.assertEqual(self.sync("--filter", "statistik", now=200), ["St"])
        self.assertEqual(self.sync(now=300), ["Ma"])
        self.assertEqual(self.sync(now=400), [])

    def test_recent_keeps_changes_of_other_courses(self):
        self.assertEqual(self.sync("--recent", now=200), ["St"])
        self.assertEqual(self.sync(now=300), ["Ma"])

    def test_filtered_course_is_not_synced_twice(self):
        self.sync("--filter", "statistik", now=200)
        self.assertEqual(self.sync("--filter", "statistik", now=300), [])

    def test_full_run_replaces_the_times_per_course(self):
        self.sync("--filter", "statistik", now=200)
        self.sync(now=300)
        config = self.read()
        self.assertEqual(config["last_sync"], 300)
        self.assertNotIn("last_sync_courses", config)

    def test_filter_without_match_changes_nothing(self):
        self.assertEqual(self.sync("--filter", "xyz", now=200), [])
        self.assertEqual(self.read()["last_sync"], 100)


if __name__ == "__main__":
    unittest.main()
