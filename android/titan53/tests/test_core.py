import importlib.util, tempfile, unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("titan53", Path(__file__).parents[1] / "titan53.py")
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.old = mod.DB
        mod.DB = Path(self.tmp.name) / "test.sqlite3"
    def tearDown(self):
        mod.DB = self.old; self.tmp.cleanup()
    def test_event_persists(self):
        mod.record("test", "hello")
        self.assertEqual(mod.recent_events()[0][2], "hello")
    def test_event_count(self):
        mod.record("a", "1"); mod.record("b", "2")
        self.assertEqual(len(mod.recent_events()), 2)

if __name__ == "__main__": unittest.main()
