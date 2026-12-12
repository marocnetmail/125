
import json
import os
import time
import tempfile
import shutil
import requests

from urllib.parse import urlparse

# ============================================================
# CONFIGURATION
# ============================================================

FICHIER_JSON = "data/data_fusionnee.json"
FICHIER_BACKUP = "data/data_fusionner_backup.json"

TIMEOUT = 25
PAUSE = 0.5

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}


# ============================================================
# EXTRACTION DU NOM DU MEDIA
# ============================================================

def extraire_nom_media(url):

    if not url:
        return ""

    try:
        domaine = urlparse(url).hostname

        if not domaine:
            return ""

        domaine = domaine.lower()

        if domaine.startswith("www."):
            domaine = domaine[4:]

        # Exemple : www.hespress.com -> hespress
        return domaine.split(".")[0]

    except Exception:
        return ""


# ============================================================
# RESOLUTION DE L'URL FINALE
# ============================================================

def obtenir_url_finale(url, session):

    if not isinstance(url, str) or not url.strip():
        return ""

    url = url.strip()

    if not url.startswith(("http://", "https://")):
        return ""

    try:

        response = session.get(
            url,
            headers=HEADERS,
            timeout=TIMEOUT,
            allow_redirects=True,
            stream=True
        )

        url_finale = response.url

        response.close()

        return url_finale

    except requests.RequestException as e:

        print(f"   ERREUR : {str(e)[:150]}")

        return ""


# ============================================================
# SAUVEGARDE SECURISEE
# ============================================================

def sauvegarder_json(donnees):

    dossier = os.path.dirname(FICHIER_JSON)

    fd, fichier_temp = tempfile.mkstemp(
        dir=dossier,
        suffix=".tmp"
    )

    try:

        with os.fdopen(fd, "w", encoding="utf-8") as f:

            json.dump(
                donnees,
                f,
                ensure_ascii=False,
                indent=4
            )

        os.replace(fichier_temp, FICHIER_JSON)

    except Exception:

        if os.path.exists(fichier_temp):
            os.remove(fichier_temp)

        raise


# ============================================================
# TRAITEMENT PRINCIPAL
# ============================================================

def traiter_json():

    print("\n======================================")
    print("    GMS VEILLE - URL FINALE")
    print("======================================\n")

    if not os.path.exists(FICHIER_JSON):

        print("ERREUR : fichier JSON introuvable.")
        return

    # Lecture
    try:

        with open(
            FICHIER_JSON,
            "r",
            encoding="utf-8"
        ) as f:

            donnees = json.load(f)

    except Exception as e:

        print(f"ERREUR JSON : {e}")
        return

    if not isinstance(donnees, list):

        print("ERREUR : le JSON doit contenir une liste.")
        return

    # Sauvegarde originale
    if not os.path.exists(FICHIER_BACKUP):

        shutil.copy2(
            FICHIER_JSON,
            FICHIER_BACKUP
        )

    total = len(donnees)

    traites = 0
    resolus = 0
    erreurs = 0
    ignores = 0

    session = requests.Session()

    # Parcours des enregistrements
    for i, element in enumerate(donnees, start=1):

        if not isinstance(element, dict):
            ignores += 1
            continue

        # ====================================================
        # CONDITION PRINCIPALE :
        # TRAITER UNIQUEMENT SI url_final EST VIDE
        # ====================================================

        url_final_existante = element.get("url_final")

        if url_final_existante is not None and str(
            url_final_existante
        ).strip() != "":

            ignores += 1
            continue

        identifiant = element.get("id", "Sans ID")

        print(f"\n[{i}/{total}] ID : {identifiant}")

        url = element.get("url", "")

        if not isinstance(url, str) or not url.strip():

            print("   IGNORE : URL originale absente")
            ignores += 1
            continue

        # ====================================================
        # RESOLUTION
        # ====================================================

        print("   Resolution du lien...")

        url_finale = obtenir_url_finale(
            url,
            session
        )

        if url_finale:

            element["url_final"] = url_finale

            element["nom_media"] = extraire_nom_media(
                url_finale
            )

            print(f"   URL FINALE : {url_finale}")
            print(f"   NOM MEDIA  : {element['nom_media']}")

            resolus += 1

        else:

            # Rester vide pour permettre une nouvelle tentative
            element["url_final"] = ""

            print("   ECHEC : nouvelle tentative possible")

            erreurs += 1

        traites += 1

        time.sleep(PAUSE)

        # Sauvegarde progressive tous les 10 traitements
        if traites % 10 == 0:

            sauvegarder_json(donnees)

            print("   [SAUVEGARDE AUTOMATIQUE]")

    # Sauvegarde finale
    sauvegarder_json(donnees)

    session.close()

    # ========================================================
    # RAPPORT FINAL
    # ========================================================

    print("\n======================================")
    print("             RAPPORT FINAL")
    print("======================================")

    print(f"Total enregistrements : {total}")
    print(f"Enregistrements traites : {traites}")
    print(f"URLs resolues         : {resolus}")
    print(f"Erreurs               : {erreurs}")
    print(f"Enregistrements ignores : {ignores}")

    print("\nFichier actualise :")
    print(FICHIER_JSON)

    print("\nSauvegarde originale :")
    print(FICHIER_BACKUP)

    print("\nTRAITEMENT TERMINE.")


# ============================================================
# EXECUTION
# ============================================================

if __name__ == "__main__":
    traiter_json()
