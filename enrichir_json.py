
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import json
import shutil
import time

from pathlib import Path
from urllib.parse import urlparse, urljoin
from datetime import datetime

import requests
from bs4 import BeautifulSoup


# ======================================================
# CONFIGURATION
# ======================================================

FICHIER_JSON = Path("data/data_fusionnee.json")

TIMEOUT = 20
PAUSE = 0.5

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

session = requests.Session()
session.headers.update(HEADERS)


# ======================================================
# EXTRACTION SOURCE MEDIA
# ======================================================

def extraire_source_media(url):

    if not isinstance(url, str) or not url.strip():
        return ""

    try:
        domaine = urlparse(url.strip()).hostname

        if not domaine:
            return ""

        domaine = domaine.lower()

        if domaine.startswith("www."):
            domaine = domaine[4:]

        parties = domaine.split(".")

        suffixes_deux_niveaux = {
            "co.uk", "com.ma", "co.ma", "net.ma",
            "org.ma", "gov.ma", "com.fr", "com.es"
        }

        suffixe = ".".join(parties[-2:]) if len(parties) >= 2 else ""

        if suffixe in suffixes_deux_niveaux and len(parties) >= 3:
            return parties[-3]

        if len(parties) >= 2:
            return parties[-2]

        return parties[0]

    except Exception:
        return ""


# ======================================================
# BACKUP
# ======================================================

def creer_backup():

    dossier = FICHIER_JSON.parent / "backup"
    dossier.mkdir(parents=True, exist_ok=True)

    date = datetime.now().strftime("%Y%m%d_%H%M%S")

    backup = dossier / f"data2_{date}.json"

    shutil.copy2(FICHIER_JSON, backup)

    print(f"Backup créé : {backup}")


# ======================================================
# EXTRACTION URL FINALE
# ======================================================

def extraire_url_finale(url):

    if not isinstance(url, str) or not url.strip():
        return ""

    try:
        with session.get(
            url.strip(),
            timeout=TIMEOUT,
            allow_redirects=True,
            stream=True
        ) as r:

            if r.status_code >= 400:
                return ""

            return r.url

    except requests.RequestException:
        return ""


# ======================================================
# VALIDATION IMAGE
# ======================================================

def image_url_valide(url):

    if not isinstance(url, str) or not url.strip():
        return False

    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False

        try:
            r = session.head(
                url,
                timeout=TIMEOUT,
                allow_redirects=True
            )

            if r.status_code < 400:
                if r.headers.get(
                    "Content-Type", ""
                ).lower().startswith("image/"):
                    return True

        except requests.RequestException:
            pass

        try:
            with session.get(
                url,
                timeout=TIMEOUT,
                allow_redirects=True,
                stream=True
            ) as r:

                if r.status_code >= 400:
                    return False

                return r.headers.get(
                    "Content-Type", ""
                ).lower().startswith("image/")

        except requests.RequestException:
            return False

    except Exception:
        return False


# ======================================================
# EXTRACTION IMAGE PRINCIPALE
# ======================================================

def extraire_image(url_page):

    if not url_page:
        return ""

    try:
        r = session.get(
            url_page,
            timeout=TIMEOUT,
            allow_redirects=True
        )

        r.raise_for_status()

        soup = BeautifulSoup(r.text, "html.parser")

        candidats = []

        # Open Graph
        for meta in soup.find_all(
            "meta",
            property="og:image"
        ):
            valeur = meta.get("content")
            if valeur:
                candidats.append(valeur)

        # Twitter
        for meta in soup.find_all(
            "meta",
            attrs={"name": "twitter:image"}
        ):
            valeur = meta.get("content")
            if valeur:
                candidats.append(valeur)

        # JSON-LD
        for script in soup.find_all(
            "script",
            type="application/ld+json"
        ):
            try:
                contenu = json.loads(
                    script.string or script.get_text()
                )

                def chercher_image(obj):

                    if isinstance(obj, dict):

                        image = obj.get("image")

                        if isinstance(image, str):
                            candidats.append(image)

                        elif isinstance(image, dict):
                            valeur = image.get("url") or image.get("contentUrl")
                            if valeur:
                                candidats.append(valeur)

                        elif isinstance(image, list):
                            for valeur in image:
                                chercher_image({"image": valeur})

                        for valeur in obj.values():
                            if isinstance(valeur, (dict, list)):
                                chercher_image(valeur)

                    elif isinstance(obj, list):
                        for valeur in obj:
                            chercher_image(valeur)

                chercher_image(contenu)

            except Exception:
                pass

        # Images HTML
        for img in soup.find_all("img"):

            valeur = (
                img.get("src")
                or img.get("data-src")
                or img.get("data-lazy-src")
            )

            if valeur:
                candidats.append(valeur)

        # Vérification des images
        for image in dict.fromkeys(candidats):

            image = urljoin(r.url, image.strip())

            if image_url_valide(image):
                return image

    except Exception as e:
        print(f"Erreur image : {e}")

    return ""


# ======================================================
# TRAITEMENT JSON
# ======================================================

def traiter_json():

    if not FICHIER_JSON.exists():
        print("Fichier JSON introuvable.")
        return

    try:
        with open(FICHIER_JSON, "r", encoding="utf-8") as f:
            donnees = json.load(f)

    except Exception as e:
        print(f"Erreur lecture JSON : {e}")
        return

    if not isinstance(donnees, list):
        print("Erreur : le JSON doit contenir une liste.")
        return

    stats = {
        "total": len(donnees),
        "url_final": 0,
        "source_media": 0,
        "img_url": 0,
        "images_valides_ignorees": 0,
        "champs_ignores": 0,
        "erreurs": 0
    }

    # Vérifier si une modification est nécessaire
    a_traiter = any(
        isinstance(item, dict) and (
            not str(item.get("url_final") or "").strip()
            or not str(item.get("source_media") or "").strip()
            or not str(item.get("img_url") or "").strip()
        )
        for item in donnees
    )

    if not a_traiter:
        print("Tous les champs sont déjà renseignés.")
        return

    creer_backup()

    print("\n========== TRAITEMENT DES CHAMPS VIDES ==========")

    for i, item in enumerate(donnees, 1):

        if not isinstance(item, dict):
            stats["erreurs"] += 1
            continue

        print(f"\n[{i}/{stats['total']}]")

        url_source = (
            item.get("url")
            or item.get("lien")
            or item.get("link")
            or ""
        )

        url_finale = str(item.get("url_final") or "").strip()

        # ----------------------------------
        # 1. URL FINALE : UNIQUEMENT SI VIDE
        # ----------------------------------

        if not url_finale:

            if url_source:
                url_finale = extraire_url_finale(url_source)

                if url_finale:
                    item["url_final"] = url_finale
                    stats["url_final"] += 1
                    print("URL finale ajoutée.")
                else:
                    item["url_final"] = ""
                    print("URL finale introuvable.")

        else:
            stats["champs_ignores"] += 1
            print("URL finale existante : ignorée.")

        # ----------------------------------
        # 2. SOURCE MEDIA : UNIQUEMENT SI VIDE
        # ----------------------------------

        source = str(item.get("source_media") or "").strip()

        if not source:

            url_domaine = url_finale or url_source

            nouvelle_source = extraire_source_media(url_domaine)

            item["source_media"] = nouvelle_source

            if nouvelle_source:
                stats["source_media"] += 1
                print(f"Source média ajoutée : {nouvelle_source}")

        else:
            stats["champs_ignores"] += 1
            print("Source média existante : ignorée.")

        # ----------------------------------
        # 3. IMG_URL
        # ----------------------------------

        img_url = str(item.get("img_url") or "").strip()

        if img_url:

            if image_url_valide(img_url):
                stats["images_valides_ignorees"] += 1
                print("Image valide : ignorée.")
            else:
                print("Image invalide : recherche d'une nouvelle image.")

                page = url_finale or url_source

                if page:
                    nouvelle_image = extraire_image(page)
                    item["img_url"] = nouvelle_image

                    if nouvelle_image:
                        stats["img_url"] += 1
                        print("Nouvelle image ajoutée.")
                else:
                    stats["erreurs"] += 1

        else:

            print("Image vide : recherche.")

            page = url_finale or url_source

            if page:
                nouvelle_image = extraire_image(page)
                item["img_url"] = nouvelle_image

                if nouvelle_image:
                    stats["img_url"] += 1
                    print("Image ajoutée.")
            else:
                item["img_url"] = ""
                stats["erreurs"] += 1

        time.sleep(PAUSE)

    # ==================================================
    # SAUVEGARDE
    # ==================================================

    fichier_temp = FICHIER_JSON.with_suffix(".tmp")

    try:
        with open(fichier_temp, "w", encoding="utf-8") as f:
            json.dump(
                donnees,
                f,
                ensure_ascii=False,
                indent=4
            )

        fichier_temp.replace(FICHIER_JSON)

    except Exception as e:
        print(f"Erreur sauvegarde : {e}")
        if fichier_temp.exists():
            fichier_temp.unlink()
        return

    # ==================================================
    # BILAN
    # ==================================================

    print("\n========== BILAN FINAL ==========")
    print(f"Total enregistrements : {stats['total']}")
    print(f"URL finales ajoutées : {stats['url_final']}")
    print(f"Sources média ajoutées : {stats['source_media']}")
    print(f"Images ajoutées : {stats['img_url']}")
    print(f"Images valides ignorées : {stats['images_valides_ignorees']}")
    print(f"Champs existants ignorés : {stats['champs_ignores']}")
    print(f"Erreurs : {stats['erreurs']}")
    print(f"JSON mis à jour : {FICHIER_JSON}")
    print("=================================")


# ======================================================
# EXECUTION
# ======================================================

if __name__ == "__main__":
    traiter_json()
