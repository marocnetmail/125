
import json
import os
import re
import sys
import urllib.request
import urllib.error
from urllib.parse import urlparse

# =========================================================
# CONFIGURATION
# =========================================================

FICHIER_ENTREE = "data/data_fusionnee.json"
FICHIER_BACKUP = "data/data_fusionner_backup.json"

CHAMPS_URL = [
    "url",
    "URL",
    "lien",
    "link",
    "url_source",
    "url_article",
    "URL finale",
    "url_finale"
]

TIMEOUT = 20


# =========================================================
# EXTRACTION DE L'URL FINALE
# =========================================================

def extraire_url_finale(url):

    if not url or not isinstance(url, str):
        return url

    url = url.strip()

    if not url.startswith(("http://", "https://")):
        return url

    try:
        requete = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; GMSVeille/1.0)"
            }
        )

        with urllib.request.urlopen(
            requete,
            timeout=TIMEOUT
        ) as reponse:

            return reponse.geturl()

    except Exception as erreur:
        print(f"URL non resolue : {url} | {erreur}")
        return url


# =========================================================
# TRAITEMENT DES ENREGISTREMENTS
# =========================================================

def traiter_enregistrement(enregistrement):

    if not isinstance(enregistrement, dict):
        return enregistrement

    for champ in CHAMPS_URL:

        valeur = enregistrement.get(champ)

        if isinstance(valeur, str) and valeur.startswith(
            ("http://", "https://")
        ):

            url_finale = extraire_url_finale(valeur)

            if url_finale != valeur:
                enregistrement[champ] = url_finale
                print(f"URL mise a jour : {url_finale}")

            break

    return enregistrement


# =========================================================
# LECTURE ET SAUVEGARDE JSON
# =========================================================

def charger_json(chemin):

    if not os.path.isfile(chemin):
        raise FileNotFoundError(
            f"Fichier introuvable : {chemin}"
        )

    with open(chemin, "r", encoding="utf-8") as fichier:
        return json.load(fichier)


def sauvegarder_json(chemin, donnees):

    with open(chemin, "w", encoding="utf-8") as fichier:
        json.dump(
            donnees,
            fichier,
            ensure_ascii=False,
            indent=2
        )


# =========================================================
# PROGRAMME PRINCIPAL
# =========================================================

def main():

    print("=" * 60)
    print("GMS VEILLE - EXTRACTION DES URL FINALES")
    print("=" * 60)

    donnees = charger_json(FICHIER_ENTREE)

    if isinstance(donnees, list):
        total = len(donnees)

        print(f"Enregistrements : {total}")

        traites = 0

        for element in donnees:

            traiter_enregistrement(element)
            traites += 1

    elif isinstance(donnees, dict):
        total = len(donnees)

        print(f"Elements : {total}")

        traiter_enregistrement(donnees)
        traites = 1

    else:
        raise ValueError("Structure JSON non prise en charge.")

    sauvegarder_json(FICHIER_ENTREE, donnees)

    print("-" * 60)
    print(f"Elements traites : {traites}")
    print(f"Fichier sauvegarde : {FICHIER_ENTREE}")

    print("=" * 60)
    print("TRAITEMENT TERMINE")
    print("=" * 60)


if __name__ == "__main__":
    try:
        main()
    except Exception as erreur:
        print(f"ERREUR : {erreur}")
        sys.exit(1)
