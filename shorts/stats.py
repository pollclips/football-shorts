"""Views van het kanaal opvolgen en automatisch bijsturen.

- Haalt de publieke RSS-feed van het kanaal op (laatste 15 video's, met aantal views). Geen API-sleutel nodig.
- Bewaart alles in stats.json (per video: titel, publicatiedatum, views, thema/formaat/stijl uit history.json).
- ALARM: mediaan van de views van de 5 recentste video's die minstens 48 uur online staan < 200.
- Bij alarm stuurt advice() de volgende video's bij (andere vormgeving, beste formaat/titeltype, geen
  titelpatronen die slecht scoorden) en wordt er (max. 1 keer per 3 dagen) een melding klaargezet
  (out/alarm.md) die de workflow als GitHub-issue opent. De geplande Claude-taak leest stats.json
  ook en grijpt dieper in (nieuwe feiten, aanpassingen aan de code).

python -m shorts.stats          -> bijwerken (max. 1 keer per 6 uur, FORCE_STATS=1 om toch)
python -m shorts.stats report   -> overzicht afdrukken
"""
import json
import os
import statistics
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
STATS = ROOT / "stats.json"
HISTORY = ROOT / "history.json"
OUT = ROOT / "out"
CHANNEL_ID = os.environ.get("YT_CHANNEL_ID", "UCptmhgGXCyANG0hE-hi-ruw")
FEED = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"
TARGET = 200            # doel: minstens 200 views per video
MIN_AGE_H = 48          # pas beoordelen na 2 dagen
WINDOW = 5              # mediaan over de 5 recentste beoordeelbare video's
COOLDOWN_D = 3          # max. 1 nieuwe ingreep/melding per 3 dagen
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
      "media": "http://search.yahoo.com/mrss/"}


def now_utc():
    if os.environ.get("FAKE_NOW"):
        return datetime.fromisoformat(os.environ["FAKE_NOW"]).astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def load():
    if STATS.exists():
        try:
            return json.loads(STATS.read_text())
        except ValueError:
            pass
    return {"videos": {}, "alarm": {"active": False}, "fixes": []}


def save(st):
    STATS.write_text(json.dumps(st, indent=1, ensure_ascii=False))


def norm(t):
    return " ".join((t or "").replace("#Shorts", "").replace("#shorts", "").split()).strip().lower()


def fetch_feed(text=None):
    if text is None:
        r = requests.get(FEED, timeout=25, headers={"User-Agent": "Mozilla/5.0 football-shorts-stats"})
        r.raise_for_status()
        text = r.text
    root = ET.fromstring(text)
    out = []
    for e in root.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", default="", namespaces=NS)
        st = e.find("media:group/media:community/media:statistics", NS)
        out.append({"id": vid, "title": e.findtext("a:title", default="", namespaces=NS),
                    "published": e.findtext("a:published", default="", namespaces=NS),
                    "views": int(st.get("views", "0")) if st is not None else None})
    return out


def link_history(st, history):
    """Koppelt video's aan history.json (thema, formaat, titeltype, vormgeving) via de titel."""
    by_title = {}
    for h in history:
        by_title.setdefault(norm(h.get("title")), h)
    for v in st["videos"].values():
        h = by_title.get(norm(v.get("title")))
        if h:
            for k in ("theme", "kind", "tpl", "tpl2", "look", "fact", "pub", "slot"):
                if h.get(k) is not None:
                    v[k] = h[k]
            v.setdefault("theme", "football")


def evaluate(st, now=None):
    now = now or now_utc()
    rows = []
    for vid, v in st["videos"].items():
        try:
            pub = datetime.fromisoformat(v["published"])
        except (KeyError, ValueError):
            continue
        age_h = (now - pub).total_seconds() / 3600
        if MIN_AGE_H <= age_h <= 24 * 21 and v.get("views") is not None:
            rows.append((pub, vid, v["views"]))
    rows.sort(reverse=True)
    recent = rows[:WINDOW]
    med = statistics.median([r[2] for r in recent]) if recent else None
    active = bool(recent) and len(recent) >= 3 and med < TARGET
    return {"active": active, "median": med, "n": len(recent), "target": TARGET,
            "checked": now.isoformat(timespec="minutes"),
            "videos": [{"id": r[1], "views": r[2], "title": st["videos"][r[1]].get("title")} for r in recent]}


def update(force=False, feed_text=None):
    st = load()
    now = now_utc()
    last = st.get("updated")
    if last and not force and not os.environ.get("FORCE_STATS"):
        if now - datetime.fromisoformat(last) < timedelta(hours=6):
            print(f"stats: laatst bijgewerkt {last}; overslaan")
            return st
    try:
        entries = fetch_feed(feed_text)
    except Exception as e:  # views zijn handig, maar nooit een reden om geen video te maken
        print("stats: feed niet bereikbaar:", type(e).__name__, e)
        return st
    for e in entries:
        if not e["id"]:
            continue
        v = st["videos"].setdefault(e["id"], {"first_seen": now.isoformat(timespec="minutes")})
        v.update(title=e["title"], published=e["published"], views=e["views"])
        hist = v.setdefault("track", [])
        if not hist or hist[-1][1] != e["views"]:
            hist.append([now.isoformat(timespec="minutes"), e["views"]])
            del hist[:-12]
    # oude video's (> 60 dagen) opruimen
    cutoff = now - timedelta(days=60)
    for vid in [k for k, v in st["videos"].items() if v.get("published") and
                datetime.fromisoformat(v["published"]) < cutoff]:
        del st["videos"][vid]
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    link_history(st, history)
    prev = st.get("alarm", {})
    new = evaluate(st, now)
    if new["active"]:
        new["since"] = prev.get("since") if prev.get("active") and prev.get("since") else now.isoformat(timespec="minutes")
    st["alarm"] = new
    st["updated"] = now.isoformat(timespec="minutes")
    save(st)
    a = st["alarm"]
    print(f"stats: {len(entries)} video's in feed · mediaan {a['median']} over {a['n']} video's (doel {TARGET})"
          f" · alarm {'JA' if a['active'] else 'nee'}")
    return st


# ------------------------------------------------------------------ bijsturen
def _mean_by(videos, key):
    groups = {}
    for v in videos:
        if v.get(key) is None or v.get("views") is None:
            continue
        groups.setdefault(v[key], []).append(v["views"])
    return {k: (statistics.mean(vs), len(vs)) for k, vs in groups.items()}


def advice(history, st=None):
    """Wat moet de volgende video anders doen? Geeft een dict met keuzes en de reden."""
    st = st or load()
    now = now_utc()
    vids = [v for v in st.get("videos", {}).values()
            if v.get("published") and (now - datetime.fromisoformat(v["published"])).total_seconds() > MIN_AGE_H * 3600]
    alarm = st.get("alarm", {}).get("active", False)
    recent_looks = [h.get("look", 0) for h in history[-3:]]          # oude video's = stijl 0
    looks = _mean_by(vids, "look")
    adv = {"alarm": alarm, "reasons": []}
    # vormgeving: bij alarm een stijl die de laatste 3 video's niet gebruikten (de beste daarvan)
    cands = [k for k in range(4) if k not in recent_looks] or list(range(4))
    if alarm:
        cands.sort(key=lambda k: -(looks.get(k, (TARGET * 1.5, 0))[0]))
        adv["look"] = cands[0]
        adv["reasons"].append(f"andere vormgeving (stijl {cands[0]}) dan de laatste video's")
    else:
        day = now.toordinal()
        adv["look"] = cands[day % len(cands)]
    # voetbalformaat: quiz of verslag, volgens de gemiddelde views (met voorkennis: quiz deed het beter)
    kinds = _mean_by(vids, "kind")
    q, qn = kinds.get("quiz", (400, 0))
    r, rn = kinds.get("recap", (200, 0))
    measured = qn >= 3 and rn >= 3          # genoeg eigen cijfers: die winnen van de voorkennis
    if measured:
        adv["football_format"] = "quiz" if q >= r else "recap"
    else:
        adv["football_format"] = "quiz" if (q >= r or alarm) else "recap"
    if alarm:
        if measured:
            adv["reasons"].append(f"voetbal: {adv['football_format']} (gemeten gemiddelde: quiz {q:.0f}, "
                                  f"verslag {r:.0f} views)")
        else:
            adv["reasons"].append("voetbal: quiz (scoorde historisch het best)")
    # titelpatronen met slechte cijfers vermijden (min. 2 video's, gemiddeld < 100 views)
    tpls = _mean_by(vids, "tpl2")
    adv["avoid_tpl"] = sorted(k for k, (m, n) in tpls.items() if n >= 2 and m < 100)
    if alarm:
        adv["avoid_tpl"] = sorted(set(adv["avoid_tpl"]) | {h.get("tpl2") for h in history[-6:] if h.get("tpl2")})
        adv["reasons"].append("titels: geen patronen van de laatste 6 video's of met < 100 views")
    return adv


def alarm_note(st, adv, history):
    """Zet out/alarm.md klaar (de workflow opent er een GitHub-issue mee), max. 1 keer per COOLDOWN_D dagen."""
    a = st.get("alarm", {})
    if not a.get("active"):
        return None
    now = now_utc()
    fixes = st.setdefault("fixes", [])
    if fixes and now - datetime.fromisoformat(fixes[-1]["date"]) < timedelta(days=COOLDOWN_D):
        return None
    fixes.append({"date": now.isoformat(timespec="minutes"), "median": a.get("median"), "actions": adv["reasons"]})
    del fixes[:-30]
    save(st)
    lines = [f"De mediaan van de laatste {a['n']} video's (≥ 2 dagen online) is **{a['median']:.0f} views** "
             f"(doel: {TARGET}).", "", "| video | views |", "|---|---|"]
    for v in a.get("videos", []):
        lines.append(f"| [{v.get('title')}](https://youtube.com/shorts/{v['id']}) | {v['views']} |")
    lines += ["", "**Automatisch aangepast voor de volgende video's:**"] + [f"- {r}" for r in adv["reasons"]]
    lines += ["", "De geplande Claude-controle bekijkt dit ook en kan verder ingrijpen (nieuwe feiten, "
              "andere aanpak). Niets te doen voor jou; sluit dit issue gerust."]
    OUT.mkdir(exist_ok=True)
    (OUT / "alarm.md").write_text("\n".join(lines))
    (OUT / "alarm_title").write_text(f"Views onder {TARGET} (mediaan {a['median']:.0f}) – automatisch bijgestuurd")
    return OUT / "alarm.md"


def report():
    st = load()
    a = st.get("alarm", {})
    print(f"bijgewerkt: {st.get('updated')} · alarm: {a.get('active')} · mediaan {a.get('median')} ({a.get('n')} video's)")
    vids = sorted(st.get("videos", {}).items(), key=lambda kv: kv[1].get("published", ""), reverse=True)
    for vid, v in vids[:20]:
        print(f"{v.get('published', '')[:16]}  {v.get('views'):>6}  {v.get('theme', '?'):8} {v.get('kind', '?'):6} "
              f"look={v.get('look', '?')}  {v.get('title')}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "report":
        report()
    else:
        update()
