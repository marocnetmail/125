
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
========================================================
NETTOYAGE ET STATISTIQUES JSON
Dépôt : marocnetmail/125
Fichier : data/data_fusionnee.json

- Suppression des doublons
- Suppression des titres vides
- Statistiques avant/après
- Affichage du dernier enregistrement
- Rapport GitHub Actions
========================================================
"""

import json
import os
import re
import unicodedata

from pathlib import Path
from datetime import datetime, timezone


# ======================================================
# CONFIGURATION
# ======================================================

FICHIER_JSON = Path("data/data_fusionnee.json")

# Champs possibles pour le titre
CHAMPS_TITRE = [
    "titre",
    "title",
    "headline",
    "nom",
    "objet"
]

# Champs possibles pour la date
CHAMPS_DATE = [
    "date",
    "published_at",
    "publication_date",
    "datetime",
    "created_at",
    "date_publication"
]


# ======================================================
# EXTRACTION DES CHAMPS
# ======================================================

def obtenir_champ(enregistrement, champs):

    if not isinstance(enregistrement, dict):
        return None

    for champ in champs:

        valeur = enregistrement.get(champ)

        if valeur is not None and str(valeur).strip():
            return valeur

    return None


# ======================================================
# NORMALISATION DU TITRE
# ======================================================

def normaliser_titre(titre):

    if titre is None:
        return ""

    titre = str(titre).strip().lower()

    titre = unicodedata.normalize("NFKC", titre)

    titre = re.sub(r"\s+", " ", titre)

    return titre


# ======================================================
# COMPTAGE
# ======================================================

def compter(donnees):

    if isinstance(donnees, list):
        return len(donnees)

    if isinstance(donnees, dict):

        listes = [
            valeur
            for valeur in donnees.values()
            if isinstance(valeur, list)
        ]

        if listes:
            return sum(len(liste) for liste in listes)

        return len(donnees)

    return 0


# ======================================================
# NETTOYAGE DES ENREGISTREMENTS
# ======================================================

def nettoyer(donnees):

    if isinstance(donnees, list):

        enregistrements = donnees
        structure = "liste"

    elif isinstance(donnees, dict):

        # Si le JSON contient une liste dans une propriété
        cles_listes = [
            cle for cle, valeur in donnees.items()
            if isinstance(valeur, list)
        ]

        if len(cles_listes) == 1:

            structure = "dictionnaire"
            cle_liste = cles_listes[0]
            enregistrements = donnees[cle_liste]

        elif len(cles_listes) > 1:

            print(
                "ERREUR : plusieurs listes détectées. "
                "Nettoyage automatique annulé pour éviter "
                "de modifier incorrectement la structure."
            )
            raise SystemExit(1)

        else:

            print("ERREUR : aucune liste d'enregistrements trouvée.")
            raise SystemExit(1)

    else:

        print("ERREUR : format JSON non pris en charge.")
        raise SystemExit(1)

    total_initial = len(enregistrements)

    titres_vides = 0
    doublons = 0

    titres_vus = set()
    resultat = []

    for element in enregistrements:

        titre = obtenir_champ(element, CHAMPS_TITRE)

        titre_normalise = normaliser_titre(titre)

        # Suppression des titres vides
        if not titre_normalise:

            titres_vides += 1
            continue

        # Suppression des doublons
        if titre_normalise in titres_vus:

            doublons += 1
            continue

        titres_vus.add(titre_normalise)

        resultat.append(element)

    statistiques = {
        "initial": total_initial,
        "titres_vides": titres_vides,
        "doublons": doublons,
        "final": len(resultat)
    }

    # Reconstruction de la structure originale
    if structure == "liste":

        donnees_finales = resultat

    else:

        donnees_finales = donnees.copy()
        donnees_finales[cle_liste] = resultat

    return donnees_finales, resultat, statistiques


# ======================================================
# DERNIER ENREGISTREMENT
# ======================================================

def afficher_dernier(enregistrements):

    print("\n" + "=" * 65)
    print("             DERNIER ENREGISTREMENT")
    print("=" * 65)

    if not enregistrements:

        print("Aucun enregistrement disponible.")
        return None

    # Le dernier élément du JSON est considéré comme le dernier ajouté.
    dernier = enregistrements[-1]

    titre = obtenir_champ(dernier, CHAMPS_TITRE)
    date = obtenir_champ(dernier, CHAMPS_DATE)

    print(f"\nTitre : {titre}")
    print(f"Date  : {date or 'Non renseignée'}")

    if isinstance(dernier, dict):

        print("\nInformations :")

        for cle, valeur in dernier.items():

            if isinstance(valeur, (dict, list)):
                valeur = json.dumps(
                    valeur,
                    ensure_ascii=False
                )

            print(f"  {cle} : {valeur}")

    return dernier


# ======================================================
# RAPPORT GITHUB ACTIONS
# ======================================================

def generer_rapport(stats, taille, date, dernier):

    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")

    if not summary_file:
        return

    with open(summary_file, "a", encoding="utf-8") as f:

        f.write("# Rapport de nettoyage JSON\n\n")

        f.write("## Statistiques du nettoyage\n\n")

        f.write("| Indicateur | Résultat |\n")
        f.write("|---|---:|\n")

        f.write(f"| Enregistrements initiaux | {stats['initial']:,} |\n")
        f.write(f"| Titres vides supprimés | {stats['titres_vides']:,} |\n")
        f.write(f"| Doublons supprimés | {stats['doublons']:,} |\n")
        f.write(f"| Enregistrements conservés | **{stats['final']:,}** |\n")
        f.write(f"| Taille finale | {taille:,} octets |\n")
        f.write(f"| Date du nettoyage | {date} |\n")

        f.write("\n## Dernier enregistrement\n\n")

        if dernier:

            titre = obtenir_champ(dernier, CHAMPS_TITRE)
            date_dernier = obtenir_champ(dernier, CHAMPS_DATE)

            f.write(f"**Titre :** {titre}\n\n")
            f.write(f"**Date :** {date_dernier or 'Non renseignée'}\n\n")

        else:

            f.write("Aucun enregistrement disponible.\n")


# ======================================================
# PROGRAMME PRINCIPAL
# ======================================================

def main():

    print("\n" + "=" * 65)
    print("       NETTOYAGE ET COMPTAGE DES ENREGISTREMENTS")
    print("=" * 65)

    if not FICHIER_JSON.exists():

        print(f"\nERREUR : fichier introuvable : {FICHIER_JSON}")
        raise SystemExit(1)

    try:

        # Lecture
        with FICHIER_JSON.open("r", encoding="utf-8") as fichier:

            donnees = json.load(fichier)

        # Sauvegarde de sécurité
        sauvegarde = FICHIER_JSON.with_name(
            "data_fusionnee_backup.json"
        )

        with sauvegarde.open("w", encoding="utf-8") as fichier:

            json.dump(
                donnees,
                fichier,
                ensure_ascii=False,
                indent=2
            )

        # Nettoyage
        donnees_finales, enregistrements, stats = nettoyer(donnees)

        # Écriture du JSON nettoyé
        with FICHIER_JSON.open("w", encoding="utf-8") as fichier:

            json.dump(
                donnees_finales,
                fichier,
                ensure_ascii=False,
                indent=2
            )

        taille = FICHIER_JSON.stat().st_size

        date = datetime.now(timezone.utc).strftime(
            "%d/%m/%Y %H:%M UTC"
        )

        # Statistiques
        print("\nSTATISTIQUES")
        print("-" * 65)

        print(f"Enregistrements initiaux : {stats['initial']:,}")
        print(f"Titres vides supprimés   : {stats['titres_vides']:,}")
        print(f"Doublons supprimés       : {stats['doublons']:,}")
        print(f"Enregistrements conservés: {stats['final']:,}")

        print("\nRÉSULTAT")
        print("-" * 65)

        print(f"Fichier       : {FICHIER_JSON}")
        print(f"Taille        : {taille:,} octets")
        print(f"Date analyse  : {date}")

        afficher_dernier(enregistrements)

        # Rapport GitHub
        generer_rapport(
            stats,
            taille,
            date,
            enregistrements[-1] if enregistrements else None
        )

        print("\n" + "=" * 65)
        print("NETTOYAGE TERMINÉ AVEC SUCCÈS")
        print(f"Fichier sauvegardé : {FICHIER_JSON}")
        print(f"Backup             : {sauvegarde}")
        print("=" * 65)

    except json.JSONDecodeError as erreur:

        print(f"\nERREUR JSON : {erreur}")
        raise SystemExit(1)

    except Exception as erreur:

        print(f"\nERREUR : {erreur}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
