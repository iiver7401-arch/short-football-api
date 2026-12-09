# === A AJOUTER EN HAUT DE live.py (apres les imports) ===
# import json
# from pathlib import Path
# STATE_PATH = Path(os.environ.get("LIVE_STATE_PATH", "./data/live_state.json"))
# STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
#
# === A AJOUTER A LA FIN DE update_tracking() OU APRES render_table() DANS main() ===
# def write_live_state():
#     try:
#         matches_live = []
#         for rec in TRACKED.values():
#             # rec contient deja t130, t300, last_total, last_score_str, last_sec
#             # On essaye de retrouver les cotes live depuis le dernier fetch si dispo
#             # Sinon on met None - l'API accepte None
#             matches_live.append({
#                 "match_id": str(rec.get("match_str","")),
#                 "type": rec.get("type_short",""),
#                 "teams": rec.get("match_str",""),
#                 "sec": int(rec.get("last_sec",0)),
#                 "minute": f"{int(rec.get('last_sec',0))//60:02d}:{int(rec.get('last_sec',0))%60:02d}",
#                 "score": rec.get("last_score_str","0-0"),
#                 "total": int(rec.get("last_total",0)),
#                 "total_2m10": rec.get("t130"),
#                 "total_5m00": rec.get("t300"),
#                 "odds_1": None,
#                 "odds_X": None,
#                 "odds_2": None,
#                 "odds_over": None,
#                 "odds_under": None,
#                 "is_anormal": False,
#                 "rm": None,
#                 "signal": None
#             })
#         payload = {
#             "updated_at": datetime.now(timezone.utc).isoformat(),
#             "matches": matches_live
#         }
#         tmp = STATE_PATH.with_suffix(".tmp")
#         tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
#         tmp.replace(STATE_PATH)
#     except Exception as e:
#         print(f"[STATE] erreur ecriture live_state: {e}", flush=True)
#
# # Dans main(), apres update_tracking(matches) :
# # write_live_state()
#
# NOTE IMPORTANTE :
# Ne modifie pas ton existant. Ajoute juste l'appel write_live_state() dans ta boucle.
# Pour les cotes Over/Under reelles, complete extract_odds() pour aussi chercher
# les marches Total dans ev.get("E") - si tu n'as pas le marche, laisse None.
# L'API est deja prete a afficher odds_over / odds_under quand tu les fourniras.
