import csv
import tempfile
import tkinter as tk
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import numpy as np
from main import App, Register, SAMPLES, detect


class AttendanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.db"
        self.book = Register(self.path)
        self.addCleanup(self.book.db.close)
        self.face = np.random.default_rng(3).integers(0, 256, (128, 128), dtype=np.uint8)

    def test_storage(self):
        self.book.enroll("A1", "Demo", [self.face])
        now = datetime.now()
        self.assertTrue(self.book.mark("A1", now))
        self.assertFalse(self.book.mark("A1", now))
        self.assertTrue(self.book.mark("A1", now + timedelta(days=1)))
        second = Register(self.path)
        self.addCleanup(second.db.close)
        self.assertEqual(second.match(self.face), ("A1", "Demo"))
        self.assertIsNone(second.match(np.zeros_like(self.face)))
        path = self.path.with_suffix(".csv")
        second.export(path)
        with path.open(encoding="utf-8-sig") as file:
            rows = list(csv.reader(file))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1][:2], ["A1", "Demo"])

    @patch("main.cv2.VideoCapture")
    def test_window(self, capture):
        root = tk.Tk()
        root.withdraw()
        app = App(root, self.book)
        self.addCleanup(app.close)
        blank = np.zeros((480, 640, 3), np.uint8)
        self.assertEqual(detect(blank, app.detector), [])
        camera = capture.return_value
        camera.read.return_value = True, blank
        app.roll.insert(0, "a1")
        app.name.insert(0, "Demo")
        app.enroll.invoke()
        capture.assert_not_called()
        app.consent.set(True)
        sample = [((10, 10, 128, 128), self.face)]
        with patch("main.detect", return_value=sample) as detector:
            app.enroll.invoke()
            def advance():
                root.after_cancel(app.timer)
                app.next_sample = 0
                app.tick()
            for _ in range(SAMPLES - 1):
                advance()
            self.assertIsNone(app.camera)
            self.assertEqual(self.book.students, [("A1", "Demo")])
            app.start.invoke()
            detector.return_value = sample * 2
            advance()
            detector.return_value = sample
            for _ in range(4):
                advance()
            self.assertFalse(self.book.today())
            advance()
            self.assertEqual(len(self.book.today()), 1)
            self.assertEqual(len(app.table.get_children()), 1)
            app.stop()
            self.assertIsNone(app.timer)
            self.assertEqual(camera.release.call_count, 2)


if __name__ == "__main__":
    unittest.main()
