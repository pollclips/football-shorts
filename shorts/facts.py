"""Weekthema's en de feitenvideo's ('In this town' en 'Did you know').

Thema volgens het ISO-weeknummer van de publicatiedag (rest bij deling door 3):
  rest 1 -> VOETBAL · rest 2 -> IN THIS TOWN · rest 0 -> DID YOU KNOW
(week 50 van 2026 = In this town, week 51 = Did you know, week 52 = voetbal).

De feiten staan in content/facts.json (nagekeken, met bronnen). Elk feit wordt maar één keer gebruikt.
'In this town' wisselt van continent: nooit twee keer na elkaar hetzelfde werelddeel.
"""
import json
from pathlib import Path

from .story import L, P

ROOT = Path(__file__).resolve().parent.parent
FACTS = ROOT / "content" / "facts.json"
THEMES = {1: "football", 2: "town", 0: "dyk"}
LABEL = {"football": "VOETBAL", "town": "IN THIS TOWN", "dyk": "DID YOU KNOW"}

# kleur per werelddeel / onderwerp (bepaalt het palet van de video)
CONTINENT_COL = {"Europe": (0, 87, 184), "North America": (214, 32, 39), "South America": (0, 150, 70),
                 "Asia": (245, 130, 32), "Africa": (230, 170, 0), "Oceania": (0, 170, 170),
                 "Antarctica": (108, 171, 221)}
TOPIC_COL = {"animals": (0, 150, 70), "space": (110, 60, 200), "food": (240, 160, 0), "tech": (0, 170, 220),
             "history": (190, 40, 60), "nature": (40, 170, 90), "body": (230, 60, 120), "science": (0, 120, 220)}


# Sinds 12/12/2026 op vraag van de eigenaar: enkel voetbal (town/dyk haalden nul views).
# Op False zetten brengt de weekrotatie terug; THEME=town/dyk werkt nog handmatig.
FOOTBALL_ONLY = True


def theme_for(day):
    if FOOTBALL_ONLY:
        return "football"
    return THEMES[day.isocalendar()[1] % 3]


def load():
    return json.loads(FACTS.read_text())


def used_ids(history):
    return {h.get("fact") for h in history if h.get("fact")}


def remaining(theme, history):
    bank = load().get(theme, [])
    used = used_ids(history)
    return [f for f in bank if f["id"] not in used]


def pick(theme, history):
    avail = remaining(theme, history)
    if not avail:
        return None
    last = next((h for h in reversed(history) if h.get("theme") == theme), None)
    if theme == "town" and last:
        other = [f for f in avail if f.get("continent") != last.get("continent")]
        avail = other or avail
    if theme == "dyk" and last:
        other = [f for f in avail if f.get("topic") != last.get("topic")]
        avail = other or avail
    return avail[0]


def _say(text):
    """Tekst -> één 'zin' (lijst tokens) voor de stille vertelling (bepaalt het tempo van de woorden)."""
    return L(text)


def build(theme, fact):
    """Geeft (story, meta) voor een feitenvideo."""
    sc = fact["scenes"]
    scenes = []
    if theme == "town":
        scenes.append({"type": "map", "zoom": True, "lat": fact["lat"], "lon": fact["lon"], "place": fact["place"],
                       "country": fact["country"], "badge": "IN THIS TOWN...", "say": [_say(fact["hook"])],
                       "min_dur": 3.8, "captions": False})
        scenes.append({"type": "map", "zoom": False, "lat": fact["lat"], "lon": fact["lon"], "place": fact["place"],
                       "country": fact["country"], "span": 9.0, "say": [_say(sc[0]["text"])], "min_dur": 3.0,
                       "captions": False})
        rest = sc[1:]
        follow = "Follow for daily facts"
    else:
        scenes.append({"type": "dyk_hook", "emoji": sc[0]["emoji"], "badge": "DID YOU KNOW?",
                       "say": [_say(fact["hook"])], "min_dur": 2.8, "captions": False})
        rest = sc
        follow = "Follow for daily facts"
    for s in rest:
        scenes.append({"type": "fact", "emoji": s.get("emoji"), "say": [_say(s["text"])], "captions": False})
    scenes.append({"type": "cta", "say": [_say(fact["cta"])], "follow": follow, "chip1": "COMMENT BELOW",
                   "captions": False})
    tags = [h.lstrip("#") for h in fact.get("hashtags", [])]
    extra = [fact.get("place"), fact.get("country"), fact.get("topic")]
    tags = [t for t in dict.fromkeys(tags + [e for e in extra if e]) if t and t.lower() != "shorts"] + ["shorts"]
    desc = fact["description"].strip() + "\n\n" + " ".join(fact.get("hashtags", []))
    meta = {"title": fact["title"], "description": desc, "tags": tags, "kind": theme, "theme": theme,
            "angle": fact["id"], "fact": fact["id"], "continent": fact.get("continent"), "topic": fact.get("topic"),
            "teams": [], "match": None, "tpl": f"{theme}-{fact['id']}", "tpl2": None,
            "sources": fact.get("sources", [])}
    return {"scenes": scenes}, meta


def palette_cols(theme, fact):
    if theme == "town":
        return [CONTINENT_COL.get(fact.get("continent"), (0, 87, 184))]
    return [TOPIC_COL.get(fact.get("topic"), (0, 120, 220))]
