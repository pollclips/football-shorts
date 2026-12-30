"""Monster Keepers promo Shorts (content/promo.json).

Each run sends the next video from 'queue' to Make, which puts it online right away. Only one per evening:
it sends between 19:30 and 04:00 Brussels time (GitHub often starts scheduled runs hours late) and at
least 18 hours after the previous one. Sent videos move to 'sent_videos'.
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "content" / "promo.json"
TZ = ZoneInfo("Europe/Brussels")


def in_window(local):
    m = local.hour * 60 + local.minute
    return m >= 19 * 60 + 30 or m < 4 * 60


def main():
    cfg = json.loads(CFG.read_text())
    now = datetime.now(timezone.utc)
    local = now.astimezone(TZ)
    queue = cfg.get("queue", [])
    if not queue:
        print("Alle promo-video's zijn verstuurd."); return
    last = max((s["at"] for s in cfg["sent_videos"] if "at" in s), default=None)
    force = bool(os.environ.get("FORCE"))
    if last and now - datetime.fromisoformat(last) < timedelta(hours=18) and not force:
        print("Vandaag al een promo verstuurd."); return
    if not in_window(local) and not force:
        print("Buiten het avondvenster (19:30-04:00 Brussel)."); return
    item = queue[0]
    repo = os.environ.get("GITHUB_REPOSITORY", "pollclips/football-shorts")
    url = f"https://raw.githubusercontent.com/{repo}/promo/videos/{item['video']}"
    payload = {
        "video_url": url,
        "title": item["title"],
        "description": cfg["description"],
        "tags": ",".join(cfg["tags"]),
        "privacy": "public",
        "publish_at": "",
        "category_id": "20",
        "made_for_kids": False,
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    if os.environ.get("DRY"):
        return
    hook = os.environ.get("MAKE_WEBHOOK_URL", "").strip()
    if not hook:
        sys.exit("MAKE_WEBHOOK_URL ontbreekt.")
    for _ in range(12):
        if requests.head(url, timeout=20, allow_redirects=True).status_code == 200:
            break
        time.sleep(5)
    else:
        sys.exit(f"Video niet bereikbaar: {url}")
    r = requests.post(hook, json=payload, timeout=60)
    print("Make antwoordde:", r.status_code, r.text[:300])
    if r.status_code >= 300:
        sys.exit("Make heeft de aanvraag niet aanvaard.")
    cfg["queue"] = queue[1:]
    cfg["sent_videos"].append({"video": item["video"], "at": now.isoformat(timespec="seconds")})
    CFG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
