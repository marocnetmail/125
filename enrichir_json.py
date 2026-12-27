
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SMART PRESS MEDIA
ENRICHISSEMENT REEL DES FICHIERS JSON

Fichiers :
- data/data_fusionnee.json
- data/data_rejetes.json

Traitements :
1. Résolution des liens GMS.
2. Extraction des images HTML.
3. Création des miniatures PDF.
4. Conservation des données existantes.
5. Sauvegarde automatique .bak.
6. Enregistrement JSON atomique.
7. Relance possible après un échec temporaire.
"""

import os
import sys
import json
import time
import shutil
import hashlib
import argparse

from urllib.parse import urlparse, urljoin

import requests
from bs4 import BeautifulSoup


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

FICHIERS = {
    "fusionnee": os.path.join(
        BASE_DIR, "data", "data_fusionnee.json"
    ),
    "rejetes": os.path.join(
        BASE_DIR, "data", "data_rejetes.json"
    )
}

DOSSIER_IMAGES_PDF = os.path.join(
    BASE_DIR, "data", "images_pdf"
)

TIMEOUT = 30
TENTATIVES = 2
DELAI = 2
TAILLE_MAX_PDF = 25 * 1024 * 1024

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/pdf,"
        "image/webp,image/*,*/*"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"
}

SESSION = requests.Session()
SESSION.headers.update(HEADERS)

try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass


# ============================================================
# GESTION DES CHAMPS
# ============================================================

def trouver_cle(article, nom):
    """Trouve un champ sans tenir compte des majuscules."""

    if nom in article:
        return nom

    for cle in article:
        if str(cle).lower() == nom.lower():
            return cle

    return nom


def lire_champ(article, nom, defaut=None):
    cle = trouver_cle(article, nom)
    return article.get(cle, defaut)


def ecrire_champ(article, nom, valeur):
    cle = trouver_cle(article, nom)
    article[cle] = valeur


def champ_absent(article, nom):
    valeur = lire_champ(article, nom)

    return (
        valeur is None
        or not isinstance(valeur, str)
        or not valeur.strip()
    )


def url_valide(url):
    if not isinstance(url, str):
        return False

    try:
        resultat = urlparse(url.strip())

        return (
            resultat.scheme in ("http", "https")
            and bool(resultat.netloc)
        )

    except Exception:
        return False


def url_gms(url):
    if not url_valide(url):
        return False

    domaine = (urlparse(url).hostname or "").lower()

    return (
        domaine == "email.mg.gmsveille.com"
        or domaine.endswith(".email.mg.gmsveille.com")
        or domaine == "mg.gmsveille.com"
        or domaine.endswith(".mg.gmsveille.com")
    )


def url_pdf(url, content_type=""):
    return (
        urlparse(url).path.lower().endswith(".pdf")
        or "application/pdf" in (content_type or "").lower()
    )


# ============================================================
# REQUETES HTTP
# ============================================================

def telecharger(url, stream=False):

    derniere_erreur = None

    for tentative in range(1, TENTATIVES + 1):

        try:
            reponse = SESSION.get(
                url,
                timeout=TIMEOUT,
                allow_redirects=True,
                stream=stream
            )

            return reponse

        except requests.RequestException as erreur:

            derniere_erreur = erreur

            print(
                f"Erreur réseau ({tentative}/{TENTATIVES}) : "
                f"{erreur}"
            )

            if tentative < TENTATIVES:
                time.sleep(DELAI)

    if derniere_erreur:
        raise derniere_erreur

    return None


# ============================================================
# RESOLUTION DES URL GMS
# ============================================================

def resoudre_gms(url):

    if not url_gms(url):
        return None

    reponse = None

    try:

        print("Résolution du lien GMS...")

        reponse = telecharger(url, stream=True)

        if reponse is None:
            return None

        if reponse.status_code == 403:
            print("GMS : HTTP 403 - accès refusé.")
            return "HTTP_403"

        if reponse.status_code >= 400:
            print(
                f"GMS : HTTP {reponse.status_code}"
            )
            return None

        url_finale = reponse.url

        if (
            url_valide(url_finale)
            and not url_gms(url_finale)
        ):
            print("URL finale trouvée :", url_finale)
            return url_finale

        print("Aucune redirection finale exploitable.")

        return None

    except requests.RequestException as erreur:

        print("Erreur résolution GMS :", erreur)
        return None

    finally:

        if reponse is not None:
            reponse.close()


# ============================================================
# EXTRACTION IMAGE HTML
# ============================================================

def extraire_image_html(url):

    reponse = None

    try:

        print("Lecture de la page HTML :", url)

        reponse = telecharger(url)

        if reponse is None:
            return None

        if reponse.status_code >= 400:
            print(
                f"Page inaccessible : HTTP "
                f"{reponse.status_code}"
            )
            return None

        content_type = reponse.headers.get(
            "Content-Type", ""
        ).lower()

        if (
            "html" not in content_type
            and "xhtml" not in content_type
        ):
            print("Le contenu reçu n'est pas une page HTML.")
            return None

        soup = BeautifulSoup(
            reponse.text,
            "html.parser"
        )

        # Priorité aux images déclarées dans les métadonnées.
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

                image = balise["content"].strip()

                image = urljoin(reponse.url, image)

                if url_valide(image):
                    return image

        # Recherche dans les balises img.
        attributs = [
            "src",
            "data-src",
            "data-original",
            "data-lazy-src",
            "data-srcset"
        ]

        for balise in soup.find_all("img"):

            for attribut in attributs:

                valeur = balise.get(attribut)

                if not valeur:
                    continue

                image = valeur.split(",")[0].strip()
                image = image.split(" ")[0]

                if image.startswith("data:"):
                    continue

                image = urljoin(reponse.url, image)

                if url_valide(image):
                    return image

        print("Aucune image trouvée dans la page.")

        return None

    except requests.RequestException as erreur:

        print("Erreur HTTP HTML :", erreur)
        return None

    except Exception as erreur:

        print("Erreur extraction HTML :", erreur)
        return None

    finally:

        if reponse is not None:
            reponse.close()


# ============================================================
# EXTRACTION IMAGE PDF
# ============================================================

def extraire_image_pdf(url):

    try:
        import fitz

    except ImportError:

        print(
            "PyMuPDF absent. Installer avec : "
            "py -m pip install pymupdf"
        )
        return None

    reponse = None
    document = None

    try:

        print("Téléchargement du PDF :", url)

        reponse = telecharger(url)

        if reponse is None:
            return None

        if reponse.status_code >= 400:
            print(
                f"PDF inaccessible : HTTP "
                f"{reponse.status_code}"
            )
            return None

        contenu = reponse.content

        if len(contenu) > TAILLE_MAX_PDF:
            print("PDF supérieur à 25 Mo.")
            return None

        if not contenu.startswith(b"%PDF"):
            print("Le fichier reçu n'est pas un PDF.")
            return None

        document = fitz.open(
            stream=contenu,
            filetype="pdf"
        )

        if document.page_count == 0:
            return None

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

        page = document[0]

        pixmap = page.get_pixmap(
            matrix=fitz.Matrix(1.5, 1.5),
            alpha=False
        )

        pixmap.save(chemin)

        chemin_relatif = os.path.relpath(
            chemin,
            BASE_DIR
        ).replace("\\", "/")

        print("Miniature PDF créée :", chemin_relatif)

        return chemin_relatif

    except Exception as erreur:

        print("Erreur PDF :", erreur)
        return None

    finally:

        if document is not None:
            document.close()

        if reponse is not None:
            reponse.close()


# ============================================================
# EXTRACTION AUTOMATIQUE HTML / PDF
# ============================================================

def extraire_image(url):

    if not url_valide(url):
        return None

    reponse = None

    try:

        print("Identification du type de document...")

        reponse = telecharger(
            url,
            stream=True
        )

        if reponse is None:
            return None

        statut = reponse.status_code

        url_reelle = reponse.url

        content_type = reponse.headers.get(
            "Content-Type", ""
        )

        reponse.close()
        reponse = None

        if statut >= 400:
            print("Accès refusé :", statut)
            return None

        if url_pdf(url_reelle, content_type):

            print("Document PDF détecté.")

            return extraire_image_pdf(url_reelle)

        print("Page HTML détectée.")

        return extraire_image_html(url_reelle)

    except Exception as erreur:

        print("Erreur détection document :", erreur)
        return None

    finally:

        if reponse is not None:
            reponse.close()


# ============================================================
# DETERMINER LES ARTICLES A TRAITER
# ============================================================

def article_a_traiter(article, mode_rejetes=False):

    if not isinstance(article, dict):
        return False

    statut = str(
        lire_champ(article, "traite", "")
    ).strip().lower()

    if statut == "error":
        return False

    url_originale = lire_champ(article, "url")
    url_finale = lire_champ(article, "url_final")

    image_manquante = champ_absent(
        article, "img_url"
    )

    url_finale_manquante = (
        champ_absent(article, "url_final")
    )

    # Priorité à la résolution GMS.
    besoin_url = (
        url_finale_manquante
        and url_gms(url_originale)
    )

    # Extraction image possible avec une URL exploitable.
    url_extraction = (
        url_finale
        if url_valide(url_finale)
        else url_originale
    )

    besoin_image = (
        image_manquante
        and url_valide(url_extraction)
        and not (
            url_gms(url_extraction)
            and not url_valide(url_finale)
        )
    )

    # Un article rejeté déjà traité n'est ignoré que si
    # aucune opération ne reste à effectuer.
    if mode_rejetes:

        if statut == "oui" and not besoin_url:
            return False

        return besoin_url or besoin_image

    return besoin_url or besoin_image


# ============================================================
# TRAITEMENT D'UN ARTICLE
# ============================================================

def traiter_article(article, mode_rejetes=False):

    resultat = {
        "url_ajoutee": False,
        "image_ajoutee": False,
        "erreur": False,
        "403": False
    }

    url_originale = lire_champ(article, "url")
    url_finale = lire_champ(article, "url_final")

    # --------------------------------------------------------
    # 1. Résolution GMS
    # --------------------------------------------------------

    if (
        not url_valide(url_finale)
        and url_gms(url_originale)
    ):

        url_resolue = resoudre_gms(url_originale)

        if url_resolue == "HTTP_403":

            ecrire_champ(article, "traite", "error")
            ecrire_champ(
                article,
                "erreur",
                "HTTP 403 - GMS"
            )

            resultat["erreur"] = True
            resultat["403"] = True

            return resultat

        if url_resolue:

            ecrire_champ(
                article,
                "url_final",
                url_resolue
            )

            url_finale = url_resolue

            resultat["url_ajoutee"] = True

        else:

            print("URL GMS non résolue.")

            resultat["erreur"] = True

    # --------------------------------------------------------
    # 2. Extraction image
    # --------------------------------------------------------

    if champ_absent(article, "img_url"):

        if url_valide(url_finale):
            url_source = url_finale
        else:
            url_source = url_originale

        if (
            url_gms(url_source)
            and not url_valide(url_finale)
        ):

            print(
                "Extraction image suspendue : "
                "URL GMS non résolue."
            )

            resultat["erreur"] = True

        elif url_valide(url_source):

            image = extraire_image(url_source)

            if image:

                ecrire_champ(
                    article,
                    "img_url",
                    image
                )

                resultat["image_ajoutee"] = True

                print("IMAGE AJOUTÉE :", image)

            else:

                print("Extraction image échouée.")

                resultat["erreur"] = True

        else:

            print("Aucune URL exploitable.")

            resultat["erreur"] = True

    else:

        print("Image existante conservée.")

    return resultat


# ============================================================
# LECTURE JSON
# ============================================================

def charger_json(fichier):

    with open(
        fichier,
        "r",
        encoding="utf-8-sig"
    ) as f:

        donnees = json.load(f)

    if isinstance(donnees, list):

        articles = donnees

    elif isinstance(donnees, dict):

        articles = donnees.get("articles")

        if not isinstance(articles, list):

            raise ValueError(
                "La clé articles est absente "
                "ou ne contient pas une liste."
            )

    else:

        raise ValueError("Structure JSON incorrecte.")

    return donnees, articles


# ============================================================
# SAUVEGARDE JSON
# ============================================================

def sauvegarder_json(fichier, donnees):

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

            f.write("\n")
            f.flush()
            os.fsync(f.fileno())

        os.replace(
            fichier_temp,
            fichier
        )

        return True

    except Exception:

        if os.path.exists(fichier_temp):
            os.remove(fichier_temp)

        raise


# ============================================================
# TRAITEMENT COMPLET D'UN FICHIER
# ============================================================

def enrichir_fichier(fichier, mode_rejetes=False):

    print("\n")
    print("=" * 65)
    print("FICHIER :", fichier)
    print("=" * 65)

    if not os.path.isfile(fichier):

        print("FICHIER INTROUVABLE :", fichier)
        return False

    try:

        donnees, articles = charger_json(fichier)

    except Exception as erreur:

        print("ERREUR LECTURE JSON :", erreur)
        return False

    total = len(articles)

    candidats = [
        article
        for article in articles
        if article_a_traiter(
            article,
            mode_rejetes=mode_rejetes
        )
    ]

    print("\nDIAGNOSTIC")
    print("-" * 45)
    print("Total articles       :", total)
    print("Articles candidats   :", len(candidats))
    print("Articles ignorés     :", total - len(candidats))

    avec_image = sum(
        1 for a in articles
        if isinstance(a, dict)
        and not champ_absent(a, "img_url")
    )

    sans_image = sum(
        1 for a in articles
        if isinstance(a, dict)
        and champ_absent(a, "img_url")
    )

    print("Articles avec image  :", avec_image)
    print("Articles sans image  :", sans_image)

    if mode_rejetes:

        sans_url_finale = sum(
            1 for a in articles
            if isinstance(a, dict)
            and url_gms(lire_champ(a, "url"))
            and champ_absent(a, "url_final")
        )

        print(
            "GMS sans URL finale :",
            sans_url_finale
        )

    print("-" * 45)

    if not candidats:

        print("\nAUCUN ARTICLE A ENRICHIR.")
        return True

    # Sauvegarde avant toute modification.
    sauvegarde = fichier + ".bak"

    try:

        shutil.copy2(
            fichier,
            sauvegarde
        )

        print("Sauvegarde créée :", sauvegarde)

    except Exception as erreur:

        print("ERREUR SAUVEGARDE :", erreur)
        return False

    urls_ajoutees = 0
    images_ajoutees = 0
    echecs = 0
    erreurs_403 = 0
    modifications = 0

    # --------------------------------------------------------
    # TRAITEMENT REEL DES ARTICLES
    # --------------------------------------------------------

    for index, article in enumerate(candidats, start=1):

        identifiant = (
            lire_champ(article, "id", "sans_id")
            if isinstance(article, dict)
            else "invalide"
        )

        print("\n" + "=" * 55)
        print(
            f"TRAITEMENT {index}/{len(candidats)} "
            f"| ID : {identifiant}"
        )
        print("=" * 55)

        if not isinstance(article, dict):
            continue

        url_avant = lire_champ(article, "url_final")
        image_avant = lire_champ(article, "img_url")

        try:

            resultat = traiter_article(
                article,
                mode_rejetes=mode_rejetes
            )

            if resultat["url_ajoutee"]:
                urls_ajoutees += 1

            if resultat["image_ajoutee"]:
                images_ajoutees += 1

            if resultat["erreur"]:
                echecs += 1

            if resultat["403"]:
                erreurs_403 += 1

        except Exception as erreur:

            print("ERREUR ARTICLE :", erreur)

            echecs += 1

        # ----------------------------------------------------
        # STATUT DE TRAITEMENT
        # ----------------------------------------------------

        if mode_rejetes:

            statut_403 = (
                str(
                    lire_champ(article, "traite", "")
                ).lower() == "error"
            )

            if not statut_403:

                url_f = lire_champ(article, "url_final")
                url_o = lire_champ(article, "url")

                gms_en_attente = (
                    url_gms(url_o)
                    and not url_valide(url_f)
                )

                image_en_attente = (
                    champ_absent(article, "img_url")
                    and (
                        url_valide(url_f)
                        or (
                            url_valide(url_o)
                            and not url_gms(url_o)
                        )
                    )
                )

                if not gms_en_attente and not image_en_attente:

                    ecrire_champ(
                        article,
                        "traite",
                        "oui"
                    )

                else:

                    ecrire_champ(
                        article,
                        "traite",
                        "non"
                    )

        url_apres = lire_champ(article, "url_final")
        image_apres = lire_champ(article, "img_url")

        if (
            url_avant != url_apres
            or image_avant != image_apres
        ):
            modifications += 1

    # --------------------------------------------------------
    # ENREGISTREMENT
    # --------------------------------------------------------

    try:

        sauvegarder_json(
            fichier,
            donnees
        )

    except Exception as erreur:

        print("\nERREUR ENREGISTREMENT :", erreur)
        print("Sauvegarde disponible :", sauvegarde)

        return False

    # --------------------------------------------------------
    # BILAN
    # --------------------------------------------------------

    print("\n")
    print("=" * 65)
    print("BILAN FINAL")
    print("=" * 65)

    print("Total articles        :", total)
    print("Articles candidats    :", len(candidats))
    print("Articles modifiés     :", modifications)
    print("URL finales ajoutées  :", urls_ajoutees)
    print("Images ajoutées       :", images_ajoutees)
    print("Échecs                 :", echecs)
    print("Erreurs HTTP 403       :", erreurs_403)

    print("-" * 65)
    print("JSON ENREGISTRÉ :", fichier)
    print("SAUVEGARDE      :", sauvegarde)
    print("STATUT          : TERMINÉ")
    print("=" * 65)

    return True


# ============================================================
# PROGRAMME PRINCIPAL
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="SMART PRESS MEDIA - Enrichissement JSON"
    )

    parser.add_argument(
        "--option",
        choices=[
            "tous",
            "fusionnee",
            "rejetes"
        ],
        default="tous"
    )

    args = parser.parse_args()

    print("\n")
    print("=" * 65)
    print("SMART PRESS MEDIA")
    print("ENRICHISSEMENT REEL DES DONNEES JSON")
    print("=" * 65)

    print("Dossier :", BASE_DIR)
    print("Python  :", sys.version.split()[0])

    if args.option == "tous":

        fichiers = list(FICHIERS.items())

    else:

        fichiers = [
            (
                args.option,
                FICHIERS[args.option]
            )
        ]

    succes = 0
    echecs = []

    for nom, fichier in fichiers:

        print("\n")
        print("#" * 65)
        print("TRAITEMENT DU FICHIER :", nom)
        print("#" * 65)

        resultat = enrichir_fichier(
            fichier,
            mode_rejetes=(nom == "rejetes")
        )

        if resultat:
            succes += 1
        else:
            echecs.append(nom)

    print("\n")
    print("=" * 65)
    print("BILAN GLOBAL")
    print("=" * 65)

    print("Fichiers sélectionnés :", len(fichiers))
    print("Succès                :", succes)
    print("Échecs                :", len(echecs))

    if echecs:

        print("Fichiers en échec :")

        for nom in echecs:
            print("-", nom)

        print("STATUT GLOBAL : ECHEC")
        raise SystemExit(1)

    print("STATUT GLOBAL : SUCCES")
    raise SystemExit(0)


if __name__ == "__main__":
    main()
