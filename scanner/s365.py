#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""365Scores al posto di FotMob (FotMob dal 1/12/2026 risponde 401 senza header firmato).

Versione "intermedia":
- l'archivio FotMob resta CONGELATO (data/fotmob/<lid>.json = stagione corrente fino al blocco,
  data/fotmob/frozen_cache.json.gz = stagioni passate e storici squadre salvati dalle Actions);
- le partite NUOVE arrivano da 365Scores e finiscono in data/s365/<lid>.json, con lo stesso formato
  di data/fotmob/<lid>.json, squadre e campionati riportati agli id FotMob tramite abbinamento per nome;
- le partite 365Scores hanno matchId = OFF + id 365Scores (così non si scontrano con gli id FotMob).

Uso:
  python scanner/s365.py update            # mappa campionati/squadre + scarica partite nuove (Actions)
  python scanner/s365.py report            # copertura dell'abbinamento
Solo libreria standard.
"""
import datetime, difflib, glob, gzip, json, os, re, sys, threading, time, unicodedata, urllib.request
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FM_DIR = os.path.join(ROOT, "data", "fotmob")
S_DIR = os.path.join(ROOT, "data", "s365")
MAP_F = os.path.join(S_DIR, "map.json")
ALIAS_F = os.path.join(ROOT, "scanner", "aliases_365.json")
FROZEN_F = os.path.join(FM_DIR, "frozen_cache.json.gz")
API = "https://webws.365scores.com/web"
Q = "appTypeId=5&langId=1&timezoneName=Europe/Rome&userCountryId=1"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
OFF = 1_000_000_000
ROME = ZoneInfo("Europe/Rome")
NREQ = [0]
_LOCK = threading.RLock()
EXCLUDE_RE = re.compile(
    r"\b(u-?1[5-9]|u-?2[0-3]|under ?\d\d|youth|primavera|reserve|reserves|women|woman|femenil|femenina|"
    r"feminine|f[ée]minine|frauen|damallsvenskan|wsl|nwsl|baller|futsal|beach|esports|amateur|"
    r"premier league 2|professional development|next pro|friendl\w*|cup|copa|coppa|coupe|pokal|ta[cç]a|"
    r"puchar|beker|kupa|cupa|kup|trophy|shield|super ?cup|supercopa|supercoppa|play-?offs?|international|reserva|reservas|u-?20|sub-?2\d|juvenil|pokalen|norgesmesterskapet)\b", re.I)

def log(*a): print(*a, flush=True)

def get(path, tries=4):
    err = None
    for i in range(tries):
        try:
            with _LOCK: NREQ[0] += 1
            req = urllib.request.Request(API + path, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=25) as r:
                d = json.load(r)
            time.sleep(0.12)
            return d
        except Exception as e:
            err = e; time.sleep(1.5 * (i + 1))
    raise err

def load_json(p, default):
    try:
        if p.endswith(".gz"):
            with gzip.open(p, "rt", encoding="utf-8") as f: return json.load(f)
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return default

def save_json(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, p)

# ------------------------------------------------------------------ nomi squadre
STOP = {"fc", "cf", "sc", "ac", "afc", "cd", "ud", "sd", "club", "calcio", "ssc", "as", "us", "ss", "fk", "sk", "if", "bk",
        "ff", "cs", "sv", "vfb", "vfl", "tsg", "ca", "ec", "se", "sa", "cr", "rc", "rcd", "aj", "ogc", "losc", "fbc", "asd",
        "ssd", "srl", "spa", "de", "del", "la", "le", "les", "the", "and", "y", "e", "do", "da", "dos", "das", "of", "al",
        "football", "futbol", "futebol", "voetbal", "calcio", "sporting club", "club de", "ik", "gif", "aik_", "fv", "kv",
        "kfc", "krc", "rsc", "nk", "hnk", "gnk", "fk", "pfc", "ofk", "mfk", "sfc", "tsv", "spvgg", "sg", "ssv", "bsc", "1",
        "cfc", "pfk", "ks", "mks", "gks", "wks", "lks", "csd", "cdp", "club atletico", "atletico_"}
YOUTH = {"reserve", "am", "amateure", "ii", "iii", "b", "next", "gen", "u21", "u23", "u19", "reserves", "reserve", "women", "w", "youth", "2", "jong", "academy", "fem", "femenino", "femenina"}
GENERIC = {"gimnastica", "austria", "union", "real", "sporting", "atletico", "athletic", "deportivo", "union", "racing", "dynamo", "dinamo", "inter", "olympique",
           "united", "city", "saint", "san", "santa", "sport", "sports", "universidad", "independiente", "nacional", "manchester",
           "newcastle", "west", "north", "south", "east", "new", "young", "royal", "red", "blue", "unirea", "petrolul", "rapid",
           "spartak", "lokomotiv", "torpedo", "slavia", "slovan", "zalgiris", "olimpia", "olympiakos", "panathinaikos", "al", "el",
           "maccabi", "hapoel", "beitar", "bnei", "estudiantes", "gimnasia", "defensores", "deportes", "club", "csd", "cd"}
SYN = {"utd": "united", "st": "saint", "sint": "saint", "sankt": "saint", "munchen": "munich", "muenchen": "munich",
       "koln": "cologne", "koeln": "cologne", "internazionale": "inter", "olympique": "olympique", "athletic": "athletic",
       "atl": "atletico", "dep": "deportivo", "depor": "deportivo", "wanderers": "wanderers", "hellas": "hellas",
       "zurich": "zurich", "praha": "prague", "beograd": "belgrade", "bucuresti": "bucharest", "kobenhavn": "copenhagen",
       "lisboa": "lisbon", "sporting cp": "sporting", "psg": "paris saint germain", "man": "manchester", "spurs": "tottenham",
       "wolves": "wolverhampton", "nottm": "nottingham", "brighton & hove albion": "brighton"}

def strip_acc(s):
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.replace("ø", "o").replace("Ø", "o").replace("ß", "ss").replace("æ", "ae").replace("ł", "l").replace("đ", "d").replace("ı", "i")

def tokens(name):
    s = strip_acc(name).lower().replace("&", " and ")
    if re.search(r"\s(2|ii|b|u-?\d\d)\s*$", s): s += " reserve"     # "Brann 2", "Sevilla B" = squadra riserve
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    toks = [SYN.get(t, t) for t in s.split()]
    toks = " ".join(toks).split()
    core = [t for t in toks if t not in STOP and not re.fullmatch(r"(18|19|20)\d\d|\d{1,2}", t)]
    return core or toks

def norm(name): return " ".join(tokens(name))

def name_score(a, b):
    """Somiglianza 0..1 tra due nomi squadra (dopo normalizzazione)."""
    ta, tb = tokens(a), tokens(b)
    na, nb = " ".join(ta), " ".join(tb)
    if not na or not nb: return 0.0
    if na == nb: return 1.0
    sa, sb = set(ta), set(tb)
    extra = (sa ^ sb)
    if sa <= sb or sb <= sa:
        if extra & YOUTH: return 0.3        # "Juventus" vs "Juventus Next Gen": NO
        return 0.93
    if na.replace(" ", "") == nb.replace(" ", ""): return 0.97
    if extra & YOUTH: pass
    else:
        sh, lo = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
        # sigla: "QPR" = Queens Park Rangers, "MK Dons" = Milton Keynes Dons
        full = [t for t in strip_acc(a if sh is ta else b).lower().replace("-", " ").split()]
        if len(sh) == 1 and len(sh[0]) >= 2 and sh[0] == "".join(t[0] for t in lo): return 0.9
        if len(sh) == 1 and len(sh[0]) >= 3 and sh[0] == "".join(t[0] for t in strip_acc(b if sh is ta else a).lower().replace("-", " ").split() if t.isalpha()): return 0.9
        # abbreviazioni: "West Brom" ~ "West Bromwich Albion", "Sheffield Wed" ~ "Sheffield Wednesday"
        need = 5 if len(sh) == 1 else 3
        if all(any(min(len(x), len(y)) >= need and (y.startswith(x) or x.startswith(y)) for y in lo) for x in sh): return 0.9
        if (len(ta[0]) >= 4 and ta[0] == tb[0] and ta[0] not in GENERIC and len(ta) > 1 and len(tb) > 1
                and difflib.SequenceMatcher(None, ta[-1], tb[-1]).ratio() >= 0.6): return 0.86
    r = difflib.SequenceMatcher(None, na, nb).ratio()
    if extra & YOUTH: r -= 0.4
    inter = len(sa & sb) / max(1, min(len(sa), len(sb)))
    return max(r, 0.6 + 0.3 * inter if inter >= 1 else r)

def best_team(name, teams, aliases=None, min_score=0.84):
    """teams: {fm_tid(str): nome}. Ritorna (tid, score) o (None, best)."""
    if aliases and name in aliases: return str(aliases[name]), 1.0
    sc = sorted(((name_score(name, n), t) for t, n in teams.items()), reverse=True)
    if not sc: return None, 0.0
    if sc[0][0] >= min_score and (len(sc) == 1 or sc[0][0] - sc[1][0] >= 0.04 or sc[0][0] == 1.0):
        return sc[0][1], sc[0][0]
    return None, sc[0][0]

# ------------------------------------------------------------------ archivio FotMob congelato + 365
class Store:
    def __init__(self, learn=False):
        self.learn = learn          # True solo in "update": impara nuovi abbinamenti campionato
        self.frozen = load_json(FROZEN_F, {})
        self.fm, self.s = {}, {}
        for f in glob.glob(os.path.join(FM_DIR, "*.json")):
            b = os.path.basename(f)[:-5]
            if b.isdigit(): self.fm[b] = load_json(f, {})
        for f in glob.glob(os.path.join(S_DIR, "*.json")):
            b = os.path.basename(f)[:-5]
            if b.isdigit(): self.s[b] = load_json(f, {})
        self.map = load_json(MAP_F, {"comps": {}, "teams": {}, "unmatched": {}})
        for k in ("comps", "teams", "unmatched", "votes"): self.map.setdefault(k, {})
        self.alias = load_json(ALIAS_F, {"comps": {}, "teams": {}})
        self._teams = {}

    # --- squadre di un campionato FotMob (stagione corrente congelata + nuove)
    def league_teams(self, lid):
        lid = str(lid)
        if lid in self._teams: return self._teams[lid]
        t = {}
        a = self.fm.get(lid) or {}
        for m in (a.get("matches") or {}).values():
            t[str(m["h"])] = m.get("hn"); t[str(m["a"])] = m.get("an")
        for r in a.get("xg") or []: t.setdefault(str(r["id"]), r.get("name"))
        cur = ((self.frozen.get("season") or {}).get(f"{lid}|cur") or {}).get("v") or {}
        for m in cur.get("matches") or []:
            t.setdefault(str(m[2]), m[3]); t.setdefault(str(m[4]), m[5])
        t = {k: v for k, v in t.items() if v}
        self._teams[lid] = t
        return t

    def league_ids(self):
        """Campionati nazionali dell'archivio (niente coppe, giovanili, femminili)."""
        if hasattr(self, "_lids"): return self._lids
        ids = set(self.fm)
        ids |= {k.split("|")[0] for k in (self.frozen.get("season") or {}) if k.endswith("|cur")}
        out = []
        for l in ids:
            m = self.league_meta(l) or {}
            if m.get("type") not in (None, "league") or (m.get("gender") or "male") != "male": continue
            if EXCLUDE_RE.search(m.get("name") or ""): continue
            out.append(l)
        self._lids = sorted(out)
        return self._lids

    def recent(self, lid, days=21):
        """True se il campionato ha partite negli ultimi `days` giorni (stagione in corso)."""
        r = self.current_rows(lid)
        if not r: return False
        last = datetime.datetime.strptime(r[-1][0][:10], "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
        return (datetime.datetime.now(datetime.timezone.utc) - last).days <= days

    def league_meta(self, lid):
        lid = str(lid)
        m = ((self.frozen.get("meta") or {}).get(lid) or {}).get("v")
        if m: return m
        a = self.fm.get(lid)
        if a: return {"id": int(lid), "type": "league", "name": a.get("name"), "country": a.get("country"), "gender": "male",
                      "latest": a.get("season"), "seasons": [a.get("season")]}
        return None

    # --- abbinamento squadre 365 -> FotMob dentro un campionato
    def team_for(self, lid, comp_team):
        lid = str(lid); cid = str(comp_team["id"])
        al = (self.alias.get("teams") or {})
        if cid in al: return str(al[cid])
        tm = self.map["teams"].setdefault(lid, {})
        if cid in tm: return tm[cid]["id"] if isinstance(tm[cid], dict) else tm[cid]
        tid, sc = best_team(comp_team.get("name") or "", self.league_teams(lid))
        if not tid and comp_team.get("shortName"):
            tid, sc = best_team(comp_team["shortName"], self.league_teams(lid))
        if tid:
            tm[cid] = {"id": tid, "n": comp_team.get("name"), "fm": self.league_teams(lid).get(tid), "s": round(sc, 2)}
            self.map["unmatched"].get(lid, {}).pop(cid, None)
        else:
            self.map["unmatched"].setdefault(lid, {})[cid] = {"name": comp_team.get("name"), "best": round(sc, 2)}
        return tid

    def guess_league(self, g):
        """Campionato FotMob in cui ENTRAMBE le squadre hanno un abbinamento sicuro."""
        h, a = g["homeCompetitor"], g["awayCompetitor"]
        best = []
        for lid in self.league_ids():
            T = self.league_teams(lid)
            if not T: continue
            th, sh = best_team(h.get("name") or "", T)
            if not th: continue
            ta, sa = best_team(a.get("name") or "", T)
            if ta and ta != th: best.append((sh + sa + (0.02 if lid in self.fm else 0) + (0.03 if self.recent(lid) else 0), lid))
        best.sort(reverse=True)
        return best[0][1] if best and (len(best) == 1 or best[0][0] - best[1][0] > 0.05) else None

    def comp_league(self, comp_id, g=None, comp=None):
        """365 competitionId -> lid FotMob (str) o None. Voti per partita, deciso con 2 voti concordi."""
        c = str(comp_id)
        al = self.alias.get("comps") or {}
        if c in al: return str(al[c]) if al[c] else None
        e = self.map["comps"].get(c)
        if e and e.get("lid"): return e["lid"]
        if g is None or not self.learn: return None
        if comp and (EXCLUDE_RE.search(comp.get("name") or "") or (comp.get("countryId") in (19,))): return None
        if (g["homeCompetitor"].get("gender") or 1) != 1: return None
        v = self.map["votes"].setdefault(c, {})
        gid = str(g["id"])
        if gid in v.get("_seen", []): return None
        lid = self.guess_league(g)
        v.setdefault("_seen", []).append(gid)
        if lid: v[lid] = v.get(lid, 0) + 1
        cnt = {k: n for k, n in v.items() if k != "_seen"}
        if cnt:
            top = max(cnt.items(), key=lambda x: x[1])
            others = sum(cnt.values()) - top[1]
            if top[1] >= 2 and top[1] >= 3 * others:
                self.map["comps"][c] = {"lid": top[0], "name": (comp or {}).get("name"), "votes": top[1]}
                self.map["votes"].pop(c, None)
                return top[0]
        return None

    def save_map(self):
        self.map["updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for c, v in self.map["votes"].items():
            if "_seen" in v: v["_seen"] = v["_seen"][-40:]
        save_json(MAP_F, self.map)

    # --- righe partita in formato scanner: [utc, mid, hid, hn, aid, an, hg, ag, lid]
    def current_rows(self, lid):
        lid = str(lid); rows, seen = [], set()
        for src in (self.fm.get(lid) or {}, self.s.get(lid) or {}):
            for mid, m in (src.get("matches") or {}).items():
                if m.get("hg") is None or m.get("ag") is None or not m.get("t"): continue
                utc = datetime.datetime.fromtimestamp(m["t"] / 1000, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                k = (utc[:10], str(m["h"]), str(m["a"]))
                if k in seen: continue
                seen.add(k)
                rows.append([utc, int(mid), int(m["h"]), m.get("hn"), int(m["a"]), m.get("an"), int(m["hg"]), int(m["ag"]), int(lid)])
        if not rows:   # campionato non in data/fotmob: stagione corrente dalla cache congelata
            cur = ((self.frozen.get("season") or {}).get(f"{lid}|cur") or {}).get("v") or {}
            rows = [list(m) for m in cur.get("matches") or []]
        rows.sort(key=lambda m: m[0])
        return rows

    def xg_table(self, lid):
        """{tid: [xg, xga, played]} della stagione corrente (FotMob congelato + partite 365 con xG)."""
        lid = str(lid)
        s = self.s.get(lid) or {}
        src = s.get("xg") if s.get("xg") else (self.fm.get(lid) or {}).get("xg")
        if src: return {str(r["id"]): [r["xg"], r["xga"], r["played"]] for r in src if r.get("played")}
        cur = ((self.frozen.get("season") or {}).get(f"{lid}|cur") or {}).get("v") or {}
        return cur.get("xg") or {}

    def season_label(self, lid):
        a = self.fm.get(str(lid)) or {}
        if a.get("season"): return a["season"]
        cur = ((self.frozen.get("season") or {}).get(f"{lid}|cur") or {}).get("v") or {}
        return cur.get("season")

    def match_xg(self, mid):
        mid = str(mid)
        v = ((self.frozen.get("mxg") or {}).get(mid) or {}).get("v")
        if v: return v
        if not hasattr(self, "_mx"):
            self._mx = {}
            for src in list(self.fm.values()) + list(self.s.values()):
                for k, m in (src.get("matches") or {}).items():
                    if m.get("xg"): self._mx[str(k)] = m["xg"]
        return self._mx.get(mid)

# ------------------------------------------------------------------ partite 365 in formato "FotMob-like"
def minute_of(g):
    st = str(g.get("shortStatusText") or "").upper()
    if st in ("HT", "HALFTIME"): return 45
    m = re.match(r"(\d+)", str(g.get("gameTimeDisplay") or ""))
    if m: return int(m.group(1))
    gt = g.get("gameTime")
    return int(gt) if isinstance(gt, (int, float)) and gt >= 0 else None

def utc_of(g):
    try: return datetime.datetime.fromisoformat(g["startTime"]).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception: return None

def score_of(g):
    try:
        h, a = g["homeCompetitor"].get("score"), g["awayCompetitor"].get("score")
        if h is None or a is None or h < 0 or a < 0: return None
        return int(h), int(a)
    except Exception: return None

def game_url(g, comp=None):
    h, a = g["homeCompetitor"], g["awayCompetitor"]
    cs = (comp or {}).get("nameForURL") or "match"
    return f"https://www.365scores.com/football/match/{cs}-{g['competitionId']}/{h.get('nameForURL')}-{a.get('nameForURL')}-{h['id']}-{a['id']}-{g['competitionId']}#id={g['id']}"

def match_url(mid, url=None):
    if url: return url
    mid = int(mid)
    if mid >= OFF: return f"https://www.365scores.com/football/match/x-x-x-x-x#id={mid - OFF}"
    return "https://www.365scores.com/football"

def fm_like(store, g, comp=None):
    """Partita 365 nel formato usato dallo scanner (come la lista /matches di FotMob)."""
    sg = g.get("statusGroup")
    sc = score_of(g)
    lid = store.comp_league(g["competitionId"], g, comp)
    hid = store.team_for(lid, g["homeCompetitor"]) if lid else None
    aid = store.team_for(lid, g["awayCompetitor"]) if lid else None
    meta = store.league_meta(lid) if lid else None
    mn = minute_of(g) if sg == 3 else None
    return {"id": OFF + int(g["id"]), "gid": int(g["id"]), "url": game_url(g, comp),
            "home": {"id": int(hid) if hid else None, "name": g["homeCompetitor"]["name"], "score": sc[0] if sc else None},
            "away": {"id": int(aid) if aid else None, "name": g["awayCompetitor"]["name"], "score": sc[1] if sc else None},
            "status": {"started": sg in (3, 4), "finished": sg == 4, "cancelled": sg in (5,) or "Postp" in str(g.get("statusText")) or "Cancel" in str(g.get("statusText")) or "Abandon" in str(g.get("statusText")),
                       "liveTime": {"short": ("HT" if str(g.get("shortStatusText")).upper() == "HT" else (f"{mn}'" if mn is not None else ""))},
                       "scoreStr": f"{sc[0]} - {sc[1]}" if sc else None, "utcTime": utc_of(g), "statusText": g.get("statusText")},
            "_league": {"ccode": (meta or {}).get("country") or "", "name": g.get("competitionDisplayName") or (comp or {}).get("name"),
                        "id": int(lid) if lid else None, "pid": int(lid) if lid else None, "c365": g["competitionId"],
                        "ko": is_knockout(g)}}

def current_games():
    """Tutte le partite di oggi (ora italiana; prima delle 4 anche ieri) con stato e minuto live."""
    now = datetime.datetime.now(ROME)
    days = [now] + ([now - datetime.timedelta(days=1)] if now.hour < 4 else [])
    games, comps, seen = [], {}, set()
    for d in days:
        gl, cl = day_games(d.strftime("%Y%m%d"))
        comps.update(cl)
        for g in gl:
            if g["id"] not in seen: seen.add(g["id"]); games.append(g)
    return games, comps

# fasi a eliminazione diretta (365 le mette nel nome: "Liga MX - Semi Finals", "MLS - 1st Round")
KO_RE = re.compile(r"\b(\d+(st|nd|rd|th) round|round of \d+|semi[- ]?finals?|quarter[- ]?finals?|finals?|play-?offs?|play-?outs?|knockout|repechage|qualification|qualifiers?)\b", re.I)
def is_knockout(g):
    return bool(KO_RE.search(str(g.get("competitionDisplayName") or "")))

def day_games(day):
    """day = YYYYMMDD (ora italiana)."""
    ds = f"{day[6:8]}/{day[4:6]}/{day[:4]}"
    d = get(f"/games/allscores/?{Q}&sports=1&startDate={ds}&endDate={ds}&onlyMajorGames=false&withTop=false")
    comps = {c["id"]: c for c in d.get("competitions") or []}
    return d.get("games") or [], comps

def game_detail(gid):
    return get(f"/game/?{Q}&gameId={int(gid)}").get("game") or {}

STAT_KEYS = {"Expected Goals": "expected_goals", "Ball Possession": "BallPossesion", "Possession": "BallPossesion",
             "Total Shots": "total_shots", "Shots On Target": "ShotsOnTarget", "Big Chances": "big_chance",
             "Big Chances Created": "big_chance", "Touches in Opp. Box": "touches_opp_box", "Touches In Opposition Box": "touches_opp_box",
             "Corners": "corners", "Red Cards": "red_cards"}

def game_stats(g, half=False):
    """Statistiche per squadra {chiave FotMob: [casa, ospite]}."""
    hid, aid = g["homeCompetitor"]["id"], g["awayCompetitor"]["id"]
    d = get(f"/game/stats/?{Q}&games={int(g['id'])}" + ("&filterId=6" if half else ""))
    out = {}
    for s in d.get("statistics") or []:
        k = STAT_KEYS.get(s.get("name"))
        if not k or s.get("competitorId") not in (hid, aid): continue
        v = str(s.get("value") or "").replace("%", "").strip()
        try: v = float(v)
        except Exception: continue
        if k != "expected_goals": v = int(round(v))
        out.setdefault(k, [None, None])[0 if s["competitorId"] == hid else 1] = v
    return {k: v for k, v in out.items() if None not in v}

def goals_of(G):
    """[[minuto, recupero, isHome]] dai gol; ok=True se tornano col punteggio."""
    hid = G["homeCompetitor"]["id"]
    sc = score_of(G)
    out = []
    for e in G.get("events") or []:
        et = e.get("eventType") or {}
        if et.get("name") != "Goal": continue
        disp = str(e.get("gameTimeDisplay") or "")
        m = re.match(r"(\d+)(?:\+(\d+))?", disp)
        mn, ot = (int(m.group(1)), int(m.group(2) or 0)) if m else (int(e.get("gameTime") or 0), int(e.get("addedTime") or 0))
        if mn > 120: continue
        out.append([mn, ot, 1 if e.get("competitorId") == hid else 0])
    ok = bool(sc) and sum(x[2] for x in out) == sc[0] and len(out) - sum(x[2] for x in out) == sc[1]
    return out, ok

def ht_score(G):
    for s in G.get("stages") or []:
        if s.get("shortName") == "HT" or s.get("name") == "Halftime":
            try: return int(s["homeCompetitorScore"]), int(s["awayCompetitorScore"])
            except Exception: return None
    return None

# ------------------------------------------------------------------ aggiornamento archivio 365
def update(days_back=4, days_fwd=4, max_new=600, budget_s=900):
    t0 = time.time()
    st = Store(learn=True)
    today = datetime.datetime.now(ROME).date()
    # 1) scopri e abbina i campionati con le partite dei giorni vicini
    seen_comp = {}
    for i in range(-days_back, days_fwd + 1):
        day = (today + datetime.timedelta(days=i)).strftime("%Y%m%d")
        try: games, comps = day_games(day)
        except Exception as e: log("allscores", day, e); continue
        for g in games:
            c = comps.get(g["competitionId"]) or {}
            lid = st.comp_league(g["competitionId"], g, c)
            if lid:
                seen_comp[g["competitionId"]] = lid
                st.team_for(lid, g["homeCompetitor"]); st.team_for(lid, g["awayCompetitor"])
    for c, e in st.map["comps"].items():
        if e.get("lid"): seen_comp.setdefault(int(c), e["lid"])
    log(f"campionati 365 abbinati: {len(st.map['comps'])} (visti ora {len(seen_comp)}) | richieste {NREQ[0]}")
    st.save_map()
    # 2) risultati recenti di ogni campionato abbinato -> data/s365/<lid>.json
    new = 0
    for cid, lid in sorted(seen_comp.items(), key=lambda x: x[1]):
        if time.time() - t0 > budget_s or new >= max_new: log("budget esaurito"); break
        fm = st.fm.get(lid) or {}
        cut = 0
        for m in (fm.get("matches") or {}).values(): cut = max(cut, m.get("t") or 0)
        cut = cut - 3 * 86400e3 if cut else (time.time() - 21 * 86400) * 1000
        doc = st.s.get(lid) or {"leagueId": int(lid), "name": fm.get("name") or (st.league_meta(lid) or {}).get("name"),
                                "country": fm.get("country") or (st.league_meta(lid) or {}).get("country"),
                                "season": st.season_label(lid), "source": "365scores", "matches": {}}
        frozen_keys = set()
        for m in (fm.get("matches") or {}).values():
            d = datetime.datetime.fromtimestamp(m["t"] / 1000, datetime.timezone.utc).strftime("%Y-%m-%d")
            frozen_keys.add((d, str(m["h"]), str(m["a"])))
        path = f"/games/results/?{Q}&competitions={cid}"
        pages = 0
        while path and pages < 4:
            try: d = get(path if path.startswith("/games") else path)
            except Exception as e: log("results", cid, e); break
            pages += 1
            gl = d.get("games") or []
            oldest = None
            for g in gl:
                try: tms = datetime.datetime.fromisoformat(g["startTime"]).timestamp() * 1000
                except Exception: continue
                oldest = tms if oldest is None else min(oldest, tms)
                if g.get("statusGroup") != 4 or tms < cut: continue
                key = str(OFF + int(g["id"]))
                existing = doc["matches"].get(key)
                if existing and existing.get("ok"): continue
                if existing:
                    attempts = int(existing.get("detailAttempts") or 0)
                    last_try = float(existing.get("detailTry") or 0)
                    if attempts >= 8 or time.time() - last_try < 30 * 60: continue
                    rec = existing
                else:
                    hid, aid = st.team_for(lid, g["homeCompetitor"]), st.team_for(lid, g["awayCompetitor"])
                    if not hid or not aid: continue
                    dkey = (datetime.datetime.fromtimestamp(tms / 1000, datetime.timezone.utc).strftime("%Y-%m-%d"), hid, aid)
                    if dkey in frozen_keys: continue
                    sc = score_of(g)
                    if not sc: continue
                    rec = {"t": int(tms), "h": hid, "a": aid, "hn": st.league_teams(lid).get(hid) or g["homeCompetitor"]["name"],
                           "an": st.league_teams(lid).get(aid) or g["awayCompetitor"]["name"], "hg": sc[0], "ag": sc[1],
                           "ok": False, "goals": [], "xg": None, "g365": int(g["id"])}
                rec["detailAttempts"] = int(rec.get("detailAttempts") or 0) + 1
                rec["detailTry"] = int(time.time())
                try:
                    G = game_detail(g["id"])
                    rec["goals"], rec["ok"] = goals_of(G)
                    ht = ht_score(G)
                    if ht: rec["ht"] = list(ht)
                    if G.get("hasStats"):
                        s = game_stats(G)
                        if s.get("expected_goals"): rec["xg"] = [round(x, 2) for x in s["expected_goals"]]
                except Exception as e: log("dettaglio", g["id"], e)
                if not existing: new += 1
                doc["matches"][key] = rec
            prev = (d.get("paging") or {}).get("previousPage")
            if not prev or oldest is None or oldest < cut: break
            path = prev.replace("/web", "", 1) if prev.startswith("/web") else prev
        if doc["matches"]:
            doc["xg"] = merged_xg(fm, doc)
            doc["updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            st.s[lid] = doc
            save_json(os.path.join(S_DIR, f"{lid}.json"), doc)
    st.save_map()
    log(f"partite nuove da 365: {new} | richieste {NREQ[0]} | {time.time() - t0:.0f}s")
    return st

def merged_xg(fm, doc):
    """Tabella xG FotMob congelata + xG delle partite 365 successive."""
    T = {str(r["id"]): dict(r) for r in fm.get("xg") or []}
    for m in doc["matches"].values():
        if not m.get("xg"): continue
        for tid, f, a in ((m["h"], m["xg"][0], m["xg"][1]), (m["a"], m["xg"][1], m["xg"][0])):
            r = T.setdefault(str(tid), {"id": str(tid), "name": m["hn"] if tid == m["h"] else m["an"], "played": 0, "xg": 0.0, "xga": 0.0})
            r["played"] += 1; r["xg"] += f; r["xga"] += a
    return sorted(T.values(), key=lambda r: -(r["xg"] / max(r["played"], 1)))

def report():
    st = Store()
    comps = st.map.get("comps") or {}
    T = sum(len(v) for v in st.map["teams"].values()); U = sum(len(v) for v in st.map["unmatched"].values())
    log(f"campionati 365 abbinati: {len(comps)} su {len(st.league_ids())} campionati FotMob in archivio")
    log(f"squadre abbinate: {T}, non abbinate: {U}")
    for lid, v in st.map["unmatched"].items():
        for cid, e in v.items(): log(f"  ? {lid} {(st.league_meta(lid) or {}).get('name')}: {e['name']} (migliore {e['best']})")
    nm = sum(len(d.get("matches") or {}) for d in st.s.values())
    ok = sum(1 for d in st.s.values() for m in (d.get("matches") or {}).values() if m.get("ok"))
    xg = sum(1 for d in st.s.values() for m in (d.get("matches") or {}).values() if m.get("xg"))
    log(f"partite nuove salvate: {nm} (minuti gol coerenti {ok}, con xG {xg})")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "update"
    if cmd == "update": update(); report()
    elif cmd == "report": report()
