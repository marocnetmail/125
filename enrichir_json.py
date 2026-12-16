
import json
import os
import shutil
import argparse
import requests
import hashlib

from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup

# ============================================================
# CONFIGURATION
# ============================================================

FICHIERS_JSON = {
    "fusionnee": "data/data_fusionnee.json",

    "rejetes": "data/data_rejetes.json"
}

TIMEOUT = 25
TAILLE_MAX_PDF = 25 * 1024 * 1024

DOSSIER_IMAGES_PDF = "data/images_pdf"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
    )
}


# ============================================================
# VERIFICATION DES CHAMPS
# ============================================================

def champ_absent(article, champ):

    valeur = article.get(champ)

    return (
        valeur is None
        or not isinstance(valeur, str)
        or not valeur.strip()
    )


def est_url_suivi(url):

    if not isinstance(url, str):
        return False

    domaine = urlparse(url).netloc.lower()

    return (
        "email.mg.gmsveille.com" in domaine
        or "mg.gmsveille.com" in domaine
    )


# ============================================================
# FILTRAGE DES ARTICLES A TRAITER
# ============================================================

def article_a_traiter(article):

    if not isinstance(article, dict):
        return False

    img_absent = champ_absent(article, "img_url")
    url_final_absent = champ_absent(article, "url_final")

    # Image déjà présente : inutile de traiter
    if not img_absent:
        return False

    # Image absente et URL finale présente
    if not url_final_absent:
        return True

    # Les deux champs sont absents :
    # traiter uniquement si URL originale exploitable
    url = article.get("url")

    return bool(
        isinstance(url, str)
        and url.strip()
    )


# ============================================================
# RESOLUTION URL FINALE
# ============================================================

def recuperer_url_finale(url):

    try:

        reponse = requests.get(
            url,
            headers=HEADERS,
            timeout=TIMEOUT,
            allow_redirects=True,
            stream=True
        )

        url_finale = reponse.url

        reponse.close()

        if url_finale and url_finale != url:
            return url_finale

    except requests.RequestException as e:

        print(f"ERREUR REDIRECTION : {e}")

    return None


# ============================================================
# EXTRACTION IMAGE HTML
# ============================================================

def extraire_image_html(url):

    try:

        reponse = requests.get(
            url,
            headers=HEADERS,
            timeout=TIMEOUT,
            allow_redirects=True
        )

        reponse.raise_for_status()

        soup = BeautifulSoup(
            reponse.text,
            "html.parser"
        )

        # Open Graph et Twitter
        selecteurs = [
            ("property", "og:image"),
            ("property", "og:image:secure_url"),
            ("name", "twitter:image"),
            ("name", "twitter:image:src")
        ]

        for attribut, valeur in selecteurs:

            balise = soup.find(
                "meta",
                attrs={attribut: valeur}
            )

            if balise and balise.get("content"):

                return urljoin(
                    reponse.url,
                    balise["content"].strip()
                )

        # Images classiques
        for balise in soup.find_all("img"):

            image = (
                balise.get("src")
                or balise.get("data-src")
                or balise.get("data-original")
                or balise.get("data-lazy-src")
            )

            if not image or image.startswith("data:"):
                continue

            return urljoin(
                reponse.url,
                image
            )

    except requests.RequestException as e:

        print(f"ERREUR HTML : {e}")

    return None


# ============================================================
# EXTRACTION IMAGE PDF
# ============================================================

def extraire_image_pdf(url):

    try:

        import fitz

        reponse = requests.get(
            url,
            headers=HEADERS,
            timeout=TIMEOUT,
            allow_redirects=True
        )

        reponse.raise_for_status()

        if len(reponse.content) > TAILLE_MAX_PDF:
            print("PDF trop volumineux.")
            return None

        document = fitz.open(
            stream=reponse.content,
            filetype="pdf"
        )

        if document.page_count == 0:
            document.close()
            return None

        page = document[0]

        os.makedirs(
            DOSSIER_IMAGES_PDF,
            exist_ok=True
        )

        identifiant = hashlib.sha256(
            url.encode("utf-8")
        ).hexdigest()[:20]

        chemin = os.path.join(
            DOSSIER_IMAGES_PDF,
            identifiant + ".jpg"
        )

        # Génération de la miniature de la première page
        pixmap = page.get_pixmap(
            matrix=fitz.Matrix(1.5, 1.5),
            alpha=False
        )

        pixmap.save(chemin)

        document.close()

        return chemin.replace("\\", "/")

    except ImportError:

        print(
            "PyMuPDF absent : pip install pymupdf"
        )

    except Exception as e:

        print(f"ERREUR PDF : {e}")

    return None


# ============================================================
# EXTRACTION AUTOMATIQUE IMAGE
# ============================================================

def extraire_img_url(url):

    if not url:
        return None

    chemin = urlparse(url).path.lower()

    if chemin.endswith(".pdf"):
        return extraire_image_pdf(url)

    try:

        reponse = requests.get(
            url,
            headers=HEADERS,
            timeout=TIMEOUT,
            allow_redirects=True,
            stream=True
        )

        content_type = reponse.headers.get(
            "Content-Type", ""
        ).lower()

        reponse.close()

        if "application/pdf" in content_type:
            return extraire_image_pdf(url)

        return extraire_image_html(url)

    except requests.RequestException as e:

        print(f"ERREUR DETECTION : {e}")

        return None


# ============================================================
# TRAITEMENT D'UN ARTICLE
# ============================================================

def traiter_article(article):

    # Résoudre URL finale si nécessaire
    if champ_absent(article, "url_final"):

        url = article.get("url")

        if est_url_suivi(url):

            print("  Résolution URL GMS...")

            url_finale = recuperer_url_finale(url)

            if url_finale:

                article["url_final"] = url_finale

    # Extraire image si absente
    if champ_absent(article, "img_url"):

        url_source = (
            article.get("url_final")
            or article.get("url")
        )

        if url_source:

            print("  Extraction image...")

            image = extraire_img_url(url_source)

            if image:

                article["img_url"] = image

                print(f"  IMAGE AJOUTÉE : {image}")

            else:

                print("  Image introuvable.")

    # Ajouter is_traite uniquement s'il manque
    if "is_traite" not in article:
        article["is_traite"] = "oui"


# ============================================================
# ENRICHISSEMENT FICHIER
# ============================================================

def enrichir_fichier(fichier):

    print("\n===================================")
    print(f"FICHIER : {fichier}")
    print("===================================")

    if not os.path.exists(fichier):
        print("Fichier introuvable.")
        return False

    try:

        with open(fichier, "r", encoding="utf-8") as f:
            donnees = json.load(f)

    except Exception as e:

        print(f"ERREUR LECTURE : {e}")
        return False

    if isinstance(donnees, list):

        articles = donnees

    elif isinstance(donnees, dict):

        articles = donnees.get("articles", [])

    else:

        print("Structure JSON incorrecte.")
        return False

    if not isinstance(articles, list):
        return False

    # --------------------------------------------------------
    # FILTRAGE AVANT TRAITEMENT
    # --------------------------------------------------------

    candidats = [
        article
        for article in articles
        if article_a_traiter(article)
    ]

    ignores = len(articles) - len(candidats)

    print("\nFILTRAGE INITIAL")
    print("-----------------------------------")
    print(f"Total articles       : {len(articles)}")
    print(f"Articles à traiter   : {len(candidats)}")
    print(f"Articles ignorés     : {ignores}")
    print("-----------------------------------")

    # Aucun candidat : ne pas modifier le fichier
    if not candidats:

        print("Aucun enrichissement nécessaire.")
        return True

    # Sauvegarde avant modification
    try:

        shutil.copy2(
            fichier,
            fichier + ".bak"
        )

    except OSError as e:

        print(f"ERREUR SAUVEGARDE : {e}")
        return False

    # --------------------------------------------------------
    # TRAITEMENT DES SEULS CANDIDATS
    # --------------------------------------------------------

    images_ajoutees = 0
    urls_finales_ajoutees = 0
    echecs = 0

    for index, article in enumerate(candidats, start=1):

        print(
            f"\nTRAITEMENT {index}/{len(candidats)}"
        )

        ancienne_url_finale = article.get("url_final")
        ancienne_image = article.get("img_url")

        try:

            traiter_article(article)

            if not ancienne_url_finale and article.get("url_final"):
                urls_finales_ajoutees += 1

            if not ancienne_image and article.get("img_url"):
                images_ajoutees += 1

            if champ_absent(article, "img_url"):
                echecs += 1

        except Exception as e:

            print(f"ERREUR ARTICLE : {e}")
            echecs += 1

    # --------------------------------------------------------
    # ENREGISTREMENT
    # --------------------------------------------------------

    fichier_temp = fichier + ".tmp"

    try:

        with open(
            fichier_temp,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                donnees,
                f,
                ensure_ascii=False,
                indent=4
            )

        os.replace(
            fichier_temp,
            fichier
        )

    except OSError as e:

        print(f"ERREUR ENREGISTREMENT : {e}")

        if os.path.exists(fichier_temp):
            os.remove(fichier_temp)

        return False

    # --------------------------------------------------------
    # RAPPORT FINAL
    # --------------------------------------------------------

    print("\n===================================")
    print("RÉSUMÉ FINAL")
    print("===================================")

    print(f"Total articles          : {len(articles)}")
    print(f"Articles traités        : {len(candidats)}")
    print(f"Articles ignorés        : {ignores}")
    print(f"URL finales ajoutées    : {urls_finales_ajoutees}")
    print(f"Images ajoutées         : {images_ajoutees}")
    print(f"Échecs extraction       : {echecs}")

    print(f"Sauvegarde              : {fichier}.bak")

    print("STATUT : SUCCÈS")

    return True


# ============================================================
# PROGRAMME PRINCIPAL
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="Enrichissement sélectif des fichiers JSON"
    )

    parser.add_argument(
        "--option",
        choices=["tous", "fusionnee", "rejetes"],
        default="tous"
    )

    args = parser.parse_args()

    if args.option == "tous":

        fichiers = list(FICHIERS_JSON.values())

    else:

        if args.option not in FICHIERS_JSON:

            print("Fichier non configuré.")
            raise SystemExit(1)

        fichiers = [FICHIERS_JSON[args.option]]

    succes = 0

    for fichier in fichiers:

        if enrichir_fichier(fichier):
            succes += 1

    print("\n===================================")
    print("BILAN GLOBAL")
    print("===================================")

    print(f"Fichiers traités : {len(fichiers)}")
    print(f"Succès           : {succes}")
    print(f"Échecs           : {len(fichiers) - succes}")

    if succes != len(fichiers):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
