
import json
from pathlib import Path

# Fichier JSON à analyser
fichier = Path("data/data_fusionnee.json")

if not fichier.exists():
    print("ERREUR : fichier JSON introuvable")
    raise SystemExit(1)

with fichier.open("r", encoding="utf-8") as f:
    donnees = json.load(f)

# Compter les enregistrements
if isinstance(donnees, list):
    total = len(donnees)

elif isinstance(donnees, dict):
    # Si les données sont contenues dans une liste
    total = None

    for valeur in donnees.values():
        if isinstance(valeur, list):
            total = len(valeur)
            break

    if total is None:
        total = len(donnees)

else:
    total = 0

print("=" * 45)
print("ANALYSE DU FICHIER JSON")
print("=" * 45)
print(f"Fichier : {fichier}")
print(f"Nombre d'enregistrements : {total:,}")
print("=" * 45)
