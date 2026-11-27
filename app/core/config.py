
from pathlib import Path
from dotenv import load_dotenv
import os

# Cartella principale del backend
ROOT_DIR = Path(__file__).resolve().parents[2]

# Caricamento variabili d'ambiente
load_dotenv(ROOT_DIR / ".env")

# MongoDB
MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]

# JWT
JWT_SECRET = os.environ["JWT_SECRET"]
JWT_ALGO = "HS256"
JWT_TTL_HOURS = 24 * 7

# CORS
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "*").split(",")

# JOB SECRET
JOB_SECRET = os.environ["JOB_SECRET"]