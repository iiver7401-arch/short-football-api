#!/usr/bin/env python3
# Short Football Collector - Produit 1 - Version API
# Basé sur le live.py de Jordan, + écriture de data/live_state.json pour l'API
import requests, json, gzip, zlib, time, os, sys, shutil, csv
from datetime import datetime, timezone
from pathlib import Path

# --- SEUL JSON UTILISE : ref_max.json (GitHub) = CONDITIONNEL ---
# Pas un seul chiffre par type. Chaque total a son propre max.
# by_2m10 : total_2m10 -> max total_5m00
# by_5m00 : total_5m00 -> max total final
try:
    COND_DATA = json.loads(Path("ref_max.json").read_text(encoding="utf-8"))
except:
    try:
        COND_DATA = json.loads(Path(__file__).parent.joinpath("ref_max.json").read_text(encoding="utf-8"))
    except:
        COND_DATA = {}

def get_max_5m00_cond(match_type, t_2m10):
    if t_2m10 is None: return None
    d = COND_DATA.get((match_type or "").strip())
    if not d: return None
    return d.get("by_2m10", {}).get(str(int(t_2m10)))

def get_max_final_cond(match_type, t_5m00):
    if t_5m00 is None: return None
    d = COND_DATA.get((match_type or "").strip())
    if not d: return None
    return d.get("by_5m00", {}).get(str(int(t_5m00)))

# Mémoire du match en live : total à 2m10 et à 5m00, capturés une fois
COND = {}
# Matchs finis gardés 10 min dans l'API
FINISHED = {}
FINISHED_KEEP_SEC = 600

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
ALERTS_PATH = Path(os.environ.get("LIVE_ALERTS_PATH", "/tmp/api_data/live_alerts.json"))
ALERTS_PATH.parent.mkdir(parents=True, exist_ok=True)
IS_TTY = sys.stdout.isatty()
TRACKED, SAVED = {}, []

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
            _mid = str(m["id"])
            if _mid not in COND: COND[_mid] = {"t130": None, "t300": None}
            if COND[_mid]["t130"] is None and _sec >= 130: COND[_mid]["t130"] = _total
            if COND[_mid]["t300"] is None and _sec >= 300: COND[_mid]["t300"] = _total
            _t130 = COND[_mid]["t130"]
            _t300 = COND[_mid]["t300"]
            _ref_mitemps = get_max_5m00_cond(_type, _t130)
            _ref_finale = get_max_final_cond(_type, _t300)
            _is_anormal_5m00 = False
            _is_anormal_final = False
            _signal_5m00 = None
            _signal_final = None
            if _ref_mitemps is not None and _sec >= 300 and _total > _ref_mitemps:
                _is_anormal_5m00 = True
                _signal_5m00 = f"ALERTE MI-TEMPS - Total 5m00 {_total} > MAX 5m00 {_ref_mitemps} (2m10={_t130}, {_type})"
            if _ref_finale is not None and _sec >= 600 and _total > _ref_finale:
                _is_anormal_final = True
                _signal_final = f"ALERTE FINALE - Total final {_total} > MAX final {_ref_finale} (5m00={_t300}, {_type})"
            _is_anormal = _is_anormal_5m00 or _is_anormal_final
            _signals = [s for s in [_signal_5m00, _signal_final] if s]
            _signal = " | ".join(_signals) if _signals else None
            _signal_type = "MI-TEMPS + FINALE" if len(_signals) == 2 else (_signal_5m00 and "MI-TEMPS") or (_signal_final and "FINALE") or None
            entry={"match_id":str(m["id"]),"type":_type,"teams":f"{m['team1']} vs {m['team2']}","sec":_sec,"minute":fmt_mmss(m["sec"]),"score":f"{m['score1']}-{m['score2']}","total":_total,"total_2m10":_t130,"total_5m00":_t300,"odds_1":m.get("c1"),"odds_X":m.get("cX"),"odds_2":m.get("c2"),"odds_over":None,"odds_under":None,"is_anormal":_is_anormal,"is_anormal_5m00":_is_anormal_5m00,"is_anormal_final":_is_anormal_final,"ref_max_cond_5m00":_ref_mitemps,"ref_max_cond_final":_ref_finale,"signal":_signal,"signals":_signals,"signal_5m00":_signal_5m00,"signal_final":_signal_final,"signal_type":_signal_type,"status":"FINI" if _sec>=600 else "LIVE","finished_at":None}
            live_ids.add(entry["match_id"])
            if _sec>=600:
                snap=dict(entry)
                snap["finished_at"]=now.isoformat()
                FINISHED[entry["match_id"]]=snap
            out.append(entry)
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
        out.sort(key=lambda x: 0 if x.get("status")=="LIVE" else 1)
        payload={"updated_at":now.isoformat(),"matches":out}
        tmp=STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(STATE_PATH)
        alerts=[m for m in out if m.get("is_anormal")]
        alerts_payload={"updated_at":now.isoformat(),"count":len(alerts),"alerts":alerts}
        tmp2=ALERTS_PATH.with_suffix(".tmp")
        tmp2.write_text(json.dumps(alerts_payload, ensure_ascii=False), encoding="utf-8")
        tmp2.replace(ALERTS_PATH)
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
        for _ligne in list(P95_LINES): print(_ligne, flush=True)
        time.sleep(max(0.0,POLL_INTERVAL-(time.monotonic()-t0)))

# ================= AJOUT P95 + OVER =================
# UNDER : ligne = total + ceil(P95) + 0.5, alerte des qu'elle apparait
# OVER  : ligne = total + k - 0.5, alerte seulement si cote >= cote juste + 0.03
# DELTA1 : checkpoint 2m10, surveillance jusqu'a 4m00
# DELTA2 : checkpoint 5m00, surveillance jusqu'a 8m30
# P95_LINES garde TOUTES les lignes, reaffichees apres chaque clear.
import math as _math
import threading as _threading
P95_TABLE={"5x5":(3,4),"4x4 l2":(4,4.8),"3x3 l2":(4,5),"4x4":(4,5),"3x3":(4,5),"3x3 l1":(4,5),"d1":(7,9),"2x2":(7,10),"2x2 l2":(7,9),"subsoccer":(9,11)}
# OVER : type -> ((k DELTA1, cote juste), (k DELTA2, cote juste))
OVER_TABLE={
 "2x2":      ((3,1.12),(3,1.09)),
 "2x2 l2":   ((3,1.09),(3,1.06)),
 "3x3":      ((1,1.11),(1,1.13)),
 "3x3 l1":   ((1,1.09),(1,1.09)),
 "3x3 l2":   ((1,1.15),(1,1.14)),
 "4x4":      ((1,1.14),(1,1.10)),
 "4x4 l2":   ((1,1.16),(1,1.14)),
 "5x5":      ((1,1.25),(1,1.23)),
 "d1":       ((3,1.12),(2,1.10)),
 "subsoccer":((3,1.13),(3,1.11)),
}
OVER_MARGE=0.03
# (checkpoint, index, nom, onglet, limite surveillance)
P95_CP=[(130,0,"DELTA1 2m10","1ere mi-temps",240),(300,1,"DELTA2 5m00","temps reglementaire",510)]
P95_LOG=Path(os.environ.get("P95_ALERTS_LOG","/tmp/api_data/p95_alerts.log"))
P95_LINES=[]
def _p95_print(txt):
    P95_LINES.append(txt)
    try:
        P95_LOG.parent.mkdir(parents=True,exist_ok=True)
        with open(P95_LOG,"a",encoding="utf-8") as f: f.write(txt+"\n")
    except Exception:
        pass
def _p95_cotes_dans(ge,t_voulu):
    out={}
    def walk(x):
        if isinstance(x,dict):
            if x.get("T")==t_voulu and x.get("P") is not None and x.get("C"): out[float(x["P"])]=float(x["C"])
            for v in x.values(): walk(v)
        elif isinstance(x,list):
            for i in x: walk(i)
    for g in (ge or []):
        if isinstance(g,dict) and g.get("G")==17: walk(g)
    return out
def _p95_etiquette(sg):
    return " | ".join(v for k,v in sg.items() if k not in ("GE","E","AE") and isinstance(v,str))
def _p95_est_1ere(txt):
    t=txt.lower()
    return "1ère" in t or "1ere" in t or "1st" in t or "first half" in t or ("1" in t and "mi-temps" in t)
def _p95_cotes(session,mid,onglet,t_voulu):
    # t_voulu : 10 = UNDER, 9 = OVER
    try:
        v=decode(session.get(f"https://1xbet.cm/service-api/LiveFeed/GetGameZip?id={mid}&lng=fr&cfview=0&isSubGames=true&GroupEvents=true&countevents=250&partner=1&marketType=1&isNewBuilder=true",headers=HEADERS,timeout=10)).get("Value",{}) or {}
    except Exception:
        return {}
    sgs=v.get("SG") or []
    if onglet=="1ere mi-temps":
        for sg in sgs:
            if isinstance(sg,dict) and _p95_est_1ere(_p95_etiquette(sg)): return _p95_cotes_dans(sg.get("GE"),t_voulu)
        return {}
    u=_p95_cotes_dans(v.get("GE"),t_voulu)
    if u: return u
    for sg in sgs:
        if isinstance(sg,dict) and not _p95_est_1ere(_p95_etiquette(sg)):
            u=_p95_cotes_dans(sg.get("GE"),t_voulu)
            if u: return u
    return {}
def _p95_alerte(titre,txt):
    bloc="\n"+"="*60+"\n🔔 "+titre+"\n"+txt+"\n"+"="*60
    _p95_print(bloc)
    print("\a\a\a",flush=True)
    os.system("termux-media-player play /system/media/audio/ringtones/Terminated.ogg >/dev/null 2>&1 &")
def _p95_loop():
    session=requests.Session()
    surv_under={}  # (mid, checkpoint) -> infos, ligne FIXE
    surv_over={}
    deja_crees=set()
    _p95_print("[P95] Surveillance UNDER P95,5 + OVER demarree | DELTA1 jusqu'a 4m00 | DELTA2 jusqu'a 8m30")
    while True:
        try:
            vals=decode(session.get("https://1xbet.cm/service-api/LiveFeed/Get1x2_Zip?sports=1&count=1000&lng=fr&mode=4&getEmpty=true",headers=HEADERS,timeout=10)).get("Value",[]) or []
        except Exception:
            time.sleep(5); continue
        shorts=[e for e in vals if "short" in str(e.get("LE","")).lower() or "subsoccer" in str(e.get("LE","")).lower()]
        par_id={}
        for ev in shorts:
            mid=ev.get("I"); typ=str(ev.get("LE","")).replace("Short Football","").strip(); cle=typ.lower()
            if cle not in P95_TABLE: continue
            sc=ev.get("SC",{}) or {}; fs=sc.get("FS",{}) or {}
            try:
                total=int(fs.get("S1") or 0)+int(fs.get("S2") or 0); sec=int(sc.get("TS") or 0)
            except Exception:
                continue
            par_id[mid]=(ev,typ,cle,total,sec)
            for cible,idx,nom,onglet,limite in P95_CP:
                if (mid,cible) in deja_crees: continue
                if cible<=sec<=cible+25:
                    deja_crees.add((mid,cible))
                    base={"nom":nom,"onglet":onglet,"limite":limite,"typ":typ,"o1":ev.get("O1"),"o2":ev.get("O2"),"total_cp":total,"premier":True}
                    surv_under[(mid,cible)]=dict(base,ligne=total+_math.ceil(P95_TABLE[cle][idx])+0.5,p95=P95_TABLE[cle][idx])
                    if cle in OVER_TABLE:
                        k,cote_juste=OVER_TABLE[cle][idx]
                        surv_over[(mid,cible)]=dict(base,ligne=total+k-0.5,k=k,cote_juste=cote_juste)
        # --- Verification UNDER ---
        for cle_surv in list(surv_under.keys()):
            mid,cible=cle_surv
            infos=surv_under[cle_surv]
            if mid not in par_id: continue
            ev,typ,cle,total,sec=par_id[mid]
            heure=datetime.now().strftime("%H:%M:%S")
            if sec>infos["limite"]:
                _p95_print(f"[P95] {heure} | {infos['nom']} | {infos['typ']} | {infos['o1']} vs {infos['o2']} | UNDER {infos['ligne']} jamais apparu, surveillance terminee a {infos['limite']//60}m{infos['limite']%60:02d}")
                del surv_under[cle_surv]
                continue
            u=_p95_cotes(session,mid,infos["onglet"],10)
            if infos["ligne"] in u:
                _p95_alerte("ALERTE UNDER P95,5",f"{heure} | {infos['nom']} | {infos['onglet']} | {infos['typ']} | {infos['o1']} vs {infos['o2']}\ntotal au checkpoint={infos['total_cp']} | total actuel={total} | minute={sec//60}m{sec%60:02d} | P95={infos['p95']} | UNDER {infos['ligne']} @ {u[infos['ligne']]}")
                del surv_under[cle_surv]
            elif infos["premier"]:
                infos["premier"]=False
                dispo=" ".join(str(x) for x in sorted(u)) or "aucune"
                _p95_print(f"[P95] {heure} | {infos['nom']} | {infos['onglet']} | {infos['typ']} | {infos['o1']} vs {infos['o2']} | total={infos['total_cp']} | cherche UNDER {infos['ligne']} : ABSENTE | dispo: {dispo} | surveillance jusqu'a {infos['limite']//60}m{infos['limite']%60:02d}")
        # --- Verification OVER ---
        for cle_surv in list(surv_over.keys()):
            mid,cible=cle_surv
            infos=surv_over[cle_surv]
            if mid not in par_id: continue
            ev,typ,cle,total,sec=par_id[mid]
            heure=datetime.now().strftime("%H:%M:%S")
            if sec>infos["limite"]:
                _p95_print(f"[OVER] {heure} | {infos['nom']} | {infos['typ']} | {infos['o1']} vs {infos['o2']} | OVER {infos['ligne']} jamais a cote >= {infos['cote_juste']+OVER_MARGE:.2f}, surveillance terminee a {infos['limite']//60}m{infos['limite']%60:02d}")
                del surv_over[cle_surv]
                continue
            o=_p95_cotes(session,mid,infos["onglet"],9)
            cote=o.get(infos["ligne"])
            if cote is not None and cote>=infos["cote_juste"]+OVER_MARGE:
                _p95_alerte("ALERTE OVER",f"{heure} | {infos['nom']} | {infos['onglet']} | {infos['typ']} | {infos['o1']} vs {infos['o2']}\ntotal au checkpoint={infos['total_cp']} | total actuel={total} | minute={sec//60}m{sec%60:02d} | k={infos['k']} | OVER {infos['ligne']} @ {cote} | cote juste {infos['cote_juste']}")
                del surv_over[cle_surv]
            elif infos["premier"]:
                infos["premier"]=False
                dispo=" ".join(f"{x}@{o[x]}" for x in sorted(o)) or "aucune"
                _p95_print(f"[OVER] {heure} | {infos['nom']} | {infos['onglet']} | {infos['typ']} | {infos['o1']} vs {infos['o2']} | total={infos['total_cp']} | cherche OVER {infos['ligne']} @ >= {infos['cote_juste']+OVER_MARGE:.2f} | dispo: {dispo} | surveillance jusqu'a {infos['limite']//60}m{infos['limite']%60:02d}")
        time.sleep(2)
_threading.Thread(target=_p95_loop,daemon=True).start()
# ================= FIN AJOUT P95 + OVER =================

if __name__=="__main__":
    while True:
        try: main()
        except KeyboardInterrupt:
            flush_to_csv(); print(f"\nArret manuel."); break
        except Exception as e:
            print(f"CRASH GLOBAL {e} -> redemarrage dans 5s"); time.sleep(5)
