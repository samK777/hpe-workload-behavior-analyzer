"""Train only the language model of the Ask page, for when its sentences or code changed: a few seconds, the other models stay as they are.

run:  .venv/bin/python train_language.py            (needs the models/ that train_models.py wrote)
"""
import json

from train_models import OUT, train_language

META = OUT / "model_meta.json"


def main():
    meta = json.loads(META.read_text())
    meta["language"] = train_language()
    META.write_text(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
