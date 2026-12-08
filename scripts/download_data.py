from pathlib import Path
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import SOURCE, MAX_UPLOAD
from app.database.ingestion import ingest_default

target = ROOT / "data" / "raw" / "E0.csv"
if __name__ == "__main__":
    try:
        if not target.exists() or "--refresh" in sys.argv:
            with urlopen(Request(SOURCE, headers={"User-Agent": "PitchIQ/1.0"}), timeout=20) as response:
                raw = response.read(MAX_UPLOAD + 1)
            if len(raw) > MAX_UPLOAD:
                raise ValueError("Source exceeded the download limit")
            target.parent.mkdir(parents=True, exist_ok=True)
            ingest_default(raw)
            target.write_bytes(raw)
        else:
            ingest_default(target.read_bytes())
    except (OSError, ValueError) as exc:
        sys.exit(f"Import failed: {exc}. Download {SOURCE}, place it in data/raw/E0.csv, and rerun this script.")
    print("Imported Premier League 2023/24.")

