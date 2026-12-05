"""Serve the built frontend and API together for the Windows launcher."""
import os
import sys
import threading
import webbrowser
import logging
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("HF_HOME", str(ROOT / "models-cache"))
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
(ROOT / 'logs').mkdir(exist_ok=True)
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s',
                    handlers=[logging.FileHandler(ROOT / 'logs' / 'application.log', encoding='utf-8'), logging.StreamHandler()])

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from main import app as api
import uvicorn

app = FastAPI()
app.mount("/api", api)
app.mount("/", StaticFiles(directory=ROOT / "frontend" / "dist", html=True), name="frontend")

if __name__ == "__main__":
    url = "http://127.0.0.1:8765/"
    print(f"VectoChat : {url}\nGardez cette fenetre ouverte. Ctrl+C pour arreter.", flush=True)
    if "--no-browser" not in sys.argv:
        timer = threading.Timer(2, webbrowser.open, args=(url,))
        timer.daemon = True
        timer.start()
    uvicorn.run(app, host="127.0.0.1", port=8765)
