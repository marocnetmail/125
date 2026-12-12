
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
EXTRACTION DES IMAGES PRINCIPALES - GITHUB ACTIONS

Source : data/data_fusionnee.json
Images : images/
Sortie : data/data_fusionnee.json

Selection :
1. Open Graph
2. Twitter
3. link_rel image_src
4. Images HTML avec calcul du score

PDF :
Extraction de la premiere page en JPG.
"""

import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse
from io import BytesIO

import requests
from bs4 import BeautifulSoup
from PIL import Image
import fitz


# ==========================================
# CONFIGURATION
# ==========================================

FICHIER_JSON = Path("data/data_fusionnee.json")
DOSSIER_IMAGES = Path("images")

GITHUB_RAW = (
    "https://raw.githubusercontent.com/"
    "marocnetmail/125/main/images/"
)

TAILLE_MIN = {
    "LARGEUR": 200,
    "HAUTEUR": 200
}

MOTS_EXCLUS = [
    "icon", "logo", "avatar", "thumbnail",
    "thumb", "spacer", "pixel", "banner",
    "background"
]

TIMEOUT = 30

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
    )
}

DOSSIER_IMAGES.mkdir(parents=True, exist_ok=True)


# ==========================================
# VERIFICATION IMAGE
# ==========================================

def est_image_valide(img, url):

    if not url:
        return False

    url_min = url.lower()

    if url_min.startswith("data:image/gif"):
        return False

    alt = (img.get("alt") or "").lower()

    classes = " ".join(
        img.get("class", [])
    ).lower()

    parent_classes = ""

    if img.parent:
        parent_classes = " ".join(
            img.parent.get("class", [])
        ).lower()

    for mot in MOTS_EXCLUS:

        if (
            mot in alt or
            mot in url_min or
            mot in classes or
            mot in parent_classes
        ):
            return False

    return True


# ==========================================
# DIMENSIONS REELLES DE L'IMAGE
# ==========================================

def obtenir_dimensions(url, session):

    try:

        response = session.get(
            url,
            timeout=15
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if not content_type.startswith("image/"):
            return None

        image = Image.open(
            BytesIO(response.content)
        )

        largeur, hauteur = image.size

        if (
            largeur < TAILLE_MIN["LARGEUR"] or
            hauteur < TAILLE_MIN["HAUTEUR"]
        ):
            return None

        return {
            "largeur": largeur,
            "hauteur": hauteur
        }

    except Exception:
        return None


# ==========================================
# CALCUL DU SCORE
# ==========================================

def calculer_score_image(
    url,
    largeur,
    hauteur,
    position
):

    score = 0

    surface = largeur * hauteur

    score += surface / 10000

    score += (100 - position) / 10

    url_min = url.lower()

    if any(mot in url_min for mot in [
        "high", "large", "original"
    ]):
        score += 20

    if url_min.split("?")[0].endswith(
        (".jpg", ".jpeg", ".png")
    ):
        score += 10

    return score


# ==========================================
# EXTRACTION IMAGE PRINCIPALE
# ==========================================

def trouver_image_principale(url_page):

    session = requests.Session()

    session.headers.update(HEADERS)

    try:

        response = session.get(
            url_page,
            timeout=30
        )

        response.raise_for_status()

        # Eviter de traiter un PDF comme du HTML
        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if (
            "application/pdf" in content_type or
            urlparse(response.url).path.lower().endswith(".pdf") or
            response.content.startswith(b"%PDF")
        ):
            return None

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

    except Exception as e:

        print(f"Erreur chargement page : {e}")

        return None

    # --------------------------------------
    # 1. OG IMAGE
    # --------------------------------------

    og = soup.find(
        "meta",
        property="og:image"
    )

    if og and og.get("content"):

        image_url = urljoin(
            response.url,
            og["content"]
        )

        dimensions = obtenir_dimensions(
            image_url, session
        )

        if dimensions:

            return {
                "type": "og",
                "url": image_url,
                "source": "meta_og",
                "dimensions": dimensions
            }

    # --------------------------------------
    # 2. TWITTER IMAGE
    # --------------------------------------

    twitter = soup.find(
        "meta",
        attrs={"name": "twitter:image"}
    )

    if twitter and twitter.get("content"):

        image_url = urljoin(
            response.url,
            twitter["content"]
        )

        dimensions = obtenir_dimensions(
            image_url, session
        )

        if dimensions:

            return {
                "type": "twitter",
                "url": image_url,
                "source": "meta_twitter",
                "dimensions": dimensions
            }

    # --------------------------------------
    # 3. IMAGE SRC
    # --------------------------------------

    link_image = soup.find(
        "link",
        rel=lambda value: value and (
            "image_src" in value
            if isinstance(value, list)
            else value == "image_src"
        )
    )

    if link_image and link_image.get("href"):

        image_url = urljoin(
            response.url,
            link_image["href"]
        )

        dimensions = obtenir_dimensions(
            image_url, session
        )

        if dimensions:

            return {
                "type": "link",
                "url": image_url,
                "source": "link_rel",
                "dimensions": dimensions
            }

    # --------------------------------------
    # 4. ANALYSE DES IMAGES HTML
    # --------------------------------------

    images_valides = []

    for position, img in enumerate(
        soup.find_all("img")
    ):

        image_url = (
            img.get("src") or
            img.get("data-src") or
            img.get("data-lazy-src")
        )

        if not image_url:
            continue

        image_url = urljoin(
            response.url,
            image_url
        )

        if not est_image_valide(
            img, image_url
        ):
            continue

        dimensions = obtenir_dimensions(
            image_url, session
        )

        if not dimensions:
            continue

        largeur = dimensions["largeur"]
        hauteur = dimensions["hauteur"]

        score = calculer_score_image(
            image_url,
            largeur,
            hauteur,
            position
        )

        images_valides.append({
            "type": "html",
            "url": image_url,
            "source": "body_image",
            "dimensions": dimensions,
            "score": score,
            "position": position
        })

    # --------------------------------------
    # 5. SELECTION MEILLEURE IMAGE
    # --------------------------------------

    if images_valides:

        images_valides.sort(
            key=lambda x: x["score"],
            reverse=True
        )

        return images_valides[0]

    return None


# ==========================================
# NOM DU FICHIER
# ==========================================

def nom_image(record):

    identifiant = str(
        record.get("id", "sans_id")
    )

    identifiant = re.sub(
        r"[^a-zA-Z0-9_-]",
        "_",
        identifiant
    )

    return identifiant + "-image.jpg"


# ==========================================
# TELECHARGEMENT ET CONVERSION IMAGE
# ==========================================

def telecharger_image(image_url, destination):

    try:

        response = requests.get(
            image_url,
            headers=HEADERS,
            timeout=TIMEOUT
        )

        response.raise_for_status()

        image = Image.open(
            BytesIO(response.content)
        )

        image = image.convert("RGB")

        image.save(
            destination,
            format="JPEG",
            quality=90,
            optimize=True
        )

        return True

    except Exception as e:

        print(f"Erreur téléchargement image : {e}")

        return False


# ==========================================
# EXTRACTION PREMIERE PAGE PDF
# ==========================================

def extraire_image_pdf(url, destination):

    try:

        response = requests.get(
            url,
            headers=HEADERS,
            timeout=TIMEOUT
        )

        response.raise_for_status()

        if not response.content.startswith(b"%PDF"):
            return False

        document = fitz.open(
            stream=response.content,
            filetype="pdf"
        )

        if document.page_count == 0:
            document.close()
            return False

        page = document.load_page(0)

        pix = page.get_pixmap(
            matrix=fitz.Matrix(2, 2),
            alpha=False
        )

        image = Image.open(
            BytesIO(pix.tobytes("png"))
        ).convert("RGB")

        if (
            image.width < TAILLE_MIN["LARGEUR"] or
            image.height < TAILLE_MIN["HAUTEUR"]
        ):
            document.close()
            return False

        image.save(
            destination,
            format="JPEG",
            quality=90,
            optimize=True
        )

        document.close()

        return True

    except Exception as e:

        print(f"Erreur PDF : {e}")

        return False


# ==========================================
# TRAITEMENT ENREGISTREMENT
# ==========================================

def traiter_enregistrement(record):

    url = str(
        record.get("url", "")
    ).strip()

    if not url.startswith(("http://", "https://")):
        return "sans_url"

    nom = nom_image(record)

    destination = DOSSIER_IMAGES / nom

    # --------------------------------------
    # IMAGE DEJA TELECHARGEE
    # --------------------------------------

    if (
        destination.exists() and
        destination.stat().st_size > 0
    ):

        record["image_url"] = GITHUB_RAW + nom

        return "deja_presente"

    print(f"URL : {url}")

    # --------------------------------------
    # DETECTION PDF
    # --------------------------------------

    chemin = urlparse(url).path.lower()

    if chemin.endswith(".pdf"):

        succes = extraire_image_pdf(
            url,
            destination
        )

        if succes:

            record["image_url"] = GITHUB_RAW + nom

            print("PDF : IMAGE EXTRAITE")

            return "pdf"

        return "echec_pdf"

    # --------------------------------------
    # EXTRACTION IMAGE HTML
    # --------------------------------------

    resultat = trouver_image_principale(url)

    if not resultat:

        print("Aucune image principale trouvee")

        return "sans_image"

    print(
        f"Image selectionnee : {resultat['source']}"
    )

    print(
        f"Dimensions : {resultat['dimensions']}"
    )

    # --------------------------------------
    # TELECHARGEMENT
    # --------------------------------------

    succes = telecharger_image(
        resultat["url"],
        destination
    )

    if succes:

        record["image_url"] = GITHUB_RAW + nom

        print(f"IMAGE ENREGISTREE : {nom}")

        return "ok"

    return "echec_telechargement"


# ==========================================
# PROGRAMME PRINCIPAL
# ==========================================

def main():

    print("=" * 55)
    print("EXTRACTION DES IMAGES PRINCIPALES")
    print("=" * 55)

    if not FICHIER_JSON.exists():

        print("ERREUR : fichier JSON introuvable")

        return

    with open(
        FICHIER_JSON,
        "r",
        encoding="utf-8"
    ) as fichier:

        donnees = json.load(fichier)

    if not isinstance(donnees, list):

        print("ERREUR : le JSON doit contenir une liste")

        return

    total = len(donnees)

    statistiques = {
        "ok": 0,
        "pdf": 0,
        "deja_presente": 0,
        "sans_image": 0,
        "sans_url": 0,
        "echec_pdf": 0,
        "echec_telechargement": 0
    }

    for index, record in enumerate(donnees, 1):

        if not isinstance(record, dict):
            continue

        print("\n" + "-" * 55)

        print(
            f"[{index}/{total}] "
            f"{record.get('id', 'Sans ID')}"
        )

        resultat = traiter_enregistrement(record)

        statistiques[resultat] += 1

        time.sleep(0.2)

    # --------------------------------------
    # SAUVEGARDE JSON
    # --------------------------------------

    fichier_temp = FICHIER_JSON.with_suffix(".tmp")

    with open(
        fichier_temp,
        "w",
        encoding="utf-8"
    ) as fichier:

        json.dump(
            donnees,
            fichier,
            ensure_ascii=False,
            indent=2
        )

    fichier_temp.replace(FICHIER_JSON)

    # --------------------------------------
    # RAPPORT
    # --------------------------------------

    print("\n" + "=" * 55)

    print("RAPPORT FINAL")

    print("=" * 55)

    print(f"Total : {total}")

    for nom, valeur in statistiques.items():

        print(f"{nom} : {valeur}")

    print("=" * 55)

    print("JSON actualise :", FICHIER_JSON)

    print("Images :", DOSSIER_IMAGES)

    print("=" * 55)


if __name__ == "__main__":
    main()
