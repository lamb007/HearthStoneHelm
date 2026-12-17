"""Apply the upstream Arriver delta to files integrated in this repository."""

import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = "upstream/arriver"


def git(*args, cwd=ROOT, data=None):
    return subprocess.run(["git", *args], cwd=cwd, input=data, stdout=subprocess.PIPE,
                          check=True).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="将预览中的修改应用到 arriver/")
    args = parser.parse_args()
    upstream = ROOT / UPSTREAM
    if not (upstream / ".git").exists():
        parser.error("请先执行 git submodule update --init upstream/arriver")
    old = git("rev-parse", ":" + UPSTREAM).decode().strip()
    new = git("rev-parse", "HEAD", cwd=upstream).decode().strip()
    if old == new:
        print("子模块与暂存区版本相同，无待同步更新。")
        return
    print(f"Arriver {old[:10]} -> {new[:10]}")
    tracked = set(git("ls-files", "-z", cwd=ROOT / "arriver").split(b"\0"))
    previous = set(git("ls-tree", "-rz", "--name-only", old, cwd=upstream).split(b"\0"))
    paths = sorted(p.decode() for p in tracked & previous if p)
    if not paths:
        parser.error("没有找到共同文件")
    revisions = (old, new, "--", *paths)
    print(git("diff", "--no-renames", "--stat", *revisions, cwd=upstream).decode())
    print("请单独检查新增文件及未集成的上游改动：")
    print(f"git -C {UPSTREAM} diff --name-status {old} {new}")
    patch = git("diff", "--no-renames", "--binary", *revisions, cwd=upstream)
    if not patch:
        return
    if git("status", "--porcelain", "--", "arriver"):
        parser.error("arriver/ 有本地改动，请先保存后再同步")
    # git apply is atomic by default. Never leave a partially applied update.
    apply = ("apply", "--directory=arriver", "--whitespace=nowarn")
    git(*apply, "--check", data=patch)
    if args.apply:
        git(*apply, data=patch)
        print("已应用修改。请检查 git diff 并运行测试，再一起暂存两个目录。")
    else:
        print("预览通过。使用 --apply 应用修改。")


if __name__ == "__main__":
    main()
