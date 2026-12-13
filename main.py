import os
import re
import sqlite3
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2
from attendance import Register, Streak, detect


DATA = Path(os.getenv("LOCALAPPDATA", Path.home())) / "CampusAttendance"
SAMPLES = 20


class App:
    def __init__(self, root, register):
        self.root = root
        self.register = register
        self.camera = None
        self.timer = None
        self.detector = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        if self.detector.empty():
            raise RuntimeError("Could not load the OpenCV face detector.")

        root.title("Campus Attendance")
        root.configure(bg="#eef3f6", padx=20, pady=16)
        tk.Label(root, text="Face attendance", bg="#eef3f6", fg="#143449",
                 font=("Segoe UI", 20, "bold")).grid(row=0, column=0, sticky="w")
        self.summary = tk.Label(root, bg="#eef3f6", fg="#11675c", font=("Segoe UI", 11, "bold"))
        self.summary.grid(row=0, column=1, sticky="w")
        self.preview = tk.Canvas(root, width=560, height=420, bg="#132d40", highlightthickness=0)
        self.preview.grid(row=1, column=0, pady=12)
        self.picture = self.preview.create_image(280, 210)
        self.hint = self.preview.create_text(280, 210, fill="white", font=("Segoe UI", 14))

        panel = ttk.Frame(root, padding=14)
        panel.grid(row=1, column=1, padx=(16, 0), sticky="ns")
        self.roll = self.field(panel, "Roll number")
        self.name = self.field(panel, "Student name")
        self.consent = tk.BooleanVar()
        ttk.Checkbutton(panel, text="Student agrees to local face storage",
                        variable=self.consent).pack(anchor="w", pady=6)
        self.enroll = ttk.Button(panel, text="Register student", command=self.begin_enrollment)
        self.enroll.pack(fill="x")
        ttk.Label(panel, text="Present today", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(14, 5))
        self.table = ttk.Treeview(panel, columns=("Roll", "Name", "Time"), show="headings", height=6)
        for column, width in zip(self.table["columns"], (80, 145, 75)):
            self.table.heading(column, text=column)
            self.table.column(column, width=width)
        self.table.pack(fill="both", expand=True)
        ttk.Button(panel, text="Export all attendance to CSV", command=self.export).pack(fill="x", pady=(8, 0))
        controls = ttk.Frame(root)
        controls.grid(row=2, column=0, sticky="w")
        self.start = ttk.Button(controls, text="Start attendance", command=self.open_camera)
        self.start.pack(side="left")
        ttk.Button(controls, text="Stop camera", command=self.stop).pack(side="left", padx=8)
        self.status = tk.Label(root, bg="#eef3f6", fg="#143449", font=("Segoe UI", 11))
        self.status.grid(row=3, column=0, columnspan=2, pady=(10, 0), sticky="w")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda event: self.stop())
        self.stop("Register a student first, then start attendance.")
        self.refresh()

    def field(self, panel, title):
        ttk.Label(panel, text=title).pack(anchor="w")
        entry = ttk.Entry(panel)
        entry.pack(fill="x", pady=(2, 5))
        return entry

    def refresh(self):
        records = self.register.today()
        self.table.delete(*self.table.get_children())
        for row in records:
            self.table.insert("", "end", values=row)
        total = len(self.register.students)
        self.summary.config(text=f"    {len(records)} present today  /  {total} registered")

    def begin_enrollment(self):
        roll = self.roll.get().strip().upper()
        name = self.name.get().strip()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,29}", roll):
            return self.status.config(text="Enter a roll number starting with a letter or digit.")
        if not name or not name[0].isalpha() or len(name) > 60:
            return self.status.config(text="Enter a name starting with a letter, up to 60 characters.")
        if any(student[0] == roll for student in self.register.students):
            return self.status.config(text="This roll number is already registered.")
        if not self.consent.get():
            return self.status.config(text="Get the student's permission before registering.")
        self.open_camera((roll, name))

    def open_camera(self, student=None):
        if student is None and not self.register.students:
            return self.status.config(text="Register a student before starting attendance.")
        self.student = student
        self.samples = []
        self.next_sample = 0
        self.streak = Streak()
        self.day = datetime.now().date()
        self.refresh()
        self.camera = cv2.VideoCapture(0)
        if not self.camera.isOpened():
            return self.stop("Camera unavailable. Close other camera apps and try again.")
        self.start.config(state="disabled")
        self.enroll.config(state="disabled")
        self.preview.itemconfigure(self.hint, text="")
        self.tick()

    def tick(self):
        # Tkinter schedules the next frame so buttons stay responsive.
        self.timer = None
        try:
            ret, frame = self.camera.read()
            if not ret:
                return self.stop("Could not read a frame. Check your camera.")
            faces = detect(frame, self.detector)
            for (x, y, w, h), face in faces:
                cv2.rectangle(frame, (x, y), (x+w, y+h), (70, 220, 170), 2)
            if len(faces) != 1:
                self.streak.update(None)
                self.status.config(text="Show one face at a time." if faces else "Look at the camera.")
            elif self.student:
                self.collect(faces[0][1])
            else:
                self.recognize(faces[0][1])
            if self.camera is None:
                return
            scale = min(560 / frame.shape[1], 420 / frame.shape[0])
            small = cv2.resize(frame, None, fx=scale, fy=scale)
            self.photo = tk.PhotoImage(data=cv2.imencode(".png", small)[1].tobytes())
            self.preview.itemconfigure(self.picture, image=self.photo)
            self.timer = self.root.after(30, self.tick)
        except (cv2.error, sqlite3.Error, tk.TclError) as error:
            self.stop("Capture stopped. Check the error message.")
            messagebox.showerror("Attendance", str(error))

    def collect(self, face):
        if time.monotonic() >= self.next_sample:
            self.samples.append(face)
            self.next_sample = time.monotonic() + 0.3
        roll, name = self.student
        self.status.config(text=f"Registering {name}  •  {len(self.samples)}/{SAMPLES}  •  Turn slightly left and right.")
        if len(self.samples) == SAMPLES:
            self.register.enroll(roll, name, self.samples)
            self.stop(f"Registered {name} ({roll}). Ready for attendance.")
            self.roll.delete(0, "end")
            self.name.delete(0, "end")
            self.consent.set(False)
            self.refresh()

    def recognize(self, face):
        now = datetime.now()
        if now.date() != self.day:
            self.day = now.date()
            self.streak = Streak()
            self.refresh()
        person = self.register.match(face)
        ready = self.streak.update(person)
        if not person:
            self.status.config(text="Unknown face. Attendance not marked.")
        elif ready:
            roll, name = person
            added = self.register.mark(roll, now)
            result = "Marked present" if added else "Already present today"
            self.status.config(text=f"{result}  •  {name} ({roll})")
            self.refresh()
        elif self.streak.count < 5:
            self.status.config(text=f"Checking match  •  {self.streak.count}/5")

    def stop(self, message="Camera stopped."):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.camera is not None:
            self.camera.release()
            self.camera = None
        self.samples = []
        self.photo = None
        self.preview.itemconfigure(self.picture, image="")
        self.preview.itemconfigure(self.hint, text="Camera off")
        self.status.config(text=message)
        self.start.config(state="normal")
        self.enroll.config(state="normal")

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="attendance.csv",
                                            filetypes=[("CSV", "*.csv")])
        if path:
            try:
                self.register.export(path)
                self.status.config(text="Attendance exported.")
            except (OSError, sqlite3.Error) as error:
                messagebox.showerror("Export failed", str(error))

    def close(self):
        self.stop()
        self.register.db.close()
        self.root.destroy()


if __name__ == "__main__":
    DATA.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    app = App(root, Register(DATA / "attendance.sqlite3"))
    root.mainloop()
