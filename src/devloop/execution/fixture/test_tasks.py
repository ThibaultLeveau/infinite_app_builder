import tempfile
import unittest
from pathlib import Path

from store import Store
from summary import completed_count


class Completion(unittest.TestCase):
    def test_completion_survives_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.json"
            store = Store(path)
            store.add("Ship one useful improvement")
            store.complete(0)
            self.assertTrue(Store(path).tasks[0]["completed"])


class Summary(unittest.TestCase):
    def test_counts_only_completed_tasks(self):
        self.assertEqual(completed_count([{"completed": True}, {"completed": False}]), 1)
        self.assertEqual(completed_count([]), 0)


class Journeys(unittest.TestCase):
    def test_add_complete_reload_and_count(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.json"
            store = Store(path)
            store.add("First task")
            store.add("Second task")
            store.complete(0)
            reloaded = Store(path)
            self.assertEqual(len(reloaded.tasks), 2)
            self.assertTrue(reloaded.tasks[0]["completed"])
            self.assertFalse(reloaded.tasks[1]["completed"])
            self.assertEqual(completed_count(reloaded.tasks), 1)


if __name__ == "__main__":
    unittest.main()
