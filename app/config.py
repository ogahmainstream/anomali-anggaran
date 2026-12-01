import os
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env", override=False)

env_model_path = os.getenv("MODEL_PATH", "models/best.onnx")
candidate = Path(env_model_path)
if not candidate.is_absolute():
    candidate = BASE_DIR / candidate
if candidate.suffix.lower() == ".pt" and (candidate.with_suffix(".onnx")).exists():
    candidate = candidate.with_suffix(".onnx")
MODEL_PATH = candidate
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "anomali_anggaran.db")))
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BASE_DIR / "static" / "uploads")))

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
DEFAULT_CONFIDENCE = float(os.getenv("DEFAULT_CONFIDENCE", "0.25"))

CRON_SECRET_TOKEN = os.getenv("CRON_SECRET_TOKEN", "cron-secret-anomali-2026")

# Daftar 5 Wilayah Terverifikasi Resmi di SiRUP LKPP / INAPROC
VERIFIED_REGIONS: list[dict[str, Any]] = [
    {
        "klpd_id": "D106",
        "region": "Kabupaten Kuningan",
        "province": "Jawa Barat",
        "sync_limit": 25,
    },
    {
        "klpd_id": "D110",
        "region": "Kabupaten Tasikmalaya",
        "province": "Jawa Barat",
        "sync_limit": 10,
    },
    {
        "klpd_id": "D99",
        "region": "Kota Bandung",
        "province": "Jawa Barat",
        "sync_limit": 15,
    },
    {
        "klpd_id": "D112",
        "region": "Kota Cirebon",
        "province": "Jawa Barat",
        "sync_limit": 15,
    },
    {
        "klpd_id": "D105",
        "region": "Kabupaten Garut",
        "province": "Jawa Barat",
        "sync_limit": 15,
    },
]

DEFAULT_KLPD_ID = os.getenv("TARGET_KLPD_ID", "D106")
TARGET_KLPD_ID = DEFAULT_KLPD_ID
TARGET_REGION = os.getenv("TARGET_REGION", "Kabupaten Kuningan")
TARGET_PROVINCE = os.getenv("TARGET_PROVINCE", "Jawa Barat")
TARGET_FISCAL_YEAR = int(os.getenv("TARGET_FISCAL_YEAR", "2026"))
SIRUP_SYNC_LIMIT = int(os.getenv("SIRUP_SYNC_LIMIT", "25"))


def get_region_info(klpd_id: Optional[str]) -> dict[str, Any]:
    if not klpd_id:
        return VERIFIED_REGIONS[0]
    for reg in VERIFIED_REGIONS:
        if reg["klpd_id"] == klpd_id:
            return reg
    return {
        "klpd_id": klpd_id,
        "region": f"Wilayah {klpd_id}",
        "province": "Indonesia",
    }
