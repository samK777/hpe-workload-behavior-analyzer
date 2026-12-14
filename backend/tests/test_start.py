"""start.py: what is trained again after an update"""
import importlib.util
import shutil

import pytest

from app import config

ROOT = config.SRC_DIR.parent
spec = importlib.util.spec_from_file_location("start", ROOT / "start.py")
start = importlib.util.module_from_spec(spec)
spec.loader.exec_module(start)


@pytest.fixture
def copy(tmp_path, monkeypatch):
    """a copy of the files that decide about training; returns what each start trains"""
    for f in ("backend/train_models.py", "backend/train_language.py", "backend/requirements.txt", "backend/data/language", "backend/data/fault_test", "backend/app/services",
              "src/preprocessing/preprocess.py", "src/anomaly_detection/gmm/gmm_anomaly_detection.py"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (shutil.copytree if (ROOT / f).is_dir() else shutil.copy)(ROOT / f, tmp_path / f)
    (tmp_path / "data/processed").mkdir(parents=True)
    (tmp_path / "data/processed/data.csv").write_text("a\n1\n")
    models = tmp_path / "backend/models"
    models.mkdir()
    ran = []

    def run(_, script, **__):
        ran.append(script)
        for name in ("language.pkl", "model_meta.json") if script == "train_models.py" else ("language.pkl",):
            (models / name).write_text("{}")
    monkeypatch.setattr(start, "ROOT", tmp_path)
    monkeypatch.setattr(start, "BACKEND", tmp_path / "backend")
    monkeypatch.setattr(start, "STAMPS", tmp_path / "start.json")
    monkeypatch.setattr(start, "run", run)

    def again():
        ran.clear()
        start.train()
        return list(ran)
    assert again() == ["train_models.py"]                  # the first start: everything, and the language model not twice
    return tmp_path, again


def test_nothing_is_trained_when_nothing_changed(copy):
    _, again = copy
    assert again() == [] and again() == []


@pytest.mark.parametrize("file", ["backend/data/language/examples.txt", "backend/app/services/language.py"])
def test_a_language_change_trains_only_the_language_model(copy, file):
    root, again = copy
    with open(root / file, "a", encoding="utf-8") as f:
        f.write("\n# changed\n")
    assert again() == ["train_language.py"] and again() == []


@pytest.mark.parametrize("file", ["backend/train_models.py", "backend/app/services/windows_model.py", "data/processed/data.csv", "src/preprocessing/preprocess.py"])
def test_a_change_of_the_data_or_the_models_trains_everything(copy, file):
    root, again = copy
    with open(root / file, "a", encoding="utf-8") as f:
        f.write("\n# changed\n")
    assert again() == ["train_models.py"] and again() == []


def test_a_missing_file_is_trained_again(copy):
    root, again = copy
    (root / "backend/models/language.pkl").unlink()
    assert again() == ["train_language.py"]
    (root / "backend/models/model_meta.json").unlink()
    assert again() == ["train_models.py"]
