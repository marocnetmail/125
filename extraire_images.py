```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SMART PRESS MEDIA
EXTRACTION DES IMAGES PRINCIPALES

FICHIERS TRAITES :
    - data/data_fusionnee.json
    - data/data_rejetes.json

IMAGES :
    - images/

SORTIE :
    - Mise à jour des deux fichiers JSON

SELECTION :
    1. Open Graph
    2. Twitter
    3. link_rel image_src
    4. Images HTML avec calcul du score

PDF :
    Extraction de la première page en JPG.

IMPORTANT :
    - Ne remplace jamais une image déjà présente.
    - Ne modifie pas les autres champs JSON.
    - Utilise un nom d'image basé sur l'ID.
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


# ==================================================
# CONFIGURATION
# ==================================================

FICHIERS_JSON = [
    Path("data/data_fusionnee.json"),
    Path("data/data_rejetes.json")
]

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


# ==================================================
# STATISTIQUES
# ==================================================

def nouvelles_statistiques():

    return {
        "total": 0,
        "ok": 0,
        "pdf": 0,
        "deja_presente": 0,
        "sans_image": 0,
        "sans_url": 0,
        "echec_pdf": 0,
        "echec_telechargement": 0,
        "erreur": 0
    }


# ==================================================
# VERIFICATION IMAGE
# ==================================================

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


# ==================================================
# DIMENSIONS REELLES DE L'IMAGE
# ==================================================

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


# ==================================================
# CALCUL DU SCORE
# ==================================================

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


# ==================================================
# EXTRACTION IMAGE PRINCIPALE
# ==================================================

def trouver_image_principale(url_page):

    session = requests.Session()
    session.headers.update(HEADERS)

    try:

        response = session.get(
            url_page,
            timeout=TIMEOUT
        )

        response.raise_for_status()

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

    # 1. OPEN GRAPH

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

    # 2. TWITTER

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

    # 3. IMAGE_SRC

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

    # 4. IMAGES HTML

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

        if not est_image_valide(img, image_url):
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

    # 5. MEILLEURE IMAGE

    if images_valides:

        images_valides.sort(
            key=lambda x: x["score"],
            reverse=True
        )

        return images_valides[0]

    return None


# ==================================================
# NOM DU FICHIER
# ==================================================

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


# ==================================================
# TELECHARGEMENT IMAGE
# ==================================================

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


# ==================================================
# EXTRACTION PREMIERE PAGE PDF
# ==================================================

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

        try:

            if document.page_count == 0:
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
                return False

            image.save(
                destination,
                format="JPEG",
                quality=90,
                optimize=True
            )

            return True

        finally:

            document.close()

    except Exception as e:

        print(f"Erreur PDF : {e}")

        return False


# ==================================================
# TRAITEMENT ENREGISTREMENT
# ==================================================

def traiter_enregistrement(record):

    url = str(
        record.get("url", "")
    ).strip()

    if not url.startswith(("http://", "https://")):
        return "sans_url"

    nom = nom_image(record)

    destination = DOSSIER_IMAGES / nom

    # IMAGE DEJA TELECHARGEE

    if (
        destination.exists() and
        destination.stat().st_size > 0
    ):

        record["image_url"] = GITHUB_RAW + nom

        return "deja_presente"

    print(f"URL : {url}")

    # DETECTION PDF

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

    # EXTRACTION HTML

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

    # TELECHARGEMENT

    succes = telecharger_image(
        resultat["url"],
        destination
    )

    if succes:

        record["image_url"] = GITHUB_RAW + nom

        print(f"IMAGE ENREGISTREE : {nom}")

        return "ok"

    return "echec_telechargement"


# ==================================================
# SAUVEGARDE JSON SECURISEE
# ==================================================

def sauvegarder_json(fichier, donnees):

    fichier_temp = fichier.with_suffix(
        fichier.suffix + ".tmp"
    )

    with open(
        fichier_temp,
        "w",
        encoding="utf-8"
    ) as sortie:

        json.dump(
            donnees,
            sortie,
            ensure_ascii=False,
            indent=2
        )

    fichier_temp.replace(fichier)

    print(f"JSON actualise : {fichier}")


# ==================================================
# TRAITEMENT D'UN FICHIER JSON
# ==================================================

def traiter_fichier_json(fichier_json):

    print("\n" + "=" * 65)
    print(f"TRAITEMENT : {fichier_json}")
    print("=" * 65)

    statistiques = nouvelles_statistiques()

    if not fichier_json.exists():

        print(f"ATTENTION : fichier introuvable : {fichier_json}")

        statistiques["erreur"] += 1

        return statistiques

    try:

        with open(
            fichier_json,
            "r",
            encoding="utf-8"
        ) as fichier:

            donnees = json.load(fichier)

    except Exception as e:

        print(f"ERREUR LECTURE JSON : {e}")

        statistiques["erreur"] += 1

        return statistiques

    if not isinstance(donnees, list):

        print("ERREUR : le JSON doit contenir une liste")

        statistiques["erreur"] += 1

        return statistiques

    total = len(donnees)

    statistiques["total"] = total

    print(f"Articles : {total}")

    for index, record in enumerate(donnees, 1):

        if not isinstance(record, dict):
            continue

        print("\n" + "-" * 65)

        print(
            f"[{index}/{total}] "
            f"ID : {record.get('id', 'Sans ID')}"
        )

        try:

            resultat = traiter_enregistrement(record)

            statistiques[resultat] += 1

        except Exception as e:

            print(f"ERREUR ARTICLE : {e}")

            statistiques["erreur"] += 1

        # Sauvegarde périodique pour limiter les pertes
        # en cas d'interruption de GitHub Actions.

        if index % 50 == 0:

            sauvegarder_json(
                fichier_json,
                donnees
            )

        time.sleep(0.2)

    # SAUVEGARDE FINALE

    sauvegarder_json(
        fichier_json,
        donnees
    )

    # RAPPORT

    print("\n" + "=" * 65)
    print(f"RAPPORT : {fichier_json}")
    print("=" * 65)

    for nom, valeur in statistiques.items():

        print(f"{nom} : {valeur}")

    print("=" * 65)

    return statistiques


# ==================================================
# PROGRAMME PRINCIPAL
# ==================================================

def main():

    print("\n" + "=" * 65)
    print("SMART PRESS MEDIA")
    print("EXTRACTION DES IMAGES PRINCIPALES")
    print("=" * 65)

    print("\nFICHIERS A TRAITER :")

    for fichier in FICHIERS_JSON:
        print(f" - {fichier}")

    print(f"\nDOSSIER IMAGES : {DOSSIER_IMAGES}")

    statistiques_globales = nouvelles_statistiques()

    # TRAITEMENT DES DEUX FICHIERS

    for fichier_json in FICHIERS_JSON:

        statistiques = traiter_fichier_json(
            fichier_json
        )

        for cle, valeur in statistiques.items():

            statistiques_globales[cle] += valeur

    # RAPPORT GLOBAL

    print("\n" + "=" * 65)
    print("RAPPORT GLOBAL - SMART PRESS MEDIA")
    print("=" * 65)

    print("\nFICHIERS TRAITES :")

    for fichier in FICHIERS_JSON:
        print(f" - {fichier}")

    print("\nSTATISTIQUES GLOBALES :")

    for nom, valeur in statistiques_globales.items():

        print(f"{nom} : {valeur}")

    print("\nDOSSIER DES IMAGES :", DOSSIER_IMAGES)

    print("=" * 65)
    print("TRAITEMENT TERMINE")
    print("=" * 65)


if __name__ == "__main__":
    main()
```
