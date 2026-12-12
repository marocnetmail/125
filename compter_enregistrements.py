
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
========================================================
COMPTAGE DES ENREGISTREMENTS JSON
Dépôt : marocnetmail/125
Fichier : data/data_fusionnee.json
========================================================
"""

import json
import os
from pathlib import Path
from datetime import datetime, timezone

# ------------------------------------------------------
# CONFIGURATION
# ------------------------------------------------------

FICHIER_JSON = Path("data/data_fusionnee.json")

# ------------------------------------------------------
# FONCTION DE COMPTAGE
# ------------------------------------------------------

def compter(donnees):

    if isinstance(donnees, list):
        return len(donnees)

    if isinstance(donnees, dict):

        # Chercher les listes directement contenues
        # dans le dictionnaire
        listes = [
            valeur for valeur in donnees.values()
            if isinstance(valeur, list)
        ]

        if listes:
            return sum(len(liste) for liste in listes)

        return len(donnees)

    return 0


# ------------------------------------------------------
# LECTURE DU JSON
# ------------------------------------------------------

def main():

    print("\n" + "=" * 55)
    print("       RAPPORT DE COMPTAGE DES ENREGISTREMENTS")
    print("=" * 55)

    if not FICHIER_JSON.exists():
        print(f"ERREUR : fichier introuvable : {FICHIER_JSON}")
        raise SystemExit(1)

    try:

        with FICHIER_JSON.open("r", encoding="utf-8") as fichier:
            donnees = json.load(fichier)

        total = compter(donnees)

        taille = FICHIER_JSON.stat().st_size
        date = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")

        print(f"\nFichier       : {FICHIER_JSON}")
        print(f"Taille        : {taille:,} octets")
        print(f"Date analyse  : {date}")

        print("\n" + "-" * 55)
        print(f"NOMBRE TOTAL D'ENREGISTREMENTS : {total:,}")
        print("-" * 55)

        # Résumé visible dans GitHub Actions
        summary_file = os.environ.get("GITHUB_STEP_SUMMARY")

        if summary_file:

            with open(summary_file, "a", encoding="utf-8") as f:

                f.write("# Rapport de comptage JSON\n\n")
                f.write("| Indicateur | Résultat |\n")
                f.write("|---|---:|\n")
                f.write(f"| Fichier | `{FICHIER_JSON}` |\n")
                f.write(f"| Enregistrements | **{total:,}** |\n")
                f.write(f"| Taille | {taille:,} octets |\n")
                f.write(f"| Date | {date} |\n")

                f.write("\n## Résultat\n\n")
                f.write(f"**Total : {total:,} enregistrements**\n")

        print("\nRapport GitHub Actions généré.")
        print("=" * 55)

    except json.JSONDecodeError as erreur:
        print(f"ERREUR JSON : {erreur}")
        raise SystemExit(1)

    except Exception as erreur:
        print(f"ERREUR : {erreur}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
