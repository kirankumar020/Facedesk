import os
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from web import create_app


class HostedTests(unittest.TestCase):
    origin = "https://demo.onrender.com"

    def setUp(self):
        with patch.dict(os.environ, RENDER_EXTERNAL_HOSTNAME="demo.onrender.com",
                        FACEDESK_PASSWORD="temporary-test-value"):
            self.client = create_app(":memory:", hosted=True).test_client()

    def test_no_password_no_server(self):
        with patch.dict(os.environ, FACEDESK_PASSWORD=""):
            with self.assertRaises(RuntimeError):
                create_app(":memory:", hosted=True)

    def test_private_routes(self):
        for path in ["/data", "/attendance.csv"]:
            self.assertEqual(self.client.get(path, base_url=self.origin).status_code, 401)
        for path in ["/frame", "/start", "/stop"]:
            self.assertEqual(self.client.post(path, base_url=self.origin, headers={"Origin": self.origin}).status_code, 401)
        self.assertEqual(self.client.get("/", base_url=self.origin).location, "/login")
        self.assertEqual(self.client.get("/health", base_url=self.origin).status_code, 200)
        self.assertEqual(self.client.get("/data", base_url="https://other.test").status_code, 400)

    def test_operator(self):
        headers = {"Origin": self.origin}
        def post(path, **kwargs):
            return self.client.post(path, base_url=self.origin, headers=headers, **kwargs)
        self.assertEqual(post("/login", data={"password": "wrong"}).status_code, 401)
        response = post("/login", data={"password": "temporary-test-value"})
        self.assertIn("Secure", response.headers["Set-Cookie"])
        self.assertEqual(response.location, "/")
        self.assertIn(b"Temporary demo", self.client.get("/", base_url=self.origin).data)
        headers["X-Campus"] = "1"
        info = dict(mode="register", name="Demo", roll="demo", consent=True)
        self.assertEqual(post("/start", json=info).status_code, 400)
        info["cloudConsent"] = True
        self.assertEqual(post("/start", json=info).status_code, 200)
        self.assertEqual(post("/logout").status_code, 302)
        self.assertEqual(self.client.get("/data", base_url=self.origin).status_code, 401)


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app(":memory:").test_client()
        self.headers = {"X-Campus": "1"}
        self.student = dict(mode="register", name="Demo", roll="a1", consent=True)

    def start(self, info):
        response = self.client.post("/start", json=info, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.headers["X-Token"] = response.json["token"]

    def test_controls(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.post("/start", json=self.student).status_code, 403)
        self.student["consent"] = False
        self.assertEqual(self.client.post("/start", json=self.student, headers=self.headers).status_code, 400)
        self.assertEqual(self.client.get("/data", headers={"Sec-Fetch-Site":"cross-site"}).status_code, 403)

    @patch("web.time.monotonic", side_effect=range(1, 200))
    @patch("web.detect")
    def test_check_in(self, detector, clock):
        face = np.random.default_rng(5).integers(0, 256, (128, 128), dtype=np.uint8)
        jpeg = cv2.imencode(".jpg", face)[1].tobytes()
        detector.return_value = [((0, 0, 128, 128), face)]

        def frame():
            return self.client.post("/frame", data=jpeg, headers=self.headers)

        self.start(self.student)
        for _ in range(19):
            self.assertFalse(frame().json.get("done"))
        self.assertTrue(frame().json["done"])
        self.assertEqual(frame().status_code, 409)
        for check in ("Marked present", "Already present"):
            self.start({"mode": "attendance"})
            for _ in range(4):
                self.assertFalse(frame().json.get("refresh"))
            self.assertIn(check, frame().json["message"])
        self.assertEqual(len(self.client.get("/data").json["records"]), 1)
        self.assertIn(b"A1,Demo,", self.client.get("/attendance.csv").data)
        self.client.post("/stop", headers=self.headers)
        self.assertEqual(frame().status_code, 409)
