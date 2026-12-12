
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
EXTRACTION DES IMAGES PRINCIPALES
Source : data/data_fusionnee.json
Sortie : data/data_fusionnee.json
Images : images/

HTML : og:image, twitter:image, image principale
PDF  : conversion de la première page en JPG
"""

import json
import re
import hashlib
import mimetypes
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

# =====================================================
# CONFIGURATION
# =====================================================

FICHIER_JSON = Path("data/data_fusionnee.json")
DOSSIER_IMAGES = Path("images")

TIMEOUT = 30

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
    )
}

DOSSIER_IMAGES.mkdir(parents=True, exist_ok=True)

# =====================================================
# OUTILS
# =====================================================

def nom_image(record):
    """Nom unique basé sur l'identifiant."""

    identifiant = str(record.get("id", "image"))

    identifiant = re.sub(r"[^a-zA-Z0-9_-]", "_", identifiant)

    return identifiant + "-image.jpg"


def telecharger(url):
    response = requests.get(
        url,
        headers=HEADERS,
        timeout=TIMEOUT,
        allow_redirects=True
    )

    response.raise_for_status()

    return response


def extraire_image_html(url):
    """Recherche de l'image principale d'une page HTML."""

    response = telecharger(url)

    soup = BeautifulSoup(response.text, "html.parser")

    # Priorité aux métadonnées
    selectors = [
        ('meta[property="og:image"]', "content"),
        ('meta[property="og:image:url"]', "content"),
        ('meta[name="twitter:image"]', "content"),
        ('meta[name="twitter:image:src"]', "content"),
    ]

    for selector, attribute in selectors:

        element = soup.select_one(selector)

        if element and element.get(attribute):

            image = urljoin(
                response.url,
                element.get(attribute)
            )

            return image

    # Recherche d'image dans le contenu principal
    zones = [
        "article img",
        "main img",
        ".post-thumbnail img",
        ".featured-image img",
        ".entry-content img",
        ".article-image img"
    ]

    for zone in zones:

        element = soup.select_one(zone)

        if element:

            image = (
                element.get("src")
                or element.get("data-src")
                or element.get("data-lazy-src")
            )

            if image:

                return urljoin(response.url, image)

    return None


def extraire_image_pdf(url, destination):
    """Convertit la première page PDF en image JPG."""

    response = telecharger(url)

    if not response.content.startswith(b"%PDF"):
        return False

    try:
        import fitz

        document = fitz.open(
            stream=response.content,
            filetype="pdf"
        )

        if document.page_count == 0:
            return False

        page = document.load_page(0)

        pix = page.get_pixmap(
            matrix=fitz.Matrix(2, 2),
            alpha=False
        )

        pix.save(str(destination))

        document.close()

        return True

    except Exception as erreur:

        print(f"Erreur PDF : {erreur}")

        return False


def enregistrer_image(url, destination):
    """Télécharge une image distante."""

    response = telecharger(url)

    contenu = response.content

    if not contenu:
        return False

    content_type = response.headers.get(
        "Content-Type", ""
    ).lower()

    if not content_type.startswith("image/"):
        return False

    destination.write_bytes(contenu)

    return True


# =====================================================
# TRAITEMENT PRINCIPAL
# =====================================================

def traiter_enregistrement(record):

    url = str(record.get("url", "")).strip()

    if not url.startswith(("http://", "https://")):
        return False

    nom = nom_image(record)

    destination = DOSSIER_IMAGES / nom

    # Image déjà présente
    if destination.exists() and destination.stat().st_size > 0:

        record["image_url"] = "images/" + nom

        return True

    try:

        print(f"Traitement : {record.get('id')}")

        chemin = urlparse(url).path.lower()

        # PDF
        if chemin.endswith(".pdf"):

            succes = extraire_image_pdf(
                url,
                destination
            )

        else:

            image_url = extraire_image_html(url)

            succes = False

            if image_url:

                succes = enregistrer_image(
                    image_url,
                    destination
                )

        if succes:

            record["image_url"] = "images/" + nom

            print(f"IMAGE OK : {nom}")

            return True

        print(f"IMAGE INTROUVABLE : {url}")

    except Exception as erreur:

        print(f"ERREUR : {erreur}")

    return False


# =====================================================
# PROGRAMME
# =====================================================

def main():

    if not FICHIER_JSON.exists():

        print("Fichier JSON introuvable.")

        return

    with open(
        FICHIER_JSON,
        "r",
        encoding="utf-8"
    ) as fichier:

        donnees = json.load(fichier)

    if not isinstance(donnees, list):

        print("Le JSON doit contenir une liste.")

        return

    total = len(donnees)

    reussies = 0

    for index, record in enumerate(donnees, 1):

        if not isinstance(record, dict):
            continue

        print(f"\n[{index}/{total}]")

        if traiter_enregistrement(record):
            reussies += 1

    # Sauvegarde JSON
    fichier_temporaire = FICHIER_JSON.with_suffix(".tmp")

    with open(
        fichier_temporaire,
        "w",
        encoding="utf-8"
    ) as fichier:

        json.dump(
            donnees,
            fichier,
            ensure_ascii=False,
            indent=2
        )

    fichier_temporaire.replace(FICHIER_JSON)

    print("\n================================")
    print("EXTRACTION TERMINÉE")
    print("================================")
    print(f"Total       : {total}")
    print(f"Images OK   : {reussies}")
    print(f"Sans image  : {total - reussies}")
    print(f"Dossier     : {DOSSIER_IMAGES}")
    print(f"JSON        : {FICHIER_JSON}")


if __name__ == "__main__":
    main()
