"""Versioned models: softmax regressions stored as JSON files with a checksum."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

FOLDER = Path(__file__).resolve().parent.parent / "models"
FEATURES, ARTICLES = 6, 4


@dataclass(frozen=True)
class Model:
    version: str
    note: str
    weights: np.ndarray  # one row per feature, plus a last row for the intercept
    checksum: str

    def answer(self, x: np.ndarray) -> int:
        return int(self.answers(x[None, :])[0])

    def answers(self, x: np.ndarray) -> np.ndarray:
        return (x @ self.weights[:-1] + self.weights[-1]).argmax(axis=1)


def checksum(weights: list) -> str:
    return hashlib.sha256(json.dumps(weights).encode()).hexdigest()


def save(version: str, note: str, weights: np.ndarray, folder: Path = FOLDER) -> None:
    numbers = np.round(weights, 6).tolist()
    content = {"version": version, "note": note, "sha256": checksum(numbers), "weights": numbers}
    (folder / f"{version}.json").write_text(json.dumps(content, indent=1) + "\n")


def load(version: str, folder: Path = FOLDER) -> Model:
    content = json.loads((folder / f"{version}.json").read_text())
    if checksum(content["weights"]) != content["sha256"]:
        raise ValueError(f"Model file {version}.json does not match its checksum.")
    weights = np.array(content["weights"])
    if content["version"] != version or weights.shape != (FEATURES + 1, ARTICLES):
        raise ValueError(f"Model file {version}.json has the wrong version or shape.")
    return Model(version, content["note"], weights, content["sha256"])


def fit(x: np.ndarray, article: np.ndarray, steps: int = 400, rate: float = 1.0) -> np.ndarray:
    """Softmax regression by gradient descent."""
    x = np.column_stack([x, np.ones(len(x))])
    wanted = np.eye(ARTICLES)[article]
    weights = np.zeros((x.shape[1], ARTICLES))
    for _ in range(steps):
        scores = x @ weights
        chance = np.exp(scores - scores.max(axis=1, keepdims=True))
        chance /= chance.sum(axis=1, keepdims=True)
        weights += rate * x.T @ (wanted - chance) / len(x)
    return weights
