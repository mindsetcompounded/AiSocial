import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from review_queue.samples import seed
from review_queue.server import make_handler
from review_queue.store import InvalidInput, NotFound, Store


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.store.add("v1", title="Hello", script="Hi there", tags="a, #b, A", topic="health")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_and_get(self):
        item = self.store.get("v1")
        self.assertEqual(item["status"], "pending")
        self.assertEqual(item["tags"], ["a", "b"])
        self.assertIn("No video file found in the folder", item["warnings"])
        self.assertTrue(any("disclaimer" in w for w in item["warnings"]))

    def test_video_file_is_found(self):
        src = Path(self.tmp.name) / "clip.mp4"
        src.write_bytes(b"0123456789")
        self.store.add("v2", title="T", script="S", video=str(src))
        self.assertEqual(self.store.get("v2")["video_file"], "video.mp4")

    def test_approve_with_edits(self):
        item = self.store.approve("v1", note="looks good", edits={"title": "New title"})
        self.assertEqual(item["status"], "approved")
        self.assertEqual(item["title"], "New title")
        self.assertEqual(len(item["history"]), 1)
        self.assertEqual([i["id"] for i in self.store.list("approved")], ["v1"])
        self.assertEqual(self.store.list("pending"), [])

    def test_reject_needs_reason(self):
        with self.assertRaises(InvalidInput):
            self.store.reject("v1", note="  ")
        self.assertEqual(self.store.reject("v1", note="voice too fast")["status"], "rejected")

    def test_cannot_review_twice_or_edit_after(self):
        self.store.approve("v1")
        with self.assertRaises(InvalidInput):
            self.store.reject("v1", note="x")
        with self.assertRaises(InvalidInput):
            self.store.update("v1", {"title": "x"})
        self.assertEqual(self.store.reopen("v1")["status"], "pending")

    def test_scheduler_statuses_and_fields_survive(self):
        self.store.approve("v1")
        path = Path(self.tmp.name) / "v1" / "item.json"
        data = json.loads(path.read_text())
        data.update(status="uploaded", video_id="abc123", playlist_id="PL1")
        path.write_text(json.dumps(data))
        self.assertEqual([i["id"] for i in self.store.list("uploaded")], ["v1"])
        self.assertEqual(self.store.counts()["uploaded"], 1)
        with self.assertRaises(InvalidInput):
            self.store.reopen("v1")
        data["status"] = "failed"
        path.write_text(json.dumps(data))
        item = self.store.reopen("v1")
        self.assertEqual((item["status"], item["video_id"]), ("pending", "abc123"))

    def test_brand_guideline_warnings(self):
        self.store.add("t1", title="T", topic="trading", script="A risk-free trade with guaranteed gains",
                       description="Not financial advice.", sources=["https://example.com"])
        w = self.store.get("t1")["warnings"]
        self.assertTrue(any("risk-free" in x and "guaranteed" in x for x in w))
        self.assertFalse(any("disclaimer" in x or "sources" in x for x in w))
        self.store.add("p1", title="T", topic="personality", script="Small habits")
        self.assertEqual(self.store.get("p1")["warnings"], ["No video file found in the folder"])

    def test_bad_ids_and_fields(self):
        for bad in ("../etc", "", "a/b", ".hidden"):
            with self.assertRaises(NotFound):
                self.store.get(bad)
        with self.assertRaises(InvalidInput):
            self.store.update("v1", {"status": "approved"})
        with self.assertRaises(InvalidInput):
            self.store.add("v1", title="dup", script="")

    def test_seed(self):
        self.assertEqual(seed(self.store), 3)
        self.assertEqual(self.store.counts()["pending"], 4)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        src = Path(self.tmp.name) / "clip.mp4"
        src.write_bytes(bytes(range(100)))
        self.store.add("v1", title="Hello", script="Hi", video=str(src))
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.store))
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def req(self, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, headers={"Content-Type": "application/json", **(headers or {})})
        return urllib.request.urlopen(r)

    def test_page_and_list(self):
        self.assertIn(b"Review queue", self.req("/").read())
        data = json.load(self.req("/api/videos?status=pending"))
        self.assertEqual(data["counts"]["pending"], 1)
        self.assertEqual(data["items"][0]["id"], "v1")

    def test_approve_and_reject_flow(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.req("/api/videos/v1/reject", {"note": ""})
        self.assertEqual(e.exception.code, 400)
        item = json.load(self.req("/api/videos/v1/approve", {"note": "ok", "edits": {"tags": "x,y"}}))
        self.assertEqual((item["status"], item["tags"]), ("approved", ["x", "y"]))

    def test_video_range(self):
        r = self.req("/media/v1", headers={"Range": "bytes=10-19"})
        self.assertEqual(r.status, 206)
        self.assertEqual(r.read(), bytes(range(10, 20)))
        self.assertEqual(len(self.req("/media/v1").read()), 100)

    def test_not_found(self):
        for path in ("/api/videos/nope", "/media/..%2Fx", "/nothing"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.req(path)
            self.assertEqual(e.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
