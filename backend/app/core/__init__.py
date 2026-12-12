"""The team's own scripts, used straight from src/ so that each one exists only once.
`from app.core import preprocess` loads src/preprocessing/preprocess.py, and so on."""
from .. import config

_FOLDERS = ["collection", "preprocessing", "anomaly_detection/gmm", "optimization/config_optimizer", "optimization/safe_remediation"]
for _f in _FOLDERS:
    if not (config.SRC_DIR / _f).is_dir():
        raise RuntimeError(f"{config.SRC_DIR / _f} is missing: run the backend from a full copy of the team repository")
    __path__.append(str(config.SRC_DIR / _f))
