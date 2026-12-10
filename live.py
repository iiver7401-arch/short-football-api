#!/usr/bin/env python3
# Short Football Collector - Produit 1 - Version API
# Basé sur le live.py de Jordan, + écriture de data/live_state.json pour l'API
import requests, json, gzip, zlib, time, os, sys, shutil, csv
from datetime import datetime, timezone
from pathlib import Path

# --- REF MAX - calcule sur 16597 lignes ---
try:
    REF_MAX_DATA = json.loads(Path("ref_max.json").read_text(encoding="utf-8"))
except:
    try:
        REF_MAX_DATA = json.loads(Path(__file__).parent.joinpath("ref_max.json").read_text(encoding="utf-8"))
    except:
        REF_MAX_DATA = {}

def get_ref_max(match_type):
    if not match_type:
        return None
    d = REF_MAX_DATA.get(match_type.strip())
    if not d:
        return None
    return d.get("ref_max_10m00")

MIGRATION_DOMAINS = ["1xbet.cm","1xbet.ci","1xbet.sn","1xbet.cd","1x-bet.cm"]
GAME_URL_TMPL = "https://{dom}/service-api/LiveFeed/GetGameZip?id={gid}&lng=fr&cfview=0&isSubGames=true&GroupEvents=true&countevents=1000&grMode=4"
FAIL_STREAK_LIMIT = 15
current_domain_idx = 0
fail_streak = 0

def fetch_by_id_persistent(session, gid, headers_base):
    for dom in MIGRATION_DOMAINS:
        try:
            url = GAME_URL_TMPL.format(dom=dom, gid=gid)
            h = headers_base.copy()
            h["Referer"] = f"https://{dom}/fr/live/"
            h["Origin"] = f"https://{dom}"
            r = session.get(url, headers=h, timeout=6)
            if r.status_code!=200: continue
            v = r.json().get("Value")
            if not v: continue
            sc = v.get("SC",{}) or {}
            sec = int(sc.get("TS",0) or 0)
            if sec > 620: continue
            s1 = int(sc.get("FS",{}).get("S1",0) or 0)
            s2 = int(sc.get("FS",{}).get("S2",0) or 0)
            return {"id": str(v.get("I", gid)), "type": (v.get("LE","") or "").strip(), "team1": v.get("O1",""), "team2": v.get("O2",""), "sec": sec, "score1": s1, "score2": s2, "total": s1+s2, "c1": None, "cX": None, "c2": None}
        except: continue
    return None

DOMAIN = "1xbet.cm"
BASE = f"https://{DOMAIN}"
HEADERS = {"User-Agent": "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 Chrome/122.0.0.0 Mobile Safari/537.36","Accept": "application/json","Accept-Language": "fr-FR,fr;q=0.9","Accept-Encoding": "gzip, deflate","Referer": f"{BASE}/fr/live/","Origin": BASE}
URL = f"{BASE}/service-api/LiveFeed/Get1x2_Zip?sports=1&count=1000&lng=fr&mode=4&getEmpty=true"
POLL_INTERVAL = float(os.environ.get("POLL_INTERVAL", "1.0"))
TARGET_130, TARGET_300, TARGET_600 = 130, 300, 600
MISSING_LIMIT = 180
TYPE_KEYWORDS = [k.strip().lower() for k in os.environ.get("TYPE_KEYWORDS", "short,subsoccer").split(",") if k.strip()]
DEBUG = os.environ.get("DEBUG", "0") == "1"
SAVE_PATH = Path(os.environ.get("SAVE_PATH", "/tmp/api_data/short_football_api.csv")).expanduser()
SAVE_PATH.parent.mkdir(parents=True, exist_ok=True)
STATE_PATH = Path(os.environ.get("LIVE_STATE_PATH", "/tmp/api_data/live_state.json"))
STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
IS_TTY = sys.stdout.isatty()
TRACKED, SAVED = {}, []
# --- Matchs finis gardés 10 min dans l'API ---
# Sinon l'alerte finale disparaît 1 seconde après la fin du match.
FINISHED = {}  # match_id -> dict complet (avec finished_at)
FINISHED_KEEP_SEC = 600  # 10 minutes

def now_str(): return datetime.now(timezone.utc).strftime("%H:%M:%S")
def fmt_mmss(sec): return f"{int(sec)//60:02d}:{int(sec)%60:02d}"
def decode(r):
    try: return r.json()
    except:
        try: return json.loads(gzip.decompress(r.content).decode())
        except:
            try: return json.loads(zlib.decompress(r.content, 16+zlib.MAX_WBITS).decode())
            except: return {}
def parse_score(sc):
    try: s1 = int(sc.get("FS",{}).get("S1",0) or 0)
    except: s1=0
    try: s2 = int(sc.get("FS",{}).get("S2",0) or 0)
    except: s2=0
    return s1,s2
def extract_odds(ev):
    c1=cX=c2=None
    for m in ev.get("E",[]) or []:
        if not isinstance(m,dict): continue
        sub=m.get("C")
        if isinstance(sub,list):
            for c in sub:
                if not isinstance(c,dict): continue
                t,v=c.get("T"),c.get("C")
                if t==1: c1=v
                elif t==2: cX=v
                elif t==3: c2=v
        else:
            t,v=m.get("T"),m.get("C")
            if t==1 and isinstance(v,(float,int)): c1=v
            elif t==2 and isinstance(v,(float,int)): cX=v
            elif t==3 and isinstance(v,(float,int)): c2=v
        if c1 and cX and c2: break
    return c1,cX,c2
def fetch_live_matches(session):
    global DOMAIN,BASE,URL,current_domain_idx,fail_streak
    r = session.get(URL, headers=HEADERS, timeout=8)
    data = decode(r)
    raw_events = data.get("Value",[]) or []
    if not raw_events:
        fail_streak+=1
        if fail_streak>=FAIL_STREAK_LIMIT:
            current_domain_idx=(current_domain_idx+1)%len(MIGRATION_DOMAINS)
            DOMAIN=MIGRATION_DOMAINS[current_domain_idx]
            BASE=f"https://{DOMAIN}"
            URL=f"{BASE}/service-api/LiveFeed/Get1x2_Zip?sports=1&count=1000&lng=fr&mode=4&getEmpty=true"
            HEADERS["Referer"]=f"{BASE}/fr/live/"; HEADERS["Origin"]=BASE
            fail_streak=0
    else: fail_streak=0
    matches=[]
    for ev in raw_events:
        sc=ev.get("SC",{}) or {}
        sec=int(sc.get("TS",0) or 0)
        team1,team2=ev.get("O1",""),ev.get("O2","")
        type_exact=(ev.get("LE","") or "").strip()
        if not any(kw in type_exact.lower() for kw in TYPE_KEYWORDS): continue
        c1,cX,c2=extract_odds(ev)
        if not (c1 and cX and c2): continue
        s1,s2=parse_score(sc)
        ev_id=ev.get("I", f"{type_exact}_{team1}_{team2}")
        matches.append({"id":str(ev_id),"type":type_exact,"team1":team1,"team2":team2,"sec":sec,"score1":s1,"score2":s2,"total":s1+s2,"c1":c1,"cX":cX,"c2":c2})
    for mid in list(TRACKED.keys()):
        if mid not in [m["id"] for m in matches]:
            rescued=fetch_by_id_persistent(session,mid,HEADERS)
            if rescued:
                matches.append(rescued)
                TRACKED[mid]["missing"]=0
    return matches,len(raw_events)
def load_existing_csv():
    if not SAVE_PATH.exists(): return
    try:
        with open(SAVE_PATH,"r",encoding="utf-8") as f:
            for row in csv.DictReader(f):
                SAVED.append({"date":row.get("date_utc",""),"type_short":row.get("type",""),"match_str":row.get("match",""),"t130":row.get("total_2m10") or None,"t300":row.get("total_5m00") or None,"last_score_str":row.get("score",""),"last_sec":600,"last_total":0,"missing":999})
    except: pass
def flush_to_csv():
    tmp=SAVE_PATH.with_suffix(SAVE_PATH.suffix+".tmp")
    with open(tmp,"w",newline="",encoding="utf-8") as f:
        w=csv.writer(f); w.writerow(["date_utc","type","match","total_2m10","total_5m00","score"])
        for rec in sorted(SAVED,key=lambda x:x["date"]): w.writerow([rec["date"],rec["type_short"],rec["match_str"],rec["t130"] if rec["t130"] is not None else "",rec["t300"] if rec["t300"] is not None else "",rec["last_score_str"]])
    tmp.replace(SAVE_PATH)
def write_live_state(matches):
    try:
        now = datetime.now(timezone.utc)
        out=[]
        live_ids=set()
        for m in matches:
            _type = m["type"].replace("Short Football ","")
            _total = int(m["total"])
            _sec = int(m["sec"])
            _ref_max = get_ref_max(_type)
            # OPTION 2 - REF MAX GLOBAL FINAL UNIQUEMENT - alerte seulement si sec >= 600
            _is_anormal = False
            _signal = None
            if _ref_max is not None and _sec >= 600 and _total > _ref_max:
                _is_anormal = True
                _signal = f"ALERTE FINALE - Total {_total} > REF MAX {_ref_max} ({_type})"
            entry={"match_id":str(m["id"]),"type":_type,"teams":f"{m['team1']} vs {m['team2']}","sec":_sec,"minute":fmt_mmss(m["sec"]),"score":f"{m['score1']}-{m['score2']}","total":_total,"total_2m10":None,"total_5m00":None,"odds_1":m.get("c1"),"odds_X":m.get("cX"),"odds_2":m.get("c2"),"odds_over":None,"odds_under":None,"is_anormal":_is_anormal,"ref_max":_ref_max,"signal":_signal,"status":"FINI" if _sec>=600 else "LIVE","finished_at":None}
            live_ids.add(entry["match_id"])
            # Si le match vient de finir, on le photographie pour le garder 10 min
            if _sec>=600:
                snap=dict(entry)
                snap["finished_at"]=now.isoformat()
                FINISHED[entry["match_id"]]=snap
            out.append(entry)
        # Ajoute les finis qui ont disparu du live, s'ils ont moins de 10 min
        for mid, fin in list(FINISHED.items()):
            try:
                age=(now-datetime.fromisoformat(fin.get("finished_at") or now.isoformat())).total_seconds()
            except:
                age=9999
            if age>FINISHED_KEEP_SEC:
                del FINISHED[mid]
                continue
            if mid not in live_ids:
                out.append(fin)
        # Tri : LIVE d'abord, puis FINI
        out.sort(key=lambda x: 0 if x.get("status")=="LIVE" else 1)
        payload={"updated_at":now.isoformat(),"matches":out}
        tmp=STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(STATE_PATH)
    except Exception as e:
        print(f"[STATE] {e}", flush=True)
def update_tracking(matches):
    now_ids=set(); changed=False
    for m in matches:
        mid=m["id"]; now_ids.add(mid)
        match_str=f"{m['team1']} vs {m['team2']}"
        type_short=m["type"].replace("Short Football ","")
        if mid not in TRACKED:
            if m["sec"] > TARGET_130: continue
            TRACKED[mid]={"date":datetime.now(timezone.utc).isoformat(),"type_short":type_short,"match_str":match_str,"t130":None,"t300":None,"last_total":m["total"],"last_score_str":f"{m['score1']}-{m['score2']}","last_sec":m["sec"],"missing":0}
        rec=TRACKED.get(mid)
        if not rec: continue
        rec["last_total"]=m["total"]; rec["last_score_str"]=f"{m['score1']}-{m['score2']}"; rec["last_sec"]=m["sec"]; rec["missing"]=0
        if rec["t130"] is None and m["sec"]>=TARGET_130: rec["t130"]=m["total"]; changed=True
        if rec["t300"] is None and m["sec"]>=TARGET_300: rec["t300"]=m["total"]; changed=True
        if m["sec"]>=TARGET_600:
            SAVED.append(rec); del TRACKED[mid]; changed=True
    for mid in list(TRACKED.keys()):
        if mid not in now_ids:
            TRACKED[mid]["missing"]+=1
            if TRACKED[mid]["last_sec"]>=TARGET_600 and TRACKED[mid]["missing"]>=MISSING_LIMIT:
                SAVED.append(TRACKED[mid]); del TRACKED[mid]; changed=True
            elif TRACKED[mid]["missing"]>=600 and TRACKED[mid]["last_sec"]>=580:
                SAVED.append(TRACKED[mid]); del TRACKED[mid]; changed=True
    if changed: flush_to_csv()
def render_table(matches,total_events,last_error):
    cols=shutil.get_terminal_size((80,24)).columns
    live_list=sorted(TRACKED.values(),key=lambda x:x["date"])
    saved_list=sorted(SAVED,key=lambda x:x["date"])
    lines=[]
    lines.append(f"LIVE Short Football — {now_str()} UTC — {len(matches)} live | {len(live_list)} EN SUIVI | {len(saved_list)} SAUVES | DOM={DOMAIN} FAIL={fail_streak}")
    if last_error: lines.append(f"Erreur: {last_error}")
    lines.append("-"*cols)
    return "\n".join(lines)
def main():
    session=requests.Session()
    load_existing_csv()
    last_error=None
    print(f"Demarrage... Fichier -> {SAVE_PATH} | {len(SAVED)} deja sauves",flush=True)
    while True:
        t0=time.monotonic()
        try: matches,total=fetch_live_matches(session); update_tracking(matches); write_live_state(matches); last_error=None
        except Exception as e: last_error=str(e); matches,total=[],0
        output = render_table(matches,total,last_error)
        if IS_TTY: os.system("cls" if os.name=="nt" else "clear")
        print(output, flush=True)
        time.sleep(max(0.0,POLL_INTERVAL-(time.monotonic()-t0)))
if __name__=="__main__":
    while True:
        try: main()
        except KeyboardInterrupt:
            flush_to_csv(); print(f"\nArret manuel."); break
        except Exception as e:
            print(f"CRASH GLOBAL {e} -> redemarrage dans 5s"); time.sleep(5)
