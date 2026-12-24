"""Monster Keepers promo: one extra Short per day (content/promo.json), online at publish_time Brussels time.

Videos live on the 'promo' branch. Runs from .github/workflows/promo-short.yml; days already sent are kept
in content/promo.json ('sent'), so a second run on the same day does nothing.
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


def main():
    cfg = json.loads(CFG.read_text())
    now = datetime.now(timezone.utc)
    today = now.astimezone(TZ).date().isoformat()
    item = next((i for i in cfg["items"] if i["day"] == today), None)
    if not item:
        print("Geen promo-video vandaag."); return
    if today in cfg["sent"]:
        print("Promo van vandaag is al verstuurd."); return
    # Make zet de video meteen openbaar (publish_at wordt niet gebruikt), dus pas versturen in het avondvenster.
    local = now.astimezone(TZ)
    if not (19 * 60 + 30 <= local.hour * 60 + local.minute) and not os.environ.get("FORCE"):
        print("Te vroeg: promo gaat pas 's avonds (vanaf 19:30 Brussel) de deur uit."); return
    hh, mm = map(int, cfg["publish_time"].split(":"))
    d = datetime.fromisoformat(today)
    target = datetime(d.year, d.month, d.day, hh, mm, tzinfo=TZ)
    if target - now.astimezone(TZ) < timedelta(minutes=15):
        target = now.astimezone(TZ) + timedelta(minutes=15)
    repo = os.environ.get("GITHUB_REPOSITORY", "pollclips/football-shorts")
    url = f"https://raw.githubusercontent.com/{repo}/promo/videos/{item['video']}"
    payload = {
        "video_url": url,
        "title": item["title"],
        "description": cfg["description"],
        "tags": ",".join(cfg["tags"]),
        "privacy": "private",
        "publish_at": target.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "category_id": "20",          # Gaming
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
    cfg["sent"].append(today)
    CFG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
