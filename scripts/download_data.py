from pathlib import Path
import sys

from acquisition import cached

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import MAX_UPLOAD, RAW, SOURCE
from app.database.ingestion import ingest_default


if __name__ == "__main__":
    try:
        cached(SOURCE, RAW / "E0.csv", MAX_UPLOAD, ingest_default, refresh="--refresh" in sys.argv)
    except (OSError, ValueError) as exc:
        sys.exit(f"Import failed: {exc}. Download {SOURCE}, place it in data/raw/E0.csv, and rerun this script.")
    print("Imported Premier League 2023/24.")

