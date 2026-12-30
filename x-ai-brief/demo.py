#!/usr/bin/env python3
"""Exercise collection replay, de-duplication, extraction and rendering offline."""
import datetime as dt
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

from brief_web import CST, HERE, read, write


def main():
    root = Path(tempfile.mkdtemp(prefix="ai-brief-demo-"))
    env = dict(os.environ, AI_BRIEF_ARCHIVE=str(root), AI_BRIEF_X_LIST_ID="0")
    timestamp = dt.datetime(2025, 1, 2, 8, tzinfo=CST)
    end = int(timestamp.timestamp())
    example = {
        "id": "0", "text": "示範工具新增筆記匯出功能。", "author": "demo",
        "url": "https://x.com/demo/status/0", "likes": 5,
        "created_at_iso": (timestamp - dt.timedelta(hours=1)).isoformat(),
        "sources": ["list:Demo"],
    }
    group = {"count": 1, "error": None, "backend": "opencli"}
    searches = [dict(group, query=f"sample {i}", count=int(i == 0)) for i in range(10)]
    write(root / "x.json", {
        "collected_at": timestamp.isoformat(),
        "status": {"list": dict(group, id="0", name="Demo"), "searches": searches},
        "posts": [example, dict(example, sources=["search:sample 0"])],
        "in_window_posts": 2, "top_by_engagement": [example],
    })
    for route in ("search_by_date", "search"):
        params = f"created_at_i>{end-86400},created_at_i<{end+1}"
        if route == "search":
            params += ",points>30"
        write(root / f"hn-{route}-0-{timestamp:%Y%m%d}.json", {
            "params": params, "nbHits": 0, "page": 0, "nbPages": 0, "hits": [],
        })

    def execute(script, *arguments):
        return subprocess.check_output(
            [sys.executable, "-B", HERE / script, *arguments], env=env, text=True
        )

    summary = json.loads(execute(
        "prepare-brief-inputs.py", "--dry-run", "--replay-x", root / "x.json", "--replay-hn", root
    ))
    if summary["x_unique"] != 1 or summary["gaps"]:
        raise RuntimeError("Replay or de-duplication failed")
    run = Path(summary["run"])
    url = "https://example.org/demo-notes"
    page = """<h1>示範工具使用手冊</h1>
    <p>每次可以匯出一篇筆記，檔案格式為 Markdown，使用 UTF-8 編碼。</p>
    <p>這段內容只供測試解析、引用及報表產生流程。產品名稱、貼文、日期、網址與操作說明都是虛構的範例資料。
    正式使用時，請選擇實際產品的官方文件、檢查日期及原文，再依照明確記載的內容撰寫報告。</p>"""
    extract = runpy.run_path(str(HERE / "fetch-official.py"))["extract"]
    text, spans, _ = extract(page, url, "text/html")
    write(run / "W1.txt", text)
    write(run / "W1.json", spans)
    write(run / "official.json", [
        {"key": "W1", "status": 200, "url": url, "read_at": timestamp.isoformat(), "fixture": True}
    ])
    write(run / "draft.json", read(HERE / "draft.example.json"))
    result = execute("build-brief.py", "--run", run)
    stage = Path(result.splitlines()[0].removeprefix("DRY RUN "))
    if read(stage / "verification.json")["status"] != "passed":
        raise RuntimeError("Report verification failed")
    print("離線示範完成，請開啟以下檔案")
    print(stage / "daily-brief.html")
    print(stage / "daily-brief.md")


if __name__ == "__main__":
    main()
