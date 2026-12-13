"""Local dashboard. Run with python web.py."""
import csv
import io
import os
import re
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, Response, abort, render_template, request
from attendance import Register, Streak, detect


def create_app(path):
    app = Flask(__name__)
    app.config.update(TRUSTED_HOSTS=["localhost", "127.0.0.1"], MAX_CONTENT_LENGTH=600000)
    book = Register(path, shared=True)
    # Serialize access to the shared camera session, recognizer and SQLite connection.
    lock = threading.Lock()
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    session = {}

    @app.before_request
    def local_only():
        if request.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin"):
            abort(403)
        if request.method == "POST" and request.headers.get("X-Campus") != "1":
            abort(403)

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; object-src 'none'"
        return response

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/data")
    def data():
        with lock:
            return dict(students=book.students, records=book.today(), day=datetime.now().date().isoformat())

    @app.get("/attendance.csv")
    def export():
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["Roll number", "Name", "Date", "Time"])
        with lock:
            writer.writerows(book.db.execute(
                "SELECT roll,name,day,time FROM attendance JOIN students USING(roll) ORDER BY day,time"))
        return Response(out.getvalue().encode("utf-8-sig"), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=attendance.csv"})

    @app.post("/start")
    def start():
        info = request.get_json()
        with lock:
            person = None
            if info.get("mode") == "register":
                roll = str(info.get("roll", "")).strip().upper()
                name = str(info.get("name", "")).strip()
                if not re.fullmatch("[A-Z0-9][A-Z0-9_-]{0,29}", roll):
                    return dict(error="Use letters, numbers, hyphens or underscores for the roll number."), 400
                if not name or not name[0].isalpha() or len(name) > 60 or info.get("consent") is not True:
                    return dict(error="Provide a valid name and confirm consent."), 400
                if any(row[0] == roll for row in book.students):
                    return dict(error="That roll number is already registered."), 409
                person = (roll, name)
            elif not book.students:
                return dict(error="Register a student first."), 400
            session.clear()
            session.update(token=secrets.token_hex(16), person=person, samples=[], streak=Streak(),
                           last=0, day=datetime.now().date())
            return dict(token=session["token"])

    @app.post("/stop")
    def stop():
        with lock:
            if request.headers.get("X-Token") == session.get("token"):
                session.clear()
        return {}, 200

    @app.post("/frame")
    def frame():
        raw = request.get_data()
        with lock:
            if not session or request.headers.get("X-Token") != session["token"]:
                return dict(error="Session ended. Start the camera again."), 409
            image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR) if raw else None
            if image is None:
                return dict(error="Invalid camera frame."), 400
            faces = detect(image, detector)
            now = datetime.now()
            if now.date() != session["day"]:
                session.update(day=now.date(), streak=Streak())
            streak = session["streak"]
            if len(faces) != 1:
                streak.update(None)
                return dict(message="One person at a time" if faces else "Look at the camera")
            box, face = faces[0]
            result = dict(box=list(map(int, box)))
            if session["person"]:
                samples = session["samples"]
                if time.monotonic() - session["last"] >= 0.3:
                    samples.append(face)
                    session["last"] = time.monotonic()
                result.update(message=f"Turn slightly left and right · {len(samples)}/20")
                if len(samples) == 20:
                    roll, name = session["person"]
                    book.enroll(roll, name, samples)
                    session.clear()
                    result.update(done=True, message=f"Registered {name} ({roll})")
            else:
                person = book.match(face)
                if streak.update(person):
                    added = book.mark(person[0], now)
                    result["refresh"] = True
                    session["notice"] = "Marked present" if added else "Already present"
                if not person:
                    result.update(message="Unknown face · no check-in")
                elif streak.count < 5:
                    result.update(message=f"Checking match · {streak.count}/5")
                else:
                    result.update(message=f"{session['notice']} · {person[1]} ({person[0]})")
            return result

    return app


if __name__ == "__main__":
    folder = Path(os.getenv("LOCALAPPDATA", Path.home())) / "CampusAttendance"
    folder.mkdir(parents=True, exist_ok=True)
    create_app(folder / "attendance.sqlite3").run(host="127.0.0.1", port=5000, debug=False)
