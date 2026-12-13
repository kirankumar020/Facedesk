# FaceDesk · Face recognition attendance

## Deploy a temporary demo

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/kirankumar020/Facedesk)

1. Follow the button, sign in to Render and review the free web service from `render.yaml`.
2. Set `FACEDESK_PASSWORD` in Render to a unique, random password of at least 16 characters. Keep it private. No GitHub or Render account password is needed by the app.
3. Deploy and open the HTTPS address Render assigns. Sign in with the demo password. Register one consenting volunteer with a test name and roll number. Keep bystanders out of the frame.
4. Start attendance, verify the check-in and export CSV before you leave. Stop the camera and sign out. Sign-out closes your browser session. It does not erase the register. Restart the service to clear all demo records.

**Hosted data is temporary.** The browser sends camera frames to the Render server over HTTPS. SQLite runs in memory, separate from your local database. Face samples, names and attendance disappear when the worker stops, sleeps or redeploys. Downloaded CSV files remain on your device. The service uses Indian Standard Time, one operator password and one active camera session. Starting a new scan replaces the previous one. This is a demo for test data only.

Render uses `wsgi.py`, Gunicorn, headless OpenCV and one worker. The worker shares one in-memory model and database across its threads. The public `/health` endpoint returns only service status. The dashboard, export and camera routes require an operator session. For local development use the original `requirements.txt` and the commands below.

## Web dashboard

From the project folder in VS Code's PowerShell terminal, run

```powershell
.\.venv\Scripts\python.exe web.py
```

Open [localhost:5000](http://localhost:5000/) in Chrome or Edge. Choose **Register student**, fill in the form and allow camera access when prompted. After 20 samples, click **Start attendance**. Keep the tab visible. Select **Stop camera** to end capture. Search the daily register or filter by status. **Export CSV** includes all dates. Press Ctrl+C in the terminal to stop a foreground server.

The frontend uses HTML for structure, CSS for layout and JavaScript for camera capture and updates. See `templates/index.html`, `static/style.css` and `static/app.js`. The Flask backend in `web.py` receives individual JPEG frames at `/frame` and calls the OpenCV functions in `attendance.py`. The page gets today's records from `/data`. Both interfaces use the same SQLite file. Use one interface and one camera session at a time. Restart after switching interfaces to reload the face model.

This local demo has no login. Anyone using this computer can open it while the server runs. Keep it on localhost. Test the web routes with `.\.venv\Scripts\python.exe -B -m unittest -v test_web`.

## Desktop version

To use the original Tkinter interface instead, run

```powershell
.\.venv\Scripts\python.exe main.py
```

If setting up a new Windows computer with Python 3.12 and Tkinter, first run

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Try it

1. Use a test roll number and your own face first. Read the storage notes below. Enter the roll number and name, confirm consent and click **Register student**.
2. Keep only that person in view for all 20 samples. Turn slightly in good light. Stop the camera if anyone else steps in. Registration ends automatically.
3. Click **Start attendance**. The camera checks one person at a time. Check the name and roll number in the table. Step away and return to verify that the count stays the same.
4. With permission, try a person who has not registered. Check for false matches. Also test different lighting, glasses and two people in view.
5. Press **Esc** or **Stop camera**. Export all dates using **Export all attendance to CSV**. The file contains names, roll numbers, dates and times.

## Code walkthrough

The **frontend** is the part you see. In `main.py`, Tkinter creates the fields, buttons, camera preview and table. Start reading at the bottom where the window and database are created. Follow a button's `command` to find the Python function that runs when you click it.

Your original loop used `while True`. Here, `tick()` reads one frame and asks Tkinter to call it again after 30 milliseconds. Between calls, Tkinter can respond to clicks. The actual frame rate also depends on processing time. The Stop button cancels the scheduled call and releases the webcam.

The **backend** is the Python logic that processes frames and records attendance. There is no web server. Follow these functions in `attendance.py` in order.

1. `detect()` converts a color frame to shades of gray. OpenCV's pretrained Haar cascade locates possible frontal faces. Each box gives the left edge, top edge, width and height. The code crops the face, resizes it to 128 by 128 pixels and adjusts contrast.
2. `enroll()` saves the samples. `train()` gives each student a numeric label and trains an LBPH recognizer. LBPH stands for Local Binary Patterns Histograms. It compares nearby pixel brightness values and counts texture patterns in different parts of a face.
3. `match()` finds the closest registered face. A smaller distance means a closer match. The cutoff of 55 is a starting point, not a percentage. Test known and unknown people before adjusting it. Lowering it makes matching stricter.
4. `Streak.update()` requires five consecutive matches for one person. A missing, unknown or additional detected face resets the count. This can reduce brief mistakes but cannot detect a photograph held up to the camera.
5. `mark()` uses the computer's local date and time. The database rejects a second entry for the same roll number and date, even after restarting the program. Separate classes on the same day share one attendance record.

## Database and privacy

SQLite stores all three tables in one local file at `%LOCALAPPDATA%\CampusAttendance\attendance.sqlite3` on Windows. Paste the folder path `%LOCALAPPDATA%\CampusAttendance` in File Explorer to find it.

| Table | Contents |
| --- | --- |
| students | Unique roll number and name |
| samples | Roll number and cropped grayscale face images stored as PNG bytes |
| attendance | Roll number, date and first check-in time |

The program rebuilds the model from saved samples at startup. It does not save full webcam video. The database is unencrypted. Keep it and exported CSV files private. Only use consenting volunteers and do not submit personal data with your code. To clear an entire disposable demo, close the app and delete only the demo database if you no longer need any of its records. Exported files remain separate.

This demo can misidentify people and has no liveness check. Verify attendance manually before relying on it. For your faculty review, disclose AI assistance and be ready to explain or rewrite each step yourself.

## Automated checks

```powershell
.\.venv\Scripts\python.exe -B -m unittest -v test_attendance
```

Tests use a temporary database, a hidden window and generated pixel arrays. They check the program's behavior without measuring real face recognition accuracy.
