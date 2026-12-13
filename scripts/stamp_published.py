#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
發布時間戳寫入器 —— 讓 latest.json 的 report.published_at 不會停在 null

用途：資料更新後常忘記填 published_at，導致公開頁頁尾顯示「尚未提供」。
本腳本在發布（提交 / 部署）階段補上時間戳，只做一件事：
    把 report.published_at 的 null 換成發布時間。

寫入規則（deterministic，可重複執行）：
    · 已有非 null 值      → 不動（不覆寫歷史發布時間）
    · generated_at 存在   → 用 generated_at 當發布時間
    · 否則                → 用現在時間（Asia/Taipei，+08:00）

只做字串替換，不重新序列化 JSON，確保其他欄位位元組完全不變。

用法：
    python3 scripts/stamp_published.py                 # 掃描 public/ 下所有 data/latest.json
    python3 scripts/stamp_published.py <file|dir> ...   # 指定檔案或目錄
    python3 scripts/stamp_published.py --check          # 只檢查，有 null 就 exit 1

退出碼：0 = 全部已具備；1 = --check 模式下發現 null（或找不到任何 latest.json）
"""
import datetime
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_GLOBS = ["public/**/data/latest.json"]

NULL_PAT = re.compile(r'("published_at"\s*:\s*)null')
GEN_PAT = re.compile(r'"generated_at"\s*:\s*"([^"]+)"')
TZ = datetime.timezone(datetime.timedelta(hours=8))


def now_taipei():
    return datetime.datetime.now(TZ).replace(microsecond=0).isoformat()


def collect(targets):
    if not targets:
        targets = DEFAULT_GLOBS
    files = []
    for t in targets:
        if os.path.isdir(t):
            files.extend(glob.glob(os.path.join(t, "**", "data", "latest.json"), recursive=True))
        elif any(ch in t for ch in "*?["):
            files.extend(glob.glob(os.path.join(ROOT, t), recursive=True))
        else:
            files.append(t if os.path.isabs(t) else os.path.join(ROOT, t))
    out, seen = [], set()
    for f in files:
        f = os.path.abspath(f)
        if f not in seen and os.path.isfile(f):
            seen.add(f)
            out.append(f)
    return sorted(out)


def stamp(path, check_only=False):
    """回傳 (狀態, 訊息)；狀態 ∈ stamped / ok / would_stamp / error"""
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()

    hits = NULL_PAT.findall(text)
    if not hits:
        # 確認 published_at 真的存在且非 null
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            return "error", f"JSON 解析失敗：{exc}"
        value = (data.get("report") or {}).get("published_at")
        return "ok", f"published_at 已存在（{value!r}）"

    if len(hits) > 1:
        return "error", f'發現 {len(hits)} 處 "published_at": null，位置不明確，拒絕自動改寫'

    m = GEN_PAT.search(text)
    stamp_value = m.group(1).strip() if m else now_taipei()

    if check_only:
        return "would_stamp", f"published_at 仍為 null（應寫入 {stamp_value}）"

    new_text = NULL_PAT.sub(lambda mm: mm.group(1) + '"%s"' % stamp_value, text, count=1)

    # 先驗證結果仍是合法 JSON，且 published_at 已非 null，才落盤
    try:
        data = json.loads(new_text)
    except json.JSONDecodeError as exc:
        return "error", f"改寫後 JSON 不合法，未寫入：{exc}"
    if (data.get("report") or {}).get("published_at") is None:
        return "error", "改寫後 published_at 仍為 null，未寫入"

    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new_text)
    return "stamped", f"published_at ← {stamp_value}"


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    check_only = "--check" in argv
    files = collect(args)

    if not files:
        print("找不到 data/latest.json（未指定路徑且 public/ 下沒有）")
        return 1

    bad = 0
    for path in files:
        rel = os.path.relpath(path, ROOT)
        status, msg = stamp(path, check_only)
        icon = {"stamped": "✔", "ok": "·", "would_stamp": "✗", "error": "✗"}[status]
        print(f"  {icon} {rel}  {msg}")
        if status in ("would_stamp", "error"):
            bad += 1

    if check_only and bad:
        print("\n發布時間戳檢查未通過：請執行 python3 scripts/stamp_published.py")
        return 1
    print(f"\n檢查 {len(files)} 檔，問題 {bad} 檔")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
