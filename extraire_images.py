```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SMART PRESS MEDIA
EXTRACTION DES IMAGES PRINCIPALES

FICHIERS TRAITES :
    - data/data_fusionnee.json
    - data/data_rejetes.json

DOSSIER IMAGES :
    - images/

SORTIE :
    - images/{ID}-image.jpg
    - Ajout de l'URL dans le champ img_url

REGLES :
    - Ne remplace jamais img_url ou image_url déjà renseigné.
    - Ne modifie aucun autre champ JSON.
    - Conserve les champs existants, y compris image_brute.
    - Détecte les PDF même sans extension .pdf.
    - Sélectionne les images selon l'ordre :
        1. Open Graph
        2. Twitter
        3. link rel=image_src
        4. Images HTML avec calcul du score
    - Extrait la première page des PDF en JPG.
    - Sauvegarde les JSON périodiquement.
    - Ne sauvegarde un JSON que s'il a été modifié.
"""

import hashlib
import json
import re
import time

from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from PIL import Image, UnidentifiedImageError
import fitz


# ============================================================
# CONFIGURATION
# ============================================================

FICHIERS_JSON = [
    Path("data/data_fusionnee.json"),
    Path("data/data_rejetes.json"),
]

DOSSIER_IMAGES = Path("images")

GITHUB_RAW = (
    "https://raw.githubusercontent.com/"
    "marocnetmail/125/main/images/"
)

# Champ dans lequel enregistrer l'URL de l'image téléchargée.
# Pour conserver le format utilisé par Smart Press Media :
CHAMP_IMAGE_SORTIE = "img_url"

# Champs qui indiquent qu'une image finale existe déjà.
# Si l'un de ces champs est renseigné, l'article est ignoré.
CHAMPS_IMAGE_EXISTANTS = (
    "img_url",
    "image_url",
)

TAILLE_MIN = {
    "LARGEUR": 200,
    "HAUTEUR": 200,
}

TAILLE_MAX_PDF = 25 * 1024 * 1024

MOTS_EXCLUS = [
    "icon",
    "logo",
    "avatar",
    "thumbnail",
    "thumb",
    "spacer",
    "pixel",
    "banner",
    "background",
]

TIMEOUT = 30
PAUSE_ENTRE_ARTICLES = 0.2
SAUVEGARDE_INTERVALLE = 50

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
}

DOSSIER_IMAGES.mkdir(
    parents=True,
    exist_ok=True,
)


# ============================================================
# STATISTIQUES
# ============================================================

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
        "erreur": 0,
    }


# ============================================================
# SESSION HTTP
# ============================================================

def creer_session():

    session = requests.Session()
    session.headers.update(HEADERS)

    return session


# ============================================================
# VERIFICATION DES CHAMPS IMAGE
# ============================================================

def image_deja_presente(record):

    for champ in CHAMPS_IMAGE_EXISTANTS:

        valeur = record.get(champ)

        if valeur is not None and str(valeur).strip():
            return True

    return False


# ============================================================
# VERIFICATION DES URLS
# ============================================================

def url_valide(url):

    if not url:
        return False

    try:

        resultat = urlparse(str(url).strip())

        return resultat.scheme in ("http", "https") and bool(
            resultat.netloc
        )

    except Exception:
        return False


# ============================================================
# VERIFICATION DES IMAGES HTML
# ============================================================

def est_image_valide(img, url):

    if not url:
        return False

    url_min = url.lower()

    if url_min.startswith("data:image/"):
        return False

    if url_min.startswith("blob:"):
        return False

    alt = str(
        img.get("alt", "")
    ).lower()

    classes = img.get("class", [])

    if isinstance(classes, list):
        classes = " ".join(classes)

    classes = str(classes).lower()

    parent_classes = ""

    if img.parent:

        parent_classes = img.parent.get("class", [])

        if isinstance(parent_classes, list):
            parent_classes = " ".join(parent_classes)

        parent_classes = str(parent_classes).lower()

    for mot in MOTS_EXCLUS:

        if (
            mot in alt
            or mot in url_min
            or mot in classes
            or mot in parent_classes
        ):
            return False

    return True


# ============================================================
# TELECHARGEMENT ET VERIFICATION D'UNE IMAGE
# ============================================================

def obtenir_dimensions(url, session):

    try:

        response = session.get(
            url,
            timeout=TIMEOUT,
            stream=True,
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if not content_type.startswith("image/"):
            return None

        contenu = response.content

        if not contenu:
            return None

        with Image.open(BytesIO(contenu)) as image:

            image.verify()

        with Image.open(BytesIO(contenu)) as image:

            largeur, hauteur = image.size

        if (
            largeur < TAILLE_MIN["LARGEUR"]
            or hauteur < TAILLE_MIN["HAUTEUR"]
        ):
            return None

        return {
            "largeur": largeur,
            "hauteur": hauteur,
        }

    except Exception:
        return None


# ============================================================
# CALCUL DU SCORE IMAGE
# ============================================================

def calculer_score_image(
    url,
    largeur,
    hauteur,
    position,
):

    score = 0

    surface = largeur * hauteur

    score += surface / 10000

    score += max(0, 100 - position) / 10

    url_min = url.lower()

    if any(
        mot in url_min
        for mot in ("high", "large", "original")
    ):
        score += 20

    extension = urlparse(url).path.lower()

    if extension.endswith((".jpg", ".jpeg", ".png", ".webp")):
        score += 10

    return score


# ============================================================
# EXTRACTION D'UNE IMAGE PRINCIPALE
# ============================================================

def trouver_image_principale(url_page):

    session = creer_session()

    try:

        response = session.get(
            url_page,
            timeout=TIMEOUT,
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        # Détection PDF par le type MIME ou la signature.
        if (
            "application/pdf" in content_type
            or response.content.startswith(b"%PDF")
            or urlparse(response.url).path.lower().endswith(".pdf")
        ):

            return {
                "type": "pdf",
                "contenu": response.content,
            }

        soup = BeautifulSoup(
            response.text,
            "html.parser",
        )

    except Exception as e:

        print(f"Erreur chargement page : {e}")

        return None

    # --------------------------------------------------------
    # 1. OPEN GRAPH
    # --------------------------------------------------------

    og = soup.find(
        "meta",
        property="og:image",
    )

    if og and og.get("content"):

        image_url = urljoin(
            response.url,
            og["content"],
        )

        dimensions = obtenir_dimensions(
            image_url,
            session,
        )

        if dimensions:

            return {
                "type": "og",
                "url": image_url,
                "source": "meta_og",
                "dimensions": dimensions,
            }

    # --------------------------------------------------------
    # 2. TWITTER
    # --------------------------------------------------------

    twitter = soup.find(
        "meta",
        attrs={"name": "twitter:image"},
    )

    if twitter and twitter.get("content"):

        image_url = urljoin(
            response.url,
            twitter["content"],
        )

        dimensions = obtenir_dimensions(
            image_url,
            session,
        )

        if dimensions:

            return {
                "type": "twitter",
                "url": image_url,
                "source": "meta_twitter",
                "dimensions": dimensions,
            }

    # --------------------------------------------------------
    # 3. LINK REL IMAGE_SRC
    # --------------------------------------------------------

    link_image = soup.find(
        "link",
        rel=lambda value: (
            value
            and (
                "image_src" in value
                if isinstance(value, list)
                else value == "image_src"
            )
        ),
    )

    if link_image and link_image.get("href"):

        image_url = urljoin(
            response.url,
            link_image["href"],
        )

        dimensions = obtenir_dimensions(
            image_url,
            session,
        )

        if dimensions:

            return {
                "type": "link",
                "url": image_url,
                "source": "link_rel",
                "dimensions": dimensions,
            }

    # --------------------------------------------------------
    # 4. IMAGES HTML
    # --------------------------------------------------------

    images_valides = []

    for position, img in enumerate(soup.find_all("img")):

        image_url = (
            img.get("src")
            or img.get("data-src")
            or img.get("data-lazy-src")
            or img.get("data-original")
        )

        if not image_url:
            continue

        image_url = urljoin(
            response.url,
            image_url,
        )

        if not est_image_valide(img, image_url):
            continue

        dimensions = obtenir_dimensions(
            image_url,
            session,
        )

        if not dimensions:
            continue

        largeur = dimensions["largeur"]
        hauteur = dimensions["hauteur"]

        score = calculer_score_image(
            image_url,
            largeur,
            hauteur,
            position,
        )

        images_valides.append({
            "type": "html",
            "url": image_url,
            "source": "body_image",
            "dimensions": dimensions,
            "score": score,
            "position": position,
        })

    # --------------------------------------------------------
    # 5. SELECTION DE LA MEILLEURE IMAGE
    # --------------------------------------------------------

    if images_valides:

        images_valides.sort(
            key=lambda x: x["score"],
            reverse=True,
        )

        return images_valides[0]

    return None


# ============================================================
# NOM DU FICHIER IMAGE
# ============================================================

def nom_image(record):

    identifiant = str(
        record.get("id", "")
    ).strip()

    if not identifiant:

        url = str(
            record.get("url_final")
            or record.get("url")
            or "sans_url"
        )

        identifiant = hashlib.sha1(
            url.encode("utf-8")
        ).hexdigest()[:16]

    identifiant = re.sub(
        r"[^a-zA-Z0-9_-]",
        "_",
        identifiant,
    )

    return identifiant + "-image.jpg"


# ============================================================
# SAUVEGARDE IMAGE JPEG
# ============================================================

def sauvegarder_image_jpeg(contenu, destination):

    try:

        with Image.open(BytesIO(contenu)) as image:

            image.verify()

        with Image.open(BytesIO(contenu)) as image:

            image = image.convert("RGB")

            if (
                image.width < TAILLE_MIN["LARGEUR"]
                or image.height < TAILLE_MIN["HAUTEUR"]
            ):
                return False

            fichier_temp = destination.with_suffix(".jpg.tmp")

            image.save(
                fichier_temp,
                format="JPEG",
                quality=90,
                optimize=True,
            )

            fichier_temp.replace(destination)

        return True

    except Exception as e:

        print(f"Erreur sauvegarde image : {e}")

        return False


# ============================================================
# TELECHARGEMENT IMAGE
# ============================================================

def telecharger_image(image_url, destination):

    session = creer_session()

    try:

        response = session.get(
            image_url,
            timeout=TIMEOUT,
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if not content_type.startswith("image/"):
            return False

        return sauvegarder_image_jpeg(
            response.content,
            destination,
        )

    except Exception as e:

        print(f"Erreur téléchargement image : {e}")

        return False


# ============================================================
# EXTRACTION PDF
# ============================================================

def extraire_image_pdf_depuis_contenu(
    contenu,
    destination,
):

    try:

        if not contenu.startswith(b"%PDF"):
            return False

        if len(contenu) > TAILLE_MAX_PDF:

            print("PDF ignoré : taille supérieure à 25 Mo")

            return False

        document = fitz.open(
            stream=contenu,
            filetype="pdf",
        )

        try:

            if document.page_count == 0:
                return False

            page = document.load_page(0)

            pix = page.get_pixmap(
                matrix=fitz.Matrix(2, 2),
                alpha=False,
            )

            contenu_image = pix.tobytes("png")

            return sauvegarder_image_jpeg(
                contenu_image,
                destination,
            )

        finally:

            document.close()

    except Exception as e:

        print(f"Erreur PDF : {e}")

        return False


# ============================================================
# EXTRACTION PDF PAR URL
# ============================================================

def extraire_image_pdf(url, destination):

    try:

        session = creer_session()

        response = session.get(
            url,
            timeout=TIMEOUT,
        )

        response.raise_for_status()

        return extraire_image_pdf_depuis_contenu(
            response.content,
            destination,
        )

    except Exception as e:

        print(f"Erreur téléchargement PDF : {e}")

        return False


# ============================================================
# TRAITEMENT D'UN ARTICLE
# ============================================================

def traiter_enregistrement(record):

    # Ne jamais remplacer une image déjà renseignée.
    if image_deja_presente(record):

        print("Image déjà présente : article ignoré")

        return "deja_presente"

    # Priorité à url_final si disponible.
    url = str(
        record.get("url_final")
        or record.get("url")
        or ""
    ).strip()

    if not url_valide(url):

        print("Aucune URL valide")

        return "sans_url"

    nom = nom_image(record)

    destination = DOSSIER_IMAGES / nom

    # --------------------------------------------------------
    # IMAGE DÉJÀ TÉLÉCHARGÉE DANS LE DOSSIER
    # --------------------------------------------------------

    if (
        destination.exists()
        and destination.stat().st_size > 0
    ):

        print("Image locale déjà disponible")

        record[CHAMP_IMAGE_SORTIE] = GITHUB_RAW + nom

        return "deja_presente"

    print(f"URL : {url}")

    # --------------------------------------------------------
    # DÉTECTION PDF PAR EXTENSION
    # --------------------------------------------------------

    chemin = urlparse(url).path.lower()

    if chemin.endswith(".pdf"):

        succes = extraire_image_pdf(
            url,
            destination,
        )

        if succes:

            record[CHAMP_IMAGE_SORTIE] = GITHUB_RAW + nom

            print("PDF : première page extraite")

            return "pdf"

        return "echec_pdf"

    # --------------------------------------------------------
    # EXTRACTION HTML OU DÉTECTION PDF SANS EXTENSION
    # --------------------------------------------------------

    resultat = trouver_image_principale(url)

    if not resultat:

        print("Aucune image principale trouvée")

        return "sans_image"

    # --------------------------------------------------------
    # PDF DÉTECTÉ PAR SON CONTENU
    # --------------------------------------------------------

    if resultat["type"] == "pdf":

        succes = extraire_image_pdf_depuis_contenu(
            resultat["contenu"],
            destination,
        )

        if succes:

            record[CHAMP_IMAGE_SORTIE] = GITHUB_RAW + nom

            print("PDF : première page extraite")

            return "pdf"

        return "echec_pdf"

    # --------------------------------------------------------
    # IMAGE HTML TROUVÉE
    # --------------------------------------------------------

    print(
        f"Image sélectionnée : {resultat['source']}"
    )

    print(
        f"Dimensions : {resultat['dimensions']}"
    )

    succes = telecharger_image(
        resultat["url"],
        destination,
    )

    if succes:

        record[CHAMP_IMAGE_SORTIE] = GITHUB_RAW + nom

        print(f"IMAGE ENREGISTRÉE : {nom}")

        return "ok"

    return "echec_telechargement"


# ============================================================
# SAUVEGARDE JSON SÉCURISÉE
# ============================================================

def sauvegarder_json(fichier, donnees):

    fichier_temp = fichier.with_suffix(
        fichier.suffix + ".tmp"
    )

    try:

        with open(
            fichier_temp,
            "w",
            encoding="utf-8",
        ) as sortie:

            json.dump(
                donnees,
                sortie,
                ensure_ascii=False,
                indent=2,
            )

        fichier_temp.replace(fichier)

        print(f"JSON actualisé : {fichier}")

        return True

    except Exception as e:

        print(f"ERREUR SAUVEGARDE JSON : {e}")

        if fichier_temp.exists():
            fichier_temp.unlink()

        return False


# ============================================================
# TRAITEMENT D'UN FICHIER JSON
# ============================================================

def traiter_fichier_json(fichier_json):

    print("\n" + "=" * 65)
    print(f"TRAITEMENT : {fichier_json}")
    print("=" * 65)

    statistiques = nouvelles_statistiques()

    if not fichier_json.exists():

        print(
            f"ATTENTION : fichier introuvable : {fichier_json}"
        )

        statistiques["erreur"] += 1

        return statistiques

    try:

        with open(
            fichier_json,
            "r",
            encoding="utf-8",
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

    fichier_modifie = False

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

            if resultat in ("ok", "pdf"):
                fichier_modifie = True

            # Une image locale préexistante peut être réutilisée.
            if (
                resultat == "deja_presente"
                and record.get(CHAMP_IMAGE_SORTIE)
                and not image_deja_presente(record)
            ):
                fichier_modifie = True

        except Exception as e:

            print(f"ERREUR ARTICLE : {e}")

            statistiques["erreur"] += 1

        # Sauvegarde périodique uniquement si nécessaire.
        if (
            index % SAUVEGARDE_INTERVALLE == 0
            and fichier_modifie
        ):

            if sauvegarder_json(
                fichier_json,
                donnees,
            ):
                fichier_modifie = False

        time.sleep(PAUSE_ENTRE_ARTICLES)

    # Sauvegarde finale uniquement si des articles ont changé.
    if fichier_modifie:

        sauvegarder_json(
            fichier_json,
            donnees,
        )

    else:

        print("\nAucune modification JSON nécessaire.")

    # --------------------------------------------------------
    # RAPPORT
    # --------------------------------------------------------

    print("\n" + "=" * 65)
    print(f"RAPPORT : {fichier_json}")
    print("=" * 65)

    for nom, valeur in statistiques.items():

        print(f"{nom} : {valeur}")

    print("=" * 65)

    return statistiques


# ============================================================
# PROGRAMME PRINCIPAL
# ============================================================

def main():

    print("\n" + "=" * 65)
    print("SMART PRESS MEDIA")
    print("EXTRACTION DES IMAGES PRINCIPALES")
    print("=" * 65)

    print("\nFICHIERS À TRAITER :")

    for fichier in FICHIERS_JSON:
        print(f" - {fichier}")

    print(f"\nDOSSIER IMAGES : {DOSSIER_IMAGES}")

    statistiques_globales = nouvelles_statistiques()

    # --------------------------------------------------------
    # TRAITEMENT DES DEUX FICHIERS
    # --------------------------------------------------------

    for fichier_json in FICHIERS_JSON:

        statistiques = traiter_fichier_json(
            fichier_json
        )

        for cle, valeur in statistiques.items():

            statistiques_globales[cle] += valeur

    # --------------------------------------------------------
    # RAPPORT GLOBAL
    # --------------------------------------------------------

    print("\n" + "=" * 65)
    print("RAPPORT GLOBAL - SMART PRESS MEDIA")
    print("=" * 65)

    print("\nFICHIERS TRAITÉS :")

    for fichier in FICHIERS_JSON:
        print(f" - {fichier}")

    print("\nSTATISTIQUES GLOBALES :")

    for nom, valeur in statistiques_globales.items():

        print(f"{nom} : {valeur}")

    print("\nDOSSIER DES IMAGES :", DOSSIER_IMAGES)

    print("=" * 65)
    print("TRAITEMENT TERMINÉ")
    print("=" * 65)


if __name__ == "__main__":
    main()
```
