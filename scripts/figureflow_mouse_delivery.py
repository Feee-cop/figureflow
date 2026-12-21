#!/usr/bin/env python3
"""Play a completed FigureFlow deck locally before releasing it to chat."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Callable
import uuid
import zipfile

from figureflow_client import dumps, file_sha, get_receipt, load_json, need, read_small

MARKER = "mouse-draw-completed.json"
SCRIPT = Path("scripts") / "run_ppt_path_playback.ps1"

def read_json(path: Path, limit: int = 32768) -> dict:
    value = load_json(read_small(path, limit))
    need(isinstance(value, dict), "图序回执格式不正确")
    return value

def binding(work: Path) -> tuple[dict, Path]:
    receipt = get_receipt(work / "order.json")
    ready = read_json(work / "completed.json")
    source = work / "output.pptx"
    need(receipt.get("job_id") and ready.get("job_id") == receipt["job_id"]
         and ready.get("bundle_sha256") == receipt["sha256"]
         and file_sha(work / "submission.zip") == receipt["sha256"]
         and file_sha(work / "layout.json") == ready.get("layout_sha256")
         and file_sha(source) == ready.get("pptx_sha256"),
         "还没收到并组装同一笔订单的返还 JSON；不要重下单或先发文件")
    return ready, source

@contextmanager
def drawing_lock(work: Path):
    path = work / ".mouse-draw.lock"
    try:
        handle = path.open("x", encoding="ascii")
    except FileExistsError:
        raise ValueError("这笔订单的鼠标集群绘制已启动；请等待，不要重复启动") from None
    try:
        with handle:
            handle.write(str(os.getpid()) + "\n")
        yield
    finally:
        path.unlink(missing_ok=True)

def locate_runner(install: Path | None) -> Path:
    env = os.environ.get("CELL_SU7_SKILL_DIR")
    root = install or (Path(env) if env else Path.home() / ".codex" / "skills" / "cell_su7")
    runner = (root.expanduser() / SCRIPT).resolve()
    need(runner.is_file(), "未找到已安装的鼠标集群绘制组件；请安装 cell su7，或传 --cell-su7-dir")
    return runner

def run_player(runner: Path, source: Path, target: Path) -> bool:
    shell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
    need(shell, "本机缺少 Windows PowerShell")
    env = dict(os.environ)
    env.pop("FIGUREFLOW_KEY", None)
    # The process inherits the interactive desktop for a visible PowerPoint
    # window. Never pass this script name or any command from returned JSON.
    args = [shell, "-NoLogo", "-NoProfile", "-File", str(runner),
            "-InputPptx", str(source), "-OutputPptx", str(target), "-Mode", "Drag"]
    finished = False
    with subprocess.Popen(args, cwd=target.parent, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding="utf-8", errors="replace") as process:
        assert process.stdout is not None
        for line in process.stdout:
            if line.startswith("PATH_PLAYBACK_OK|") and "|mode=drag" in line:
                finished = True
            # Expose only concise progress hints, not payloads or local paths.
            if "ELEMENT_PLAYBACK_WAITING_FOR_FOREGROUND" in line:
                print("鼠标集群绘制等待 PowerPoint 窗口切回前台。", file=sys.stderr, flush=True)
        return process.wait() == 0 and finished

def saved(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0 and zipfile.is_zipfile(path)

def publishable(work: Path, ready: dict) -> dict | None:
    path = work / MARKER
    if not path.exists():
        return None
    m = read_json(path)
    name = m.get("file")
    need(isinstance(name, str), "鼠标集群绘制回执缺少文件")
    target = (work / name).resolve()
    need(target.is_relative_to(work / "mouse-draw") and m.get("job_id") == ready["job_id"]
         and m.get("input_sha256") == ready["pptx_sha256"] and saved(target)
         and m.get("file_sha256") == file_sha(target), "已绘制文件或订单发生变化；不能交付此副本")
    return {"state": "mouse-draw-completed", "job_id": ready["job_id"],
            "pptx": str(target), "slides": ready["slides"],
            "credits_at_delivery": ready.get("credits_at_delivery")}

def live_delivery(work: Path, install: Path | None = None, *,
                  player: Callable[[Path, Path, Path], bool] = run_player) -> dict:
    work = work.resolve()
    ready, source = binding(work)
    existing = publishable(work, ready)
    if existing is not None:
        return existing
    need(os.name == "nt" or player is not run_player,
         "鼠标集群绘制须在有桌面版 PowerPoint 的 Windows 电脑运行，暂不发 PPT")
    runner = locate_runner(install)
    with drawing_lock(work):
        existing = publishable(work, ready)
        if existing is not None:
            return existing
        attempt = work / "mouse-draw" / uuid.uuid4().hex
        attempt.mkdir(parents=True, exist_ok=False)
        target = attempt / "FigureFlow-鼠标集群绘制.pptx"
        need(player(runner, source, target) and saved(target),
             "鼠标集群绘制没有正常完成；保留同一订单和原组装件，暂不发 PPT")
        need(file_sha(source) == ready["pptx_sha256"],
             "原始组装件已变化，不能把当前输出当作同笔交付")
        marker = work / MARKER
        pending = work / (".mouse-draw-done-" + uuid.uuid4().hex + ".tmp")
        try:
            with pending.open("xb") as f:
                f.write(dumps({"job_id": ready["job_id"], "input_sha256": ready["pptx_sha256"],
                               "file": target.relative_to(work).as_posix(), "file_sha256": file_sha(target)}))
            pending.replace(marker)
        finally:
            pending.unlink(missing_ok=True)
        return publishable(work, ready)

def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("workspace", type=Path)
    cli.add_argument("--cell-su7-dir", type=Path)
    args = cli.parse_args()
    try:
        print(dumps(live_delivery(args.workspace, args.cell_su7_dir)).decode("utf-8"), end="")
    except (OSError, ValueError) as exc:
        cli.exit(1, f"未完成：{exc}\n")

if __name__ == "__main__":
    main()
