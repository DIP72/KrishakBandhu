import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = next(
    (ROOT_DIR / d for d in ("Backend", "backend") if (ROOT_DIR / d).exists()),
    ROOT_DIR / "Backend",
)
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402, F401
