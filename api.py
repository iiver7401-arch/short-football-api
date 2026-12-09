import os, json, time
from pathlib import Path
from flask import Flask, jsonify, request
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / "data" / "live_state.json"
app = Flask(__name__)

DEMO_KEY = "DEMO"
# En prod tu mettras tes cles payantes ici ou en variable d'env API_KEYS=key1,key2
VALID_KEYS = set([k.strip() for k in os.environ.get("API_KEYS", DEMO_KEY).split(",") if k.strip()])

def load_state():
    try:
        if not STATE_FILE.exists():
            return {"updated_at": None, "matches": []}
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return data
    except Exception as e:
        return {"updated_at": None, "matches": [], "error": str(e)}

def check_key():
    key = request.args.get("key","").strip()
    if not key:
        return False
    return key in VALID_KEYS

@app.route("/")
def home():
    # Page de vente claire - servie depuis index.html si present
    idx = ROOT / "index.html"
    if idx.exists():
        return idx.read_text(encoding="utf-8"), 200, {"Content-Type":"text/html; charset=utf-8"}
    return jsonify({"service":"Short Football Live API","docs":"/api/v1/example?key=DEMO"})

@app.route("/api/v1/health")
def health():
    st = load_state()
    matches = st.get("matches", [])
    updated = st.get("updated_at")
    age = None
    if updated:
        try:
            dt = datetime.fromisoformat(updated.replace("Z","+00:00"))
            age = int((datetime.now(timezone.utc)-dt).total_seconds())
        except: pass
    return jsonify({
        "status": "ok",
        "uptime": "running",
        "matches_live": len(matches),
        "last_update_utc": updated,
        "age_seconds": age,
        "version": "v1"
    })

@app.route("/api/v1/example")
def example():
    return jsonify({
        "service": "Short Football Live API - Example",
        "how_to": "GET /api/v1/live?key=DEMO",
        "example_match": {
            "match_id": "123456789",
            "type": "D1",
            "teams": "Team A vs Team B",
            "sec": 145,
            "minute": "02:25",
            "score": "2-1",
            "total": 3,
            "total_2m10": None,
            "total_5m00": None,
            "odds_1": 1.85,
            "odds_X": 3.2,
            "odds_2": 4.1,
            "odds_over": None,
            "odds_under": None,
            "is_anormal": False,
            "rm": None,
            "signal": None
        }
    })

@app.route("/api/v1/live")
def live():
    if not check_key():
        return jsonify({"error":"Invalid or missing key. Use ?key=DEMO for trial"}), 401
    st = load_state()
    matches = st.get("matches", [])
    only_anormal = request.args.get("only_anormal","").lower() in ("1","true","yes")
    if only_anormal:
        matches = [m for m in matches if m.get("is_anormal")]
    # Tri : anormaux d'abord, puis par sec decroissant
    matches = sorted(matches, key=lambda x: (not x.get("is_anormal", False), -x.get("sec",0)))
    return jsonify({
        "updated_at": st.get("updated_at"),
        "count": len(matches),
        "count_total_live": len(st.get("matches",[])),
        "matches": matches
    })

if __name__ == "__main__":
    port = int(os.environ.get("PORT","8000"))
    app.run(host="0.0.0.0", port=port, threaded=True)
