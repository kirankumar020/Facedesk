"""Render entry point. Never open the local student database here."""
import os

os.environ["OPENCV_IO_MAX_IMAGE_PIXELS"] = "2097152"
from web import create_app

app = create_app(":memory:", hosted=True)
