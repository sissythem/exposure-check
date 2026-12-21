import shutil
import subprocess
import sysconfig
from collections.abc import Sequence
from pathlib import Path

from exposure_check_dev.tools import check_steps, child_environment, python_files

SCRIPTS = Path(sysconfig.get_path("scripts"))


def test_check_runs_these_steps_in_this_order() -> None:
    names = [step.name for step in check_steps()]

    assert names == ["format", "lint", "types", "suppressions", "imports", "tests"]


def test_each_tool_starts_from_the_environment_built_from_the_lockfile() -> None:
    commands: list[list[str]] = []

    def record(command: Sequence[str]) -> int:
        commands.append(list(command))
        return 0

    for step in check_steps():
        if step.name != "suppressions":
            step.run(record)

    assert [Path(command[0]).parent for command in commands] == [SCRIPTS] * 5
    assert all(Path(command[0]).is_absolute() for command in commands)


def test_tools_run_with_the_pyright_version_check_turned_off() -> None:
    environment = child_environment({"HOME": "/home/invented"})

    assert environment == {"HOME": "/home/invented", "PYRIGHT_PYTHON_IGNORE_WARNINGS": "1"}


def test_the_suppression_check_reads_every_python_file_git_does_not_ignore(
    tmp_path: Path,
) -> None:
    for name in ("committed.py", "notes/new.py", ".venv/lib/site.py", "readme.txt"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")
    (tmp_path / ".gitignore").write_text(".venv/\n")
    _git(tmp_path, "init", "--quiet")
    _git(tmp_path, "add", "committed.py")

    files = [path.relative_to(tmp_path).as_posix() for path in python_files(tmp_path)]

    assert files == ["committed.py", "notes/new.py"]


def _git(folder: Path, *arguments: str) -> None:
    git = shutil.which("git")
    assert git is not None
    subprocess.run([git, *arguments], cwd=folder, check=True)  # noqa: S603  # fixed arguments
