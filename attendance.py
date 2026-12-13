"""Face processing and local storage for the attendance demo."""
import csv
import sqlite3
from datetime import datetime

import cv2
import numpy as np


def detect(frame, detector):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    boxes = detector.detectMultiScale(gray, 1.15, 5, minSize=(80, 80))
    faces = []
    for x, y, w, h in boxes:
        crop = gray[y:y+h, x:x+w]
        resized = cv2.resize(crop, (128, 128))
        faces.append(((x, y, w, h), cv2.equalizeHist(resized)))
    return faces


class Register:
    def __init__(self, path, *, shared=False):
        self.db = sqlite3.connect(path, check_same_thread=not shared)
        self.db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS students (
                roll TEXT PRIMARY KEY, name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS samples (
                roll TEXT REFERENCES students(roll), image BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS attendance (
                roll TEXT REFERENCES students(roll), day TEXT, time TEXT,
                PRIMARY KEY (roll, day)
            );
        """)
        self.train()

    def enroll(self, roll, name, samples):
        if not samples:
            raise ValueError("No face samples collected.")
        with self.db:
            self.db.execute("INSERT INTO students VALUES (?, ?)", (roll, name))
            for face in samples:
                _, png = cv2.imencode(".png", face)
                self.db.execute("INSERT INTO samples VALUES (?, ?)", (roll, png.tobytes()))
        self.train()

    def train(self):
        # LBPH needs integer labels. Map each label back to a student's roll number.
        self.students = self.db.execute("SELECT roll, name FROM students ORDER BY roll").fetchall()
        self.model = cv2.face.LBPHFaceRecognizer_create()
        images, labels = [], []
        for label, (roll, name) in enumerate(self.students):
            for (png,) in self.db.execute("SELECT image FROM samples WHERE roll=?", (roll,)):
                images.append(cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE))
                labels.append(label)
        if images:
            self.model.train(images, np.array(labels, dtype=np.int32))

    def match(self, face):
        if not self.students:
            return None
        label, distance = self.model.predict(face)
        # Lower distances mean closer matches. This cutoff needs classroom testing.
        return self.students[label] if label >= 0 and distance < 55 else None

    def mark(self, roll, now):
        with self.db:
            result = self.db.execute("INSERT OR IGNORE INTO attendance VALUES (?, ?, ?)",
                                     (roll, now.date().isoformat(), now.strftime("%H:%M:%S")))
        return result.rowcount == 1

    def today(self):
        return self.db.execute("""
            SELECT roll, name, time FROM attendance JOIN students USING (roll)
            WHERE day=? ORDER BY time DESC
        """, (datetime.now().date().isoformat(),)).fetchall()

    def export(self, path):
        with open(path, "w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            writer.writerow(["Roll number", "Name", "Date", "Time"])
            writer.writerows(self.db.execute("""
                SELECT roll, name, day, time FROM attendance JOIN students USING (roll)
                ORDER BY day, time, roll
            """))


class Streak:
    """Require five consecutive single-face matches before marking attendance."""
    def __init__(self):
        self.previous = None
        self.count = 0

    def update(self, person):
        if person is None or person != self.previous:
            self.count = 0
        self.previous = person
        if person:
            self.count += 1
        return self.count == 5
