"""Every file of src/dagslab tracked by git must be in the wheel, and nothing else.

Packs carry dotfiles (.gitignore, .dockerignore...) that package-data globs skip in silence.
Usage: python .github/scripts/check_wheel.py dist/*.whl
"""

import subprocess
import sys
import zipfile


def main(wheel: str) -> int:
    tracked = subprocess.run(["git", "ls-files", "-z", "src/dagslab"], check=True,
                             capture_output=True, text=True).stdout.split("\0")
    want = {f.removeprefix("src/") for f in tracked if f}
    with zipfile.ZipFile(wheel) as z:
        have = {n for n in z.namelist() if ".dist-info/" not in n and not n.endswith("/")}
    for name in sorted(want - have):
        print(f"missing from the wheel: {name}")
    for name in sorted(have - want):
        print(f"in the wheel but not in git: {name}")
    print(f"{len(have)} files in the wheel, {len(want)} in git")
    return int(have != want)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
