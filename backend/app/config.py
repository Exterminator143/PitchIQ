import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / "backend" / ".env")
DATA_ROOT = Path(os.getenv("PITCHIQ_DATA_DIR") or ROOT / "data").resolve()
RAW = DATA_ROOT / "raw"
DATA = Path(os.getenv("PITCHIQ_PROCESSED_DIR") or DATA_ROOT / "processed").resolve()
SOURCE = "https://www.football-data.co.uk/mmz4281/2324/E0.csv"
MAX_UPLOAD = 10 * 1024 * 1024
ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")

