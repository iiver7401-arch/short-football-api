import subprocess
import sys
import time
import os

print("[START] Lancement du collecteur + API...", flush=True)

# Lance live.py en arrière-plan
collector = subprocess.Popen(
    [sys.executable, "-u", "live.py"],
    stdout=sys.stdout,
    stderr=sys.stderr
)

print("[START] Collecteur lancé, lancement API...", flush=True)
time.sleep(2)

# Lance api.py en premier plan (c'est lui que Hostless surveille)
api = subprocess.Popen(
    [sys.executable, "-u", "api.py"],
    stdout=sys.stdout,
    stderr=sys.stderr
)

# Attend que les 2 se terminent
try:
    collector.wait()
    api.wait()
except KeyboardInterrupt:
    collector.terminate()
    api.terminate()
