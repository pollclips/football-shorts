"""Run: thema van de week kiezen -> video maken -> payload voor Make klaarzetten.

ÉÉN video per dag, online om 00:00 (Brusselse tijd).
Thema volgens het ISO-weeknummer van de publicatiedag (rest bij deling door 3):
  1 = VOETBAL (quiz of verslag van een wereldclub) · 2 = IN THIS TOWN · 0 = DID YOU KNOW
De video voor dag D wordt de avond ervoor gemaakt (feiten vanaf 17:00, voetbal vanaf 23:00 zodat de
avondwedstrijden erin zitten) en ingepland voor D 00:00. GitHub start geplande runs soms uren te laat:
lukt het niet vóór middernacht, dan gaat de video zo snel mogelijk online (tot 17:00 op dag D).

Views: shorts/stats.py volgt de views op (RSS-feed). Mediaan < 200 -> alarm: de volgende video's worden
automatisch bijgestuurd (vormgeving, formaat, titels) en er komt een melding (GitHub-issue).

MODE=auto     (standaard) nieuwe video, wordt doorgestuurd naar Make
MODE=test     stuurt de voorbeeldvideo samples/test_short.mp4 (koppeltest met Make)
MODE=dry-run  maakt de video maar stuurt niets door (download onder de run, 'Artifacts')
MODE=preview  maakt de video, bewaart hem in previews/ in de repository en stuurt niets door
THEME=auto|football|town|dyk     (optioneel) thema forceren
FORMAT=auto|recap|preview|quiz   (optioneel, voetbal) formaat forceren
DAY=JJJJ-MM-DD  publicatiedag forceren (bij dry-run/preview, of samen met FORCE)
"""
import json
import os
import random
import shutil
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import broadcast, encode, facts, music, render, stats, theme, voice
from .data import COMPETITIONS, Api, table_rows, tier
from .story import (TZ, build_preview_story, build_quiz_story, build_story, build_table_story, candidates,
                    pick_preview)

ROOT = Path(__file__).resolve().parent.parent
VIDEOS = ROOT / "videos"
PREVIEWS = ROOT / "previews"
OUT = ROOT / "out"
HISTORY = ROOT / "history.json"
KEEP_DAYS = 14
KEEP_PREVIEWS = 6
TOP5 = ("PL", "PD", "BL1", "SA", "FL1")
NEW_SHOTS = {"preview", "form", "poll", "quiz_q", "quiz_reveal", "map", "fact", "dyk_hook"}
START_HOUR = {"football": 23, "town": 17, "dyk": 17}   # vanaf welk uur (de avond ervoor) de video gemaakt wordt
LATE_UNTIL = 17                                         # tot welk uur op dag D een gemiste video nog komt


def video_url(name):
    repo = os.environ.get("GITHUB_REPOSITORY", "OWNER/REPO")
    branch = os.environ.get("MEDIA_BRANCH", "media")
    return f"https://raw.githubusercontent.com/{repo}/{branch}/videos/{name}"


def publish_time(now_utc, pub_day):
    """Dag D om 00:00 Brusselse tijd; te dichtbij of al voorbij -> binnen 15 minuten."""
    target = datetime(pub_day.year, pub_day.month, pub_day.day, 0, 0, tzinfo=TZ)
    local = now_utc.astimezone(TZ)
    if target - local < timedelta(minutes=15):
        target = local + timedelta(minutes=15)
    return target.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_payload(name, meta, now, pub_day):
    OUT.mkdir(exist_ok=True)
    payload = {
        "video_url": video_url(name),
        "title": meta["title"],
        "description": meta["description"],
        "tags": ",".join(meta["tags"]),
        "privacy": "private",                 # verplicht bij ingepland publiceren
        "publish_at": publish_time(now, pub_day),
        "category_id": "17" if meta.get("theme", "football") == "football" else "27",   # Sports / Education
        "made_for_kids": False,
    }
    (OUT / "payload.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def cleanup(today):
    for p in VIDEOS.glob("*.mp4"):
        try:
            d = datetime.strptime(p.name[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        if (today - d).days > KEEP_DAYS:
            p.unlink()
            print("opgeruimd:", p.name)
    old = sorted(PREVIEWS.glob("*.mp4"), key=lambda p: p.stat().st_mtime)[:-KEEP_PREVIEWS] if PREVIEWS.exists() else []
    for p in old:
        p.unlink()


def skip(msg):
    print(msg)
    OUT.mkdir(exist_ok=True)
    (OUT / "skip").write_text("1")


def is_done(history, d):
    return any(h.get("pub") == d.isoformat() for h in history)


def choose_day(local, history, scheduled):
    """Voor welke publicatiedag moet er nu een video komen? Geeft een datum of None."""
    today, h = local.date(), local.hour
    if h < LATE_UNTIL and not is_done(history, today):
        return today                                      # te laat: zo snel mogelijk online
    tomorrow = today + timedelta(days=1)
    if h >= START_HOUR[facts.theme_for(tomorrow)] and not is_done(history, tomorrow):
        return tomorrow
    if scheduled:
        return None
    return tomorrow                                       # handmatig: de volgende video (dubbel-controle volgt)


def local_day(m):
    return datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00")).astimezone(TZ).date()


# ------------------------------------------------------------------ formaten
def make_recap(api, days, history, rng, recent_tpls, trial, min_tier=0.0):
    recent = set() if trial else {t for h in history[-4:] if h.get("kind", "recap") == "recap"
                                  for t in h.get("teams", [])}
    used_ids = {h["match"] for h in history[-24:] if h.get("match") and h.get("kind", "recap") == "recap"}
    weight = {days[0]: 1.0, days[1]: 0.7} if len(days) > 1 else {days[0]: 1.0}
    finished_by_day, fresh = {}, []
    for d in days:
        raw = api.matches(d.isoformat(), (d + timedelta(days=1)).isoformat())
        ms = [m for m in raw if local_day(m) == d]
        fin = [m for m in ms if m.get("status") == "FINISHED" and m["competition"]["code"] in COMPETITIONS]
        fr = [m for m in fin if m["id"] not in used_ids]
        st = {}
        for m in ms:
            st[m.get("status")] = st.get(m.get("status"), 0) + 1
        print(f"{d}: {len(ms)} wedstrijden {st}, {len(fin)} afgelopen, {len(fr)} nog niet gebruikt")
        finished_by_day[d] = fin
        fresh += [(d, m) for m in fr]

    codes = sorted({m["competition"]["code"] for _, m in fresh}, key=lambda c: -COMPETITIONS[c][2])[:6]
    tables = {}
    for code in codes:
        st = api.standings(code)
        ids = {m[s]["id"] for _, m in fresh if m["competition"]["code"] == code for s in ("homeTeam", "awayTeam")}
        tables[code] = {tid: table_rows(st, tid) for tid in ids}

    cands = []
    for d in days:
        for c in candidates([m for dd, m in fresh if dd == d], tables, recent):
            c["score"] *= weight[d]
            c["day"] = d
            cands.append(c)
    cands.sort(key=lambda c: c["score"], reverse=True)
    if min_tier:
        cands = [c for c in cands if tier(c["match"]["homeTeam" if c["focus"] == "home" else "awayTeam"]) >= min_tier
                 or (c["angle"] in ("big_game", "top_clash", "goal_fest", "result")
                     and max(tier(c["match"]["homeTeam"]), tier(c["match"]["awayTeam"])) >= min_tier)]
    if not cands:
        print("geen verslag met een wereldclub; reserveformaat")
        return None, None, None
    best = cands[0]
    day = best["day"]
    print("verslag:", day, best["angle"], best["match"]["homeTeam"]["name"], "-",
          best["match"]["awayTeam"]["name"], f"(score {best['score']:.2f})")
    focus_team = best["match"]["homeTeam" if best["focus"] == "home" else "awayTeam"]["id"]
    nxt = None
    if best["angle"] in ("perfect_run", "winless", "first_win"):
        start = max(day, days[0]) + timedelta(days=1)       # bij een oudere wedstrijd: pas vanaf de publicatiedag
        nxt = api.next_match(focus_team, start.isoformat(), (start + timedelta(days=21)).isoformat())
    story, meta = build_story(best, day, nxt, finished_by_day[day], rng, recent_tpls)
    meta["match"] = best["match"]["id"]
    meta["kind"] = "recap"
    return story, meta, day


def make_preview(api, today, now, rng, recent_tpls):
    raw = api.matches(today.isoformat(), (today + timedelta(days=1)).isoformat())
    ms = [m for m in raw if local_day(m) == today]
    pub = now.astimezone(TZ).replace(hour=13, minute=0, second=0, microsecond=0)
    after = max(now, pub.astimezone(timezone.utc)) + timedelta(minutes=30)
    m = pick_preview(ms, after)
    if m is None:
        print(f"{today}: {len(ms)} wedstrijden, geen grote wedstrijd met een topclub om voor te beschouwen")
        return None, None
    code = m["competition"]["code"]
    print("voorbeschouwing:", m["homeTeam"]["name"], "-", m["awayTeam"]["name"], code, m["utcDate"])
    table = table_rows(api.standings(code), m["homeTeam"]["id"])
    f0, f1 = (today - timedelta(days=45)).isoformat(), today.isoformat()
    form_h = api.form(m["homeTeam"]["id"], f0, f1)
    form_a = api.form(m["awayTeam"]["id"], f0, f1)
    print("vorm:", "".join(form_h), "".join(form_a))
    return build_preview_story(m, table, form_h, form_a, rng, recent_tpls)


def make_quiz(api, today, rng, recent_tpls):
    rows = {code: table_rows(api.standings(code)) for code in TOP5}
    story, meta = build_quiz_story({c: r for c, r in rows.items() if r}, today, rng, recent_tpls)
    if story:
        print("quiz:", meta["title"])
    return story, meta


def make_table(api, day, slot, rng):
    start = (day.toordinal() * 2 + (0 if slot == "13" else 1)) % len(TOP5)
    for k in range(len(TOP5)):
        code = TOP5[(start + k) % len(TOP5)]
        table = table_rows(api.standings(code))
        if len(table) >= 2:
            print(f"klassement-verhaal {code}")
            nxt = api.next_match(table[0]["id"], (day + timedelta(days=1)).isoformat(),
                                 (day + timedelta(days=21)).isoformat())
            story, meta = build_table_story(code, table, day, nxt, rng)
            meta["match"] = None
            meta["kind"] = "table"
            return story, meta
    return None, None


# ------------------------------------------------------------------ voetbal
def make_football(api, pub_day, now, history, rng, recent_tpls, trial, fmt):
    """Quiz of verslag (wereldclub). Geeft (story, meta)."""
    strict = fmt == "auto"
    if fmt == "auto":
        fmt = "quiz"
    order = {"preview": ["preview", "recap", "quiz", "table"],
             "recap": ["recap", "quiz", "table"],
             "quiz": ["quiz", "recap", "table"]}.get(fmt, ["quiz", "recap", "table"])
    gen_day = pub_day - timedelta(days=1)       # de avond ervoor gemaakt: verslag van die dag (en de dag ervoor)
    for f in order:
        story = meta = None
        if f == "preview":
            story, meta = make_preview(api, pub_day, now, rng, recent_tpls)
        elif f == "recap":
            first = order[0] == "recap"
            story, meta, _ = make_recap(api, [gen_day, gen_day - timedelta(days=1)], history, rng, recent_tpls, trial,
                                        min_tier=1.0 if strict and first else 0.0)
            if story is None and first:
                # Geen wedstrijden de laatste 2 dagen (midweek/winterstop): verslagen halen gemiddeld veel meer
                # views dan quizzen (stats.json), dus eerst een verslag van 2-3 dagen terug met een grote club.
                print("reserve: verslag van 2-3 dagen geleden")
                story, meta, _ = make_recap(api, [gen_day - timedelta(days=2), gen_day - timedelta(days=3)], history,
                                            rng, recent_tpls, trial, min_tier=0.75)
        elif f == "quiz":
            story, meta = make_quiz(api, pub_day, rng, recent_tpls)
        else:
            story, meta = make_table(api, pub_day, "23", rng)
        if story:
            meta["theme"] = "football"
            return story, meta
    return None, None


# ------------------------------------------------------------------ run
def main():
    mode = os.environ.get("MODE", "auto").strip() or "auto"
    fmt = os.environ.get("FORMAT", "auto").strip() or "auto"
    force_theme = (os.environ.get("THEME", "auto").strip() or "auto").lower()
    now = datetime.now(timezone.utc)
    if os.environ.get("FAKE_NOW"):
        now = datetime.fromisoformat(os.environ["FAKE_NOW"])
    local = now.astimezone(TZ)
    OUT.mkdir(exist_ok=True)
    VIDEOS.mkdir(exist_ok=True)
    trial = mode in ("dry-run", "preview")

    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    pub_day = choose_day(local, history, bool(os.environ.get("SCHEDULED")))
    if pub_day is None:
        return skip(f"Start om {local:%H:%M} Brusselse tijd: geen video open (alles al gemaakt); overslaan.")
    if os.environ.get("DAY", "").strip() and (trial or os.environ.get("FORCE")):
        pub_day = date.fromisoformat(os.environ["DAY"].strip())
    wk = pub_day.isocalendar()[1]
    th_name = force_theme if force_theme in facts.THEMES.values() else facts.theme_for(pub_day)
    print(f"Week {wk} – Thema: {facts.LABEL[th_name]} · publicatie {pub_day} 00:00 · formaat {fmt}")

    if mode == "test":
        name = f"{pub_day.isoformat()}-test.mp4"
        shutil.copy(ROOT / "samples" / "test_short.mp4", VIDEOS / name)
        (OUT / "video_name").write_text(name)
        meta = {"title": "Man City: 7 from 7 🔥 Can anyone stop them? #Shorts",
                "description": "Manchester City beat Ipswich 3–2 and are 6 points clear of Arsenal. "
                               "Who wins the title?\n\n#Shorts #PremierLeague #football #soccer #ManCity",
                "tags": ["football", "soccer", "Premier League", "Man City", "Ipswich", "shorts"]}
        write_payload(name, meta, now, pub_day)
        return

    if not trial and is_done(history, pub_day) and not os.environ.get("FORCE"):
        return skip(f"Voor {pub_day} is er al een video; stop (FORCE=1 om toch opnieuw te maken).")

    # --- views opvolgen en bijsturen
    st = stats.load()
    adv = stats.advice(history, st)
    print("bijsturing:", json.dumps({k: v for k, v in adv.items() if k != "reasons"}, ensure_ascii=False),
          "·", "; ".join(adv["reasons"]) or "geen alarm")
    recent_tpls = set() if trial else ({h.get("tpl") for h in history[-6:] if h.get("tpl")}
                                       | {h.get("tpl2") for h in history[-4:] if h.get("tpl2")})
    recent_tpls |= set(adv.get("avoid_tpl", []))

    rng = random.Random(f"{pub_day.isoformat()}-{th_name}")
    story = meta = None
    fact = None
    api = None
    if th_name in ("town", "dyk"):
        fact = facts.pick(th_name, [] if trial and os.environ.get("REUSE") else history)
        if fact is None:
            print(f"Feitenbank '{th_name}' is leeg: reserve = voetbal. (De geplande Claude-taak vult de bank aan.)")
            th_name = "football"
        else:
            story, meta = facts.build(th_name, fact)
            print(f"feit: {fact['id']} · {meta['title']}")
            left = len(facts.remaining(th_name, history)) - 1
            print(f"nog {left} ongebruikte '{th_name}'-feiten over")
    if th_name == "football":
        api = Api()
        if fmt == "auto" and adv.get("football_format") == "recap":
            fmt = "recap"
        story, meta = make_football(api, pub_day, now, history, rng, recent_tpls, trial, fmt)
    if story is None:
        return skip("Geen verhaal beschikbaar (geen feiten, geen wedstrijden, geen quiz); geen video.")

    # --- kleuren -> thema; 'look' wisselt de vormgeving (lettertype/achtergrond) volgens de bijsturing
    if th_name == "football":
        fc_text = api.team_colors(meta["focus_team"])
        oc_text = api.team_colors(meta["opp_team"])
        th = theme.build(theme.team_palette(fc_text, meta["focus_name"]),
                         theme.team_palette(oc_text, meta["opp_name"]), rng)
        print(f"kleuren: {meta['focus_name']}='{fc_text}' {meta['opp_name']}='{oc_text}' -> stijl {th['style']}")
    else:
        th = theme.build(facts.palette_cols(th_name, fact), [], rng)
    th["look"] = int(os.environ.get("LOOK", adv.get("look", 0)) or 0)
    meta["look"] = th["look"]

    style = (os.environ.get("STYLE", "") or "broadcast").strip()
    if any(sc["type"] in NEW_SHOTS for sc in story["scenes"]):
        style = "broadcast"
    R = broadcast if style == "broadcast" else render

    narrator = voice.Narrator()
    voice_wav = OUT / "voice.wav"
    voice.narrate(story, narrator, voice_wav, R.build_timeline)
    print("stem:", narrator.describe())

    name = f"{pub_day.isoformat()}-{th_name}.mp4"
    (OUT / "story.json").write_text(json.dumps({"story": story, "meta": meta, "theme": th},
                                               indent=2, ensure_ascii=False))
    music_wav, mix_wav, sfx_wav = OUT / "music.wav", OUT / "mix.wav", None
    key = f"{pub_day.isoformat()}-{th_name}"
    if R is broadcast:
        _, shots, dur, cuts, impacts = broadcast.plan(story, th)
        starts = [s.t0 for s in shots]
        used = music.make_music(key, dur, [0.0], music_wav)
        sfx_wav = music.sfx(key, dur, impacts, cuts, OUT / "sfx.wav")
    else:
        starts, dur = render.scene_starts(story)
        used = music.make_music(key, dur, starts, music_wav)
    music.mix(music_wav, voice_wav, mix_wav, with_voice=narrator.active, sfx_wav=sfx_wav)
    print(f"thema: {th_name} · formaat: {meta.get('kind')} · stijl {th['look']} · muziek: {used} · "
          f"duur {dur:.1f} s · shots {len(starts)}")

    if "--frames" in sys.argv:
        print(R.render(story, str(OUT / "preview"), mix_wav, th, frames_at=[s + 0.6 for s in starts] + [0.0, 1.2, 2.6]))
        return
    if mode == "dry-run":
        R.render(story, OUT / "latest.mp4", mix_wav, th)
        encode.fit(OUT / "latest.mp4")
        print("proefvideo (niet verstuurd):", OUT / "latest.mp4")
        return
    if mode == "preview":
        PREVIEWS.mkdir(exist_ok=True)
        target = PREVIEWS / f"{pub_day.isoformat()}-{th_name}-{meta.get('kind')}.mp4"
        R.render(story, target, mix_wav, th)
        encode.fit(target)
        shutil.copy(target, OUT / "latest.mp4")
        shutil.copy(OUT / "story.json", PREVIEWS / f"{pub_day.isoformat()}-{th_name}-story.json")
        cleanup(pub_day)
        print("preview:", target, f"{target.stat().st_size / 1e6:.1f} MB")
        return

    R.render(story, VIDEOS / name, mix_wav, th)
    encode.fit(VIDEOS / name)          # Make (gratis) weigert bestanden boven 5 MB
    shutil.copy(VIDEOS / name, OUT / "latest.mp4")
    print("video:", VIDEOS / name, f"{(VIDEOS / name).stat().st_size / 1e6:.1f} MB")
    (OUT / "video_name").write_text(name)

    history.append({"date": local.date().isoformat(), "pub": pub_day.isoformat(), "slot": "00", "theme": th_name,
                    "kind": meta.get("kind"), "angle": meta.get("angle"), "tpl": meta.get("tpl"),
                    "tpl2": meta.get("tpl2"), "teams": meta.get("teams", []), "match": meta.get("match"),
                    "fact": meta.get("fact"), "continent": meta.get("continent"), "topic": meta.get("topic"),
                    "look": th["look"], "title": meta["title"]})
    keep = [h for h in history[:-120] if h.get("fact")] + history[-120:]    # gebruikte feiten nooit vergeten
    HISTORY.write_text(json.dumps(keep, indent=2, ensure_ascii=False))
    stats.alarm_note(st, adv, history)
    cleanup(pub_day)
    write_payload(name, meta, now, pub_day)


if __name__ == "__main__":
    main()
