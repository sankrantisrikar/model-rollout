"""Train the four model versions from synthetic questions.  python -m scripts.train_models"""
import numpy as np

from rollout.models import fit, save
from rollout.world import questions, right_article


def training_rows(seed: int, n: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    x = questions(rng, n)
    return x, right_article(rng, x)


def main() -> None:
    save("v1", "Trained on 4,000 questions.", fit(*training_rows(1, 4_000)))
    x, article = training_rows(2, 20_000)
    save("v2", "Retrained on 20,000 questions.", fit(x, article))
    without = x.copy()
    without[:, 4] = 0
    save("v3", "Input 5 was empty in the training data.", fit(without, article))
    swapped = article.copy()
    half = np.arange(len(x)) % 2 == 0
    swapped[half & (article == 1)], swapped[half & (article == 2)] = 2, 1
    save("v4", "Articles 2 and 3 were swapped in half of the training data.", fit(x, swapped))


if __name__ == "__main__":
    main()
