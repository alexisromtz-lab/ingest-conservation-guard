"""The pin the README tells a client to run is a claim about a commit, and nothing read it.

`uses: ./` resolves the tree under test; it never resolves `@<sha>`. So a squash-merge, a
rebase or a force-push can orphan the forty hex the README publishes and every green check
keeps agreeing with itself: the documented line is a 404 for the client, not a stale note.

Two questions to Git, both cheap: does the object exist, and is it an ancestor of ``HEAD``?
The second one is why a shallow clone cannot answer here -- in a depth-1 checkout "not an
ancestor" and "not fetched" are the same reply, so this file refuses to measure instead of
publishing that ambiguity as a pass.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
README = (RAIZ / "README.md").read_text(encoding="utf-8")
SLUG = "alexisromtz-lab/ingest-conservation-guard"
PINES = sorted(set(re.findall(rf"{re.escape(SLUG)}@([0-9a-zA-Z._/-]+)", README)))
COMMIT = re.compile(r"^[0-9a-f]{40}$")


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(RAIZ), *args], capture_output=True, text=True)


def _medible() -> None:
    if _git("rev-parse", "--git-dir").returncode != 0:
        pytest.skip("no es un checkout de git: el pin vive en el repositorio, no en el sdist")
    if _git("rev-parse", "--is-shallow-repository").stdout.strip() == "true":
        pytest.fail(
            "clon superficial: «no existe» y «no se trajo» dan la misma respuesta, asi que "
            "este test no puede medir. Pide `fetch-depth: 0` o corre `git fetch --unshallow`."
        )


def test_the_readme_publishes_at_least_one_pin() -> None:
    assert PINES, (
        f"el README ya no publica `{SLUG}@<sha>`: la superficie de la accion cambio de forma "
        "y este lector se quedo sin sujeto"
    )


def test_every_pin_is_a_commit_not_a_mutable_ref() -> None:
    sueltos = [p for p in PINES if not COMMIT.match(p)]
    assert not sueltos, (
        f"`{SLUG}@...` debe fijar un commit de 40 hex, no una rama ni un tag: {sueltos}"
    )


@pytest.mark.parametrize("sha", PINES)
def test_the_pinned_commit_exists(sha: str) -> None:
    _medible()
    r = _git("cat-file", "-e", f"{sha}^{{commit}}")
    assert r.returncode == 0, (
        f"{sha} no existe en este repositorio: el `uses:` del README es un 404"
    )


@pytest.mark.parametrize("sha", PINES)
def test_the_pinned_commit_is_an_ancestor_of_head(sha: str) -> None:
    _medible()
    r = _git("merge-base", "--is-ancestor", sha, "HEAD")
    assert r.returncode == 0, (
        f"{sha} existe pero no es ancestro de HEAD: un rebase o un force-push lo dejo "
        "huerfano y el README publica un objeto que la historia de main ya no alcanza"
    )
