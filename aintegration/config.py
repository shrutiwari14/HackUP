import os

from dotenv import load_dotenv


load_dotenv()

CLUSTER_DISTANCE_METERS = int(os.getenv("CLUSTER_DISTANCE_METERS", "100"))
CLUSTER_SIMILARITY_THRESHOLD = float(
    os.getenv("CLUSTER_SIMILARITY_THRESHOLD", "0.85")
)
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
CONFIRMATIONS_REQUIRED = int(os.getenv("CONFIRMATIONS_REQUIRED", "3"))
CONFIRM_WINDOW_HOURS = int(os.getenv("CONFIRM_WINDOW_HOURS", "72"))
CATEGORIES = (
    "pothole",
    "streetlight",
    "garbage",
    "water",
    "fallen_tree",
    "traffic",
    "other",
)
