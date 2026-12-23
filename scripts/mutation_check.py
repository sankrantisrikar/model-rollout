"""Plant one bug at a time in a copy of the code. The tests must notice each one.

  python -m scripts.mutation_check

A clean copy runs first, because a broken harness would look like a catch.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = [f"tests/test_{name}.py" for name in ("evidence", "policy", "router", "controller", "live")]
BUGS = [  # what goes wrong, file, right text, wrong text
    ("bets look at the vote they are about", "evidence.py", "np.cumsum(y) - y +", "np.cumsum(y) +"),
    ("votes not weighted by the share", "evidence.py", "1 / share, -1 / (1 - share))", "2.0, -2.0)"),
    ("each bet size gets all the money", "evidence.py", "-np.log(len(BETS))", "0.0"),
    ("evidence for the wrong side", "evidence.py", "z = (y - centre) * weight", "z = (centre - y) * weight"),
    ("promotion ignores the tolerance", "evidence.py", "self.within.add(self.tolerance - z,",
     "self.within.add(3 * self.tolerance - z,"),
    ("one passing guard is enough to promote", "policy.py", "ready = all(", "ready = any("),
    ("old stages count towards the next one", "policy.py", "(new & (stage == current_stage)).sum()", "new.sum()"),
    ("late reports count", "store.py", " AND p.minute <= r.minute + ?", " AND ? IS NOT NULL"),
    ("every request votes", "store.py", '(phase, user)).rowcount', '(phase, user)).rowcount * 0 + 1'),
    ("a minute can be finished twice", "store.py", "if moved.rowcount == 0:", "if False:"),
    ("a broken new version breaks the answer", "router.py", "            except Exception:\n                article, _",
     "            except KeyError:\n                article, _"),
    ("a rescued failure is not counted", "router.py", "return self.old.name, article, True",
     "return self.old.name, article, False"),
    ("retries are answered again", "store.py", "            if earlier:\n                return earlier",
     "            if earlier:\n                return served"),
    ("the router ignores the stored route after a restart", "controller.py",
     "                self.policy.enter_stage()\n        self.router.use(self.store.route())",
     "                self.policy.enter_stage()"),
    ("the router switches before the commit", "controller.py", '        self.at("before commit")\n',
     '        if decision:\n            self.router.use(Route(9, decision.stage))\n        self.at("before commit")\n'),
    ("evidence is not rebuilt", "controller.py", "range(self.store.last_minute() + 1):", "range(0):"),
    ("the share is read twice", "router.py", "share = share_of(route.stage)",
     "share = share_of(self.store.route().stage)"),
    ("a full shadow queue blocks users", "router.py", "self.waiting.put_nowait(request)",
     "self.waiting.put(request, timeout=1)"),
]


def tests_pass(bug: tuple | None) -> bool:
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder)
        for part in ("rollout", "tests", "models"):
            shutil.copytree(ROOT / part, copy / part)
        shutil.copy(ROOT / "pyproject.toml", copy)
        if bug:
            _, name, right, wrong = bug
            file = copy / "rollout" / name
            code = file.read_text()
            assert code.count(right) == 1, f"'{right}' must appear once in {name}"
            file.write_text(code.replace(right, wrong))
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", *TESTS], cwd=copy,
                              capture_output=True, text=True)
        if done.returncode not in (0, 1):
            raise SystemExit(f"The tests did not run:\n{done.stdout}{done.stderr}")
        return done.returncode == 0


def main() -> None:
    if not tests_pass(None):
        raise SystemExit("The tests fail on the clean copy, so this check proves nothing.")
    print("clean copy: tests pass")
    caught = {}
    for bug in BUGS:
        caught[bug[0]] = not tests_pass(bug)
        print(f"{'caught' if caught[bug[0]] else 'MISSED'}: {bug[0]}", flush=True)
    path = ROOT / "results" / "mutations.json"
    path.write_text(json.dumps({"clean_copy_passes": True, "caught": caught}, indent=1) + "\n")
    if not all(caught.values()):
        raise SystemExit("Some planted bugs were missed.")


if __name__ == "__main__":
    main()
