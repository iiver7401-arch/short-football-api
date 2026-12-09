# Short Football Live API - Produit 1

## Ce que c'est
API live pour Short Football / Subsoccer / 2X2 - la donnée que les gros ne couvrent pas.

## Fichiers
- `api.py` - API Flask (Produit 1) - NE PAS mélanger avec ton app.py actuel
- `live.py` - Ton collecteur existant (à patcher avec live_patch.py)
- `live_patch.py` - Instructions pour écrire data/live_state.json
- `index.html` - Page de vente claire
- `data/live_state.json` - Généré automatiquement par live.py

## Lancer en local
```
pip install flask requests
python live.py &
python api.py
# Tester : http://localhost:8000/api/v1/live?key=DEMO
```

## Endpoints
- `GET /` - Page de vente
- `GET /api/v1/health` - Santé, uptime, nombre de matchs
- `GET /api/v1/example` - Exemple JSON
- `GET /api/v1/live?key=DEMO` - Tous les matchs live
- `GET /api/v1/live?key=DEMO&only_anormal=true` - Que les anormaux

## Déployer sur Hostless / Render
- Build: `pip install -r requirements.txt`
- Start: `python api.py` (et `live.py` en worker séparé si Hostless le permet, sinon 2 services)
- Env: `PORT`, `API_KEYS=DEMO,TA_CLE_PAYANTE_1`

## Etape suivante - Semaine 1
1. Déposer sur GitHub
2. Déployer
3. Tester /api/v1/live?key=DEMO
4. Envoyer les 3 messages de testeurs (fournis dans le chat)
