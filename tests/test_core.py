import tempfile
import unittest
from pathlib import Path
from josue.core import Workspace, Memory, ollama_chat

class TestCore(unittest.TestCase):
    def test_workspace_read_write(self):
        with tempfile.TemporaryDirectory() as d:
            ws = Workspace(d)
            ws.write("example.txt", "hello")
            self.assertEqual(ws.read("example.txt"), "hello")
            with self.assertRaises(FileExistsError): ws.write("example.txt", "again")
    def test_escape_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            ws = Workspace(d)
            with self.assertRaises(PermissionError): ws.read("../secret.txt")
            with self.assertRaises(PermissionError): ws.write("/tmp/oops", "no")
    def test_symlink_escape_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            outside = Path(d).parent / "not-authorized"
            (Path(d) / "link").symlink_to(outside)
            with self.assertRaises(PermissionError): Workspace(d).read("link")
    def test_memory_persists(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "db.sqlite"
            Memory(p).record("test", "persistent")
            self.assertEqual(Memory(p).recent()[0]["detail"], "persistent")
    def test_remote_endpoint_blocked(self):
        with self.assertRaises(ValueError): ollama_chat("hi", url="https://example.com")

if __name__ == "__main__": unittest.main()
