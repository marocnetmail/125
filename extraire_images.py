
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SMART PRESS MEDIA
EXTRACTION DES IMAGES PRINCIPALES - GITHUB ACTIONS

SOURCE :
    data/data_fusionnee.json

IMAGES :
    images/

SORTIE :
    data/data_fusionnee.json

EXTRACTION :
    1. Open Graph
    2. Twitter
    3. link_rel image_src
    4. Images HTML avec calcul du score
    5. Première page PDF en JPG

GESTION GMS :
    - HTTP 403 : traite = "error"
    - Un article error n'est jamais retraité.
    - Un article oui n'est jamais retraité.
    - Une erreur réseau temporaire reste réessayable.
    - Une URL GMS déjà résolue n'est pas résolue à nouveau.

SAUVEGARDE :
    - JSON atomique après chaque article.
    - Conservation des données existantes.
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
    "icon",
    "logo",
    "avatar",
    "thumbnail",
    "thumb",
    "spacer",
    "pixel",
    "banner",
    "background"
]

TIMEOUT = 30

PAUSE = 0.2

GMS_DOMAINES = {
    "email.mg.gmsveille.com",
    "mg.gmsveille.com"
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/pdf,image/avif,image/webp,*/*"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"
}

DOSSIER_IMAGES.mkdir(
    parents=True,
    exist_ok=True
)


# ==================================================
# SESSION HTTP
# ==================================================

SESSION = requests.Session()

SESSION.headers.update(HEADERS)


# ==================================================
# SAUVEGARDE JSON ATOMIQUE
# ==================================================

def sauvegarder_json(donnees):

    fichier_temp = FICHIER_JSON.with_suffix(".tmp")

    try:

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

            fichier.flush()

            import os
            os.fsync(fichier.fileno())

        fichier_temp.replace(FICHIER_JSON)

        return True

    except Exception as e:

        print(f"ERREUR SAUVEGARDE JSON : {e}")

        return False


# ==================================================
# VERIFICATION STATUT ARTICLE
# ==================================================

def article_deja_traite(record):

    statut = str(
        record.get("traite", "")
    ).strip().lower()

    if statut in ("error", "oui", "yes", "true"):

        return True

    return False


# ==================================================
# DETECTION DOMAINE GMS
# ==================================================

def est_url_gms(url):

    try:

        domaine = urlparse(url).hostname

        if not domaine:
            return False

        return domaine.lower() in GMS_DOMAINES

    except Exception:

        return False


# ==================================================
# RESOLUTION URL GMS
# ==================================================

def resoudre_url_gms(url):

    print("Resolution de l'URL GMS...")

    try:

        response = SESSION.get(
            url,
            timeout=15,
            allow_redirects=True,
            stream=True
        )

        # ------------------------------------------
        # HTTP 403 : ABANDON DEFINITIF
        # ------------------------------------------

        if response.status_code == 403:

            response.close()

            print(
                "Resolution GMS refusee : HTTP 403"
            )

            return "HTTP_403"

        response.raise_for_status()

        url_finale = response.url

        response.close()

        if not url_finale:

            print("URL finale GMS vide.")

            return None

        print("URL GMS resolue.")

        print(f"URL finale : {url_finale}")

        return url_finale

    except requests.exceptions.HTTPError as e:

        if (
            e.response is not None
            and e.response.status_code == 403
        ):

            print("Resolution GMS refusee : HTTP 403")

            return "HTTP_403"

        print(f"Erreur HTTP GMS : {e}")

        return None

    except requests.exceptions.RequestException as e:

        print(f"Erreur reseau GMS : {e}")

        return None

    except Exception as e:

        print(f"Erreur inattendue GMS : {e}")

        return None


# ==================================================
# VERIFICATION IMAGE
# ==================================================

def est_image_valide(img, url):

    if not url:
        return False

    url_min = url.lower()

    if url_min.startswith("data:image/gif"):
        return False

    alt = (
        img.get("alt") or ""
    ).lower()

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
            mot in alt
            or mot in url_min
            or mot in classes
            or mot in parent_classes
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
            "Content-Type",
            ""
        ).lower()

        if not content_type.startswith("image/"):

            return None

        image = Image.open(
            BytesIO(response.content)
        )

        largeur, hauteur = image.size

        if (
            largeur < TAILLE_MIN["LARGEUR"]
            or hauteur < TAILLE_MIN["HAUTEUR"]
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

    if any(
        mot in url_min
        for mot in ["high", "large", "original"]
    ):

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
            "Content-Type",
            ""
        ).lower()

        if (
            "application/pdf" in content_type
            or urlparse(response.url).path.lower().endswith(".pdf")
            or response.content.startswith(b"%PDF")
        ):

            return None

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

    except Exception as e:

        print(f"Erreur chargement page : {e}")

        return None

    # ------------------------------------------
    # 1. OPEN GRAPH
    # ------------------------------------------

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
            image_url,
            session
        )

        if dimensions:

            return {
                "type": "og",
                "url": image_url,
                "source": "meta_og",
                "dimensions": dimensions
            }

    # ------------------------------------------
    # 2. TWITTER
    # ------------------------------------------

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
            image_url,
            session
        )

        if dimensions:

            return {
                "type": "twitter",
                "url": image_url,
                "source": "meta_twitter",
                "dimensions": dimensions
            }

    # ------------------------------------------
    # 3. LINK IMAGE SRC
    # ------------------------------------------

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
            image_url,
            session
        )

        if dimensions:

            return {
                "type": "link",
                "url": image_url,
                "source": "link_rel",
                "dimensions": dimensions
            }

    # ------------------------------------------
    # 4. IMAGES HTML
    # ------------------------------------------

    images_valides = []

    for position, img in enumerate(
        soup.find_all("img")
    ):

        image_url = (
            img.get("src")
            or img.get("data-src")
            or img.get("data-lazy-src")
        )

        if not image_url:
            continue

        image_url = urljoin(
            response.url,
            image_url
        )

        if not est_image_valide(
            img,
            image_url
        ):

            continue

        dimensions = obtenir_dimensions(
            image_url,
            session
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

    # ------------------------------------------
    # 5. MEILLEURE IMAGE
    # ------------------------------------------

    if images_valides:

        images_valides.sort(
            key=lambda x: x["score"],
            reverse=True
        )

        return images_valides[0]

    return None


# ==================================================
# NOM DU FICHIER IMAGE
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

        response = SESSION.get(
            image_url,
            timeout=TIMEOUT
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type",
            ""
        ).lower()

        if not content_type.startswith("image/"):

            print("Le fichier recu n'est pas une image.")

            return False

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

        print(f"Erreur telechargement image : {e}")

        return False


# ==================================================
# EXTRACTION PREMIERE PAGE PDF
# ==================================================

def extraire_image_pdf(url, destination):

    try:

        response = SESSION.get(
            url,
            timeout=TIMEOUT
        )

        response.raise_for_status()

        if not response.content.startswith(b"%PDF"):

            print("Fichier PDF invalide.")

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
            image.width < TAILLE_MIN["LARGEUR"]
            or image.height < TAILLE_MIN["HAUTEUR"]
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


# ==================================================
# TRAITEMENT D'UN ENREGISTREMENT
# ==================================================

def traiter_enregistrement(record):

    # ------------------------------------------
    # 1. IGNORER LES ARTICLES DEJA TRAITES
    # ------------------------------------------

    if article_deja_traite(record):

        statut = str(
            record.get("traite", "")
        ).strip().lower()

        if statut == "error":

            print(
                "ARTICLE DEJA EN ERROR : IGNORE DEFINITIVEMENT"
            )

            return "deja_error"

        print("ARTICLE DEJA TRAITE : IGNORE")

        return "deja_traite"

    # ------------------------------------------
    # 2. VERIFIER URL
    # ------------------------------------------

    url = str(
        record.get("url", "")
    ).strip()

    if not url.startswith(("http://", "https://")):

        print("URL ABSENTE OU INVALIDE")

        return "sans_url"

    nom = nom_image(record)

    destination = DOSSIER_IMAGES / nom

    # ------------------------------------------
    # 3. IMAGE DEJA TELECHARGEE
    # ------------------------------------------

    if (
        destination.exists()
        and destination.stat().st_size > 0
    ):

        record["image_url"] = GITHUB_RAW + nom

        record["traite"] = "oui"

        print("IMAGE DEJA PRESENTE")

        return "deja_presente"

    # ------------------------------------------
    # 4. RESOLUTION GMS
    # ------------------------------------------

    if est_url_gms(url):

        # Utiliser une URL finale deja disponible
        url_finale_existante = str(
            record.get("url_final", "")
        ).strip()

        if url_finale_existante.startswith(
            ("http://", "https://")
        ):

            print("URL FINALE DEJA ENREGISTREE")

            url = url_finale_existante

        else:

            url_finale = resoudre_url_gms(url)

            # ----------------------------------
            # HTTP 403 : MARQUER ERROR
            # ----------------------------------

            if url_finale == "HTTP_403":

                record["traite"] = "error"

                record["erreur"] = "HTTP 403 - GMS"

                print(
                    "ARTICLE MARQUE ERROR : "
                    "AUCUNE NOUVELLE TENTATIVE"
                )

                return "http_403"

            # ----------------------------------
            # ERREUR TEMPORAIRE
            # ----------------------------------

            if not url_finale:

                print(
                    "URL GMS NON RESOLUE : "
                    "REESSAI POSSIBLE PLUS TARD"
                )

                return "echec_gms"

            # ----------------------------------
            # URL RESOLUE
            # ----------------------------------

            record["url_final"] = url_finale

            url = url_finale

    # ------------------------------------------
    # 5. DETECTION PDF
    # ------------------------------------------

    chemin = urlparse(url).path.lower()

    if chemin.endswith(".pdf"):

        print("DOCUMENT PDF DETECTE")

        succes = extraire_image_pdf(
            url,
            destination
        )

        if succes:

            record["image_url"] = GITHUB_RAW + nom

            record["traite"] = "oui"

            print("PDF : IMAGE EXTRAITE")

            return "pdf"

        return "echec_pdf"

    # ------------------------------------------
    # 6. EXTRACTION IMAGE HTML
    # ------------------------------------------

    print("Recherche de l'image principale...")

    resultat = trouver_image_principale(url)

    if not resultat:

        print("AUCUNE IMAGE PRINCIPALE TROUVEE")

        return "sans_image"

    print(
        f"Image selectionnee : {resultat['source']}"
    )

    print(
        f"Dimensions : {resultat['dimensions']}"
    )

    # ------------------------------------------
    # 7. TELECHARGEMENT
    # ------------------------------------------

    succes = telecharger_image(
        resultat["url"],
        destination
    )

    if succes:

        record["image_url"] = GITHUB_RAW + nom

        record["traite"] = "oui"

        print(f"IMAGE ENREGISTREE : {nom}")

        return "ok"

    return "echec_telechargement"


# ==================================================
# PROGRAMME PRINCIPAL
# ==================================================

def main():

    print("=" * 65)

    print("SMART PRESS MEDIA")

    print("EXTRACTION DES IMAGES PRINCIPALES")

    print("GESTION HTTP 403 : ABANDON DEFINITIF")

    print("=" * 65)

    # ------------------------------------------
    # VERIFICATION JSON
    # ------------------------------------------

    if not FICHIER_JSON.exists():

        print("ERREUR : FICHIER JSON INTROUVABLE")

        return

    try:

        with open(
            FICHIER_JSON,
            "r",
            encoding="utf-8"
        ) as fichier:

            donnees = json.load(fichier)

    except Exception as e:

        print(f"ERREUR LECTURE JSON : {e}")

        return

    if not isinstance(donnees, list):

        print("ERREUR : LE JSON DOIT CONTENIR UNE LISTE")

        return

    total = len(donnees)

    statistiques = {

        "ok": 0,

        "pdf": 0,

        "deja_presente": 0,

        "deja_traite": 0,

        "deja_error": 0,

        "http_403": 0,

        "sans_image": 0,

        "sans_url": 0,

        "echec_gms": 0,

        "echec_pdf": 0,

        "echec_telechargement": 0

    }

    erreurs_execution = 0

    # ------------------------------------------
    # BOUCLE PRINCIPALE
    # ------------------------------------------

    for index, record in enumerate(donnees, 1):

        if not isinstance(record, dict):

            continue

        print("\n" + "=" * 65)

        print(
            f"TRAITEMENT {index}/{total} | "
            f"ID : {record.get('id', 'Sans ID')}"
        )

        print("=" * 65)

        try:

            resultat = traiter_enregistrement(record)

            if resultat in statistiques:

                statistiques[resultat] += 1

            else:

                print(
                    f"STATUT NON REPERTORIE : {resultat}"
                )

                erreurs_execution += 1

        except Exception as e:

            print(f"ERREUR ARTICLE : {e}")

            erreurs_execution += 1

        # --------------------------------------
        # SAUVEGARDE APRES CHAQUE ARTICLE
        # --------------------------------------

        if not sauvegarder_json(donnees):

            print(
                "ATTENTION : ECHEC SAUVEGARDE JSON"
            )

            print(
                "ARRET POUR EVITER LA PERTE DES DONNEES"
            )

            return

        time.sleep(PAUSE)

    # ------------------------------------------
    # RAPPORT FINAL
    # ------------------------------------------

    print("\n")

    print("=" * 65)

    print("RAPPORT FINAL - EXTRACTION IMAGES")

    print("=" * 65)

    print(f"TOTAL ARTICLES : {total}")

    for nom, valeur in statistiques.items():

        print(f"{nom} : {valeur}")

    print(
        f"erreurs_execution : {erreurs_execution}"
    )

    print("-" * 65)

    print(
        "ARTICLES HTTP 403 : "
        f"{statistiques['http_403']}"
    )

    print(
        "ARTICLES DEJA ERROR IGNORES : "
        f"{statistiques['deja_error']}"
    )

    print(
        "ARTICLES DEJA TRAITES IGNORES : "
        f"{statistiques['deja_traite']}"
    )

    print("=" * 65)

    print("JSON ACTUALISE :", FICHIER_JSON)

    print("DOSSIER IMAGES :", DOSSIER_IMAGES)

    print("=" * 65)

    print("TRAITEMENT TERMINE")


# ==================================================
# DEMARRAGE
# ==================================================

if __name__ == "__main__":

    main()
