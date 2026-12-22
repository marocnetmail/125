
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SMART PRESS MEDIA
ENRICHISSEMENT SELECTIF DES FICHIERS JSON

Fichiers :
- data/data_fusionnee.json
- data/data_rejetes.json

Fonctionnalites :
- Reconnaissance des champs majuscules/minuscules (URL/ url, ID/id).
- Resolution exclusive des liens de suivi GMS.
- Extraction des images HTML.
- Creation de miniatures pour les PDF.
- Conservation des donnees existantes.
- Traitement selectif des articles incomplets.
- Marqueur traite pour les articles rejetes.
- Sauvegarde .bak.
- Enregistrement JSON atomique.
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import time

from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

FICHIERS_JSON = {
    "fusionnee": os.path.join(
        BASE_DIR, "data", "data_fusionnee.json"
    ),
    "rejetes": os.path.join(
        BASE_DIR, "data", "data_rejetes.json"
    ),
}

DOSSIER_IMAGES_PDF = os.path.join(
    BASE_DIR, "data", "images_pdf"
)

TIMEOUT = 25
NOMBRE_TENTATIVES = 2
DELAI_ENTRE_TENTATIVES = 2

TAILLE_MAX_PDF = 25 * 1024 * 1024

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;"
        "q=0.9,image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
    "Connection": "keep-alive",
}

SESSION = requests.Session()
SESSION.headers.update(HEADERS)

try:
    sys.stdout.reconfigure(
        line_buffering=True,
        write_through=True
    )
    sys.stderr.reconfigure(
        line_buffering=True,
        write_through=True
    )
except (AttributeError, OSError):
    pass


# ============================================================
# GESTION DES NOMS DE CHAMPS
# ============================================================

ALIASES_CHAMPS = {
    "id": ["id", "ID"],
    "url": ["url", "URL"],
    "url_final": [
        "url_final",
        "URL_final",
        "urlFinal",
        "URL finale"
    ],
    "img_url": [
        "img_url",
        "IMG_URL",
        "imgUrl",
        "image_url"
    ],
    "image_brute": [
        "image_brute",
        "Image brute"
    ],
    "traite": [
        "traite",
        "Traite",
        "traité",
        "Traité"
    ],
}


def normaliser_nom_champ(nom):
    return "".join(
        caractere.lower()
        for caractere in str(nom)
        if caractere.isalnum()
    )


def obtenir_champ(article, champ):

    if not isinstance(article, dict):
        return None

    alias = ALIASES_CHAMPS.get(champ, [champ])

    noms = {
        normaliser_nom_champ(nom)
        for nom in alias
    }

    for cle, valeur in article.items():

        if normaliser_nom_champ(cle) in noms:
            return valeur

    return None


def definir_champ(article, champ, valeur):
    """
    Modifie le champ existant.
    Ne cree pas de doublon lorsque le champ existe
    sous une autre combinaison de majuscules/minuscules.
    """

    alias = ALIASES_CHAMPS.get(champ, [champ])

    noms = {
        normaliser_nom_champ(nom)
        for nom in alias
    }

    for cle in list(article.keys()):

        if normaliser_nom_champ(cle) in noms:
            article[cle] = valeur
            return

    article[champ] = valeur


def champ_absent(article, champ):

    valeur = obtenir_champ(article, champ)

    return (
        valeur is None
        or not isinstance(valeur, str)
        or not valeur.strip()
    )


# ============================================================
# VALIDATION DES URL
# ============================================================

def est_url_valide(url):

    if not isinstance(url, str) or not url.strip():
        return False

    try:

        resultat = urlparse(url.strip())

        return (
            resultat.scheme.lower() in ("http", "https")
            and bool(resultat.netloc)
            and bool(resultat.hostname)
        )

    except Exception:
        return False


def est_url_suivi(url):
    """
    Seuls les domaines de suivi GMS sont resolus.
    """

    if not est_url_valide(url):
        return False

    domaine = (
        urlparse(url.strip()).hostname or ""
    ).lower()

    domaines_autorises = (
        "email.mg.gmsveille.com",
        "mg.gmsveille.com",
    )

    return any(
        domaine == domaine_autorise
        or domaine.endswith("." + domaine_autorise)
        for domaine_autorise in domaines_autorises
    )


def est_probablement_pdf(url, content_type=""):

    chemin = urlparse(url).path.lower()

    type_contenu = (
        content_type or ""
    ).lower()

    return (
        chemin.endswith(".pdf")
        or "application/pdf" in type_contenu
    )


# ============================================================
# REQUETES HTTP
# ============================================================

def afficher_erreur_http(prefixe, erreur):

    response = getattr(erreur, "response", None)

    if response is not None and response.status_code:

        print(
            f"{prefixe} HTTP "
            f"{response.status_code} : {erreur}"
        )

    else:

        print(f"{prefixe} : {erreur}")


def requete_get(url, stream=False):

    derniere_erreur = None

    for tentative in range(1, NOMBRE_TENTATIVES + 1):

        try:

            return SESSION.get(
                url,
                timeout=TIMEOUT,
                allow_redirects=True,
                stream=stream,
            )

        except requests.RequestException as erreur:

            derniere_erreur = erreur

            if tentative < NOMBRE_TENTATIVES:

                print(
                    f"Erreur reseau "
                    f"({tentative}/{NOMBRE_TENTATIVES}). "
                    f"Nouvelle tentative..."
                )

                time.sleep(DELAI_ENTRE_TENTATIVES)

    if derniere_erreur:
        raise derniere_erreur

    return None


# ============================================================
# FILTRAGE INTELLIGENT
# ============================================================

def article_a_traiter(article, mode_rejetes=False):

    if not isinstance(article, dict):
        return False

    url_originale = obtenir_champ(article, "url")
    url_finale = obtenir_champ(article, "url_final")

    url_finale_manquante = champ_absent(
        article, "url_final"
    )

    image_manquante = champ_absent(
        article, "img_url"
    )

    # --------------------------------------------------------
    # DATA_REJETES
    # --------------------------------------------------------

    if mode_rejetes:

        # Une URL GMS non resolue reste prioritaire.
        # Le marqueur traite ne bloque jamais cette operation.

        if (
            url_finale_manquante
            and est_url_suivi(url_originale)
        ):
            return True

        deja_traite = (
            str(obtenir_champ(article, "traite") or "")
            .strip()
            .lower() == "oui"
        )

        # Une image manquante est traitee une seule fois.
        if image_manquante and not deja_traite:

            return (
                est_url_valide(url_finale)
                or est_url_valide(url_originale)
            )

        return False

    # --------------------------------------------------------
    # DATA_FUSIONNEE
    # --------------------------------------------------------

    if image_manquante:

        if (
            est_url_valide(url_finale)
            or est_url_valide(url_originale)
        ):
            return True

    if (
        url_finale_manquante
        and est_url_suivi(url_originale)
    ):
        return True

    return False


# ============================================================
# RESOLUTION URL GMS
# ============================================================

def recuperer_url_finale(url):

    if not est_url_suivi(url):
        return None

    reponse = None

    try:

        reponse = requete_get(
            url,
            stream=True
        )

        if reponse is None:
            return None

        url_finale = reponse.url
        statut = reponse.status_code

        if (
            url_finale
            and url_finale != url
            and statut < 400
            and est_url_valide(url_finale)
        ):

            print(f"URL finale resolue : {url_finale}")

            return url_finale

        if statut >= 400:

            print(
                f"Resolution GMS refusee : HTTP {statut}"
            )

    except requests.RequestException as erreur:

        afficher_erreur_http(
            "ERREUR REDIRECTION",
            erreur
        )

    finally:

        if reponse is not None:
            reponse.close()

    return None


# ============================================================
# EXTRACTION IMAGE HTML
# ============================================================

def extraire_image_html(url):

    if not est_url_valide(url):
        return None

    reponse = None

    try:

        reponse = requete_get(url)

        if reponse is None:
            return None

        if reponse.status_code >= 400:

            print(
                f"ACCES REFUSE : HTTP "
                f"{reponse.status_code}"
            )

            return None

        content_type = (
            reponse.headers.get("Content-Type", "")
            .lower()
        )

        if (
            "text/html" not in content_type
            and "application/xhtml" not in content_type
        ):

            print(
                f"Contenu non HTML : {content_type}"
            )

            return None

        soup = BeautifulSoup(
            reponse.text,
            "html.parser"
        )

        selecteurs = [
            ("property", "og:image"),
            ("property", "og:image:secure_url"),
            ("name", "twitter:image"),
            ("name", "twitter:image:src"),
        ]

        for attribut, valeur in selecteurs:

            balise = soup.find(
                "meta",
                attrs={attribut: valeur}
            )

            if balise and balise.get("content"):

                image = balise["content"].strip()

                image_finale = urljoin(
                    reponse.url,
                    image
                )

                if (
                    image
                    and not image.startswith("data:")
                    and est_url_valide(image_finale)
                ):

                    return image_finale

        attributs_image = (
            "src",
            "data-src",
            "data-original",
            "data-lazy-src",
            "data-srcset",
        )

        for balise in soup.find_all("img"):

            image = None

            for attribut in attributs_image:

                valeur = balise.get(attribut)

                if valeur:

                    image = (
                        valeur.split(",")[0]
                        .strip()
                        .split(" ")[0]
                    )

                    break

            if not image or image.startswith("data:"):
                continue

            image_finale = urljoin(
                reponse.url,
                image
            )

            if est_url_valide(image_finale):
                return image_finale

    except requests.RequestException as erreur:

        afficher_erreur_http(
            "ERREUR EXTRACTION HTML",
            erreur
        )

    except Exception as erreur:

        print(
            f"ERREUR HTML : {erreur}"
        )

    finally:

        if reponse is not None:
            reponse.close()

    return None


# ============================================================
# EXTRACTION IMAGE PDF
# ============================================================

def extraire_image_pdf(url):

    try:
        import fitz

    except ImportError:

        print(
            "PyMuPDF absent : pip install pymupdf"
        )

        return None

    reponse = None
    document = None

    try:

        reponse = requete_get(url, stream=True)

        if reponse is None:
            return None

        if reponse.status_code >= 400:

            print(
                f"PDF inaccessible : HTTP "
                f"{reponse.status_code}"
            )

            return None

        contenu = bytearray()

        for morceau in reponse.iter_content(
            chunk_size=65536
        ):

            if not morceau:
                continue

            contenu.extend(morceau)

            if len(contenu) > TAILLE_MAX_PDF:

                print(
                    "PDF trop volumineux : limite 25 Mo."
                )

                return None

        if not contenu.startswith(b"%PDF"):

            print("Le contenu recu n'est pas un PDF.")

            return None

        document = fitz.open(
            stream=bytes(contenu),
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

        print(
            f"Miniature PDF creee : {chemin}"
        )

        return os.path.relpath(
            chemin,
            BASE_DIR
        ).replace("\\", "/")

    except requests.RequestException as erreur:

        afficher_erreur_http(
            "ERREUR TELECHARGEMENT PDF",
            erreur
        )

    except Exception as erreur:

        print(
            f"ERREUR PDF : {erreur}"
        )

    finally:

        if document is not None:
            document.close()

        if reponse is not None:
            reponse.close()

    return None


# ============================================================
# DETECTION AUTOMATIQUE HTML / PDF
# ============================================================

def extraire_img_url(url):

    if not est_url_valide(url):
        return None

    reponse = None

    try:

        reponse = requete_get(
            url,
            stream=True
        )

        if reponse is None:
            return None

        statut = reponse.status_code

        content_type = (
            reponse.headers.get("Content-Type", "")
            .lower()
        )

        url_reelle = reponse.url

        reponse.close()
        reponse = None

        if statut >= 400:

            print(
                f"ACCES REFUSE : HTTP {statut} "
                f"- {url_reelle}"
            )

            return None

        if est_probablement_pdf(
            url_reelle,
            content_type
        ):

            return extraire_image_pdf(url_reelle)

        return extraire_image_html(url_reelle)

    except requests.RequestException as erreur:

        afficher_erreur_http(
            "ERREUR DETECTION",
            erreur
        )

    finally:

        if reponse is not None:
            reponse.close()

    return None


# ============================================================
# TRAITEMENT D'UN ARTICLE
# ============================================================

def traiter_article(article, mode_rejetes=False):

    if not isinstance(article, dict):

        return {
            "url_ajoutee": False,
            "image_ajoutee": False,
            "erreur": True,
        }

    url_ajoutee = False
    image_ajoutee = False
    erreur = False

    url_originale = obtenir_champ(
        article, "url"
    )

    url_finale = obtenir_champ(
        article, "url_final"
    )

    # --------------------------------------------------------
    # 1. RESOLUTION GMS UNIQUEMENT
    # --------------------------------------------------------

    if (
        not est_url_valide(url_finale)
        and est_url_suivi(url_originale)
    ):

        print("Resolution de l'URL GMS...")

        url_resolue = recuperer_url_finale(
            url_originale
        )

        if url_resolue:

            definir_champ(
                article,
                "url_final",
                url_resolue
            )

            url_finale = url_resolue

            url_ajoutee = True

        else:

            print(
                "URL finale GMS non resolue."
            )

    # --------------------------------------------------------
    # 2. EXTRACTION IMAGE
    # --------------------------------------------------------

    if champ_absent(article, "img_url"):

        url_source = (
            url_finale
            if est_url_valide(url_finale)
            else url_originale
        )

        # Ne pas relancer une requete sur le lien GMS
        # si sa resolution a echoue.

        if (
            est_url_suivi(url_source)
            and not est_url_valide(url_finale)
        ):

            print(
                "Extraction ignoree : URL GMS non resolue."
            )

            erreur = True

        elif est_url_valide(url_source):

            print(
                f"Extraction image depuis : {url_source}"
            )

            image = extraire_img_url(url_source)

            if image:

                definir_champ(
                    article,
                    "img_url",
                    image
                )

                image_ajoutee = True

                print(
                    f"IMAGE AJOUTEE : {image}"
                )

            else:

                print("Image introuvable.")

                erreur = True

        else:

            print("Aucune URL exploitable.")

            erreur = True

    return {
        "url_ajoutee": url_ajoutee,
        "image_ajoutee": image_ajoutee,
        "erreur": erreur,
    }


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
                "La cle 'articles' est absente "
                "ou ne contient pas une liste."
            )

    else:

        raise ValueError(
            "Structure JSON incorrecte."
        )

    return donnees, articles


# ============================================================
# ENREGISTREMENT JSON ATOMIQUE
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

            try:
                os.remove(fichier_temp)

            except OSError:
                pass

        raise


# ============================================================
# ENRICHISSEMENT D'UN FICHIER
# ============================================================

def enrichir_fichier(fichier, mode_rejetes=False):

    print("\n===================================")
    print(f"FICHIER : {fichier}")
    print("===================================")

    if not os.path.exists(fichier):

        print(
            f"Fichier introuvable : {fichier}"
        )

        return False

    try:

        donnees, articles = charger_json(
            fichier
        )

    except Exception as erreur:

        print(
            f"ERREUR LECTURE JSON : {erreur}"
        )

        return False

    # --------------------------------------------------------
    # FILTRAGE SELECTIF
    # --------------------------------------------------------

    candidats = [
        article
        for article in articles
        if article_a_traiter(
            article,
            mode_rejetes=mode_rejetes
        )
    ]

    ignores = len(articles) - len(candidats)

    print("\n--- FILTRAGE INTELLIGENT ---")

    print(
        f"Total dans le JSON   : {len(articles)}"
    )

    print(
        f"Articles candidats   : {len(candidats)}"
    )

    print(
        f"Articles ignores     : {ignores}"
    )

    print(
        "INFO : seuls les candidats declenchent des requetes HTTP."
    )

    if mode_rejetes:

        deja_marques = sum(
            1
            for article in articles
            if (
                isinstance(article, dict)
                and str(
                    obtenir_champ(article, "traite") or ""
                ).strip().lower() == "oui"
            )
        )

        avec_image = sum(
            1
            for article in articles
            if (
                isinstance(article, dict)
                and not champ_absent(article, "img_url")
            )
        )

        print(
            f"Deja marques traite  : {deja_marques}"
        )

        print(
            f"Avec image existante : {avec_image}"
        )

    print("----------------------------\n")

    if not candidats:

        print(
            "Aucun enrichissement necessaire."
        )

        return True

    # --------------------------------------------------------
    # SAUVEGARDE
    # --------------------------------------------------------

    sauvegarde = fichier + ".bak"

    try:

        shutil.copy2(
            fichier,
            sauvegarde
        )

        print(
            f"Sauvegarde creee : {sauvegarde}"
        )

    except OSError as erreur:

        print(
            f"ERREUR SAUVEGARDE : {erreur}"
        )

        return False

    # --------------------------------------------------------
    # COMPTEURS
    # --------------------------------------------------------

    urls_finales_ajoutees = 0
    images_ajoutees = 0
    echecs_extraction = 0
    erreurs_articles = 0

    # --------------------------------------------------------
    # TRAITEMENT DES CANDIDATS
    # --------------------------------------------------------

    for index, article in enumerate(
        candidats,
        start=1
    ):

        identifiant = (
            obtenir_champ(article, "id")
            if isinstance(article, dict)
            else "invalide"
        )

        print(
            f"\nTRAITEMENT {index}/{len(candidats)} "
            f"| ID : {identifiant}",
            flush=True
        )

        try:

            resultat = traiter_article(
                article,
                mode_rejetes=mode_rejetes
            )

            if resultat["url_ajoutee"]:
                urls_finales_ajoutees += 1

            if resultat["image_ajoutee"]:
                images_ajoutees += 1

            if resultat["erreur"]:
                echecs_extraction += 1

        except Exception as erreur:

            erreurs_articles += 1

            print(
                f"ERREUR ARTICLE : {erreur}"
            )

        finally:

            # Pour les articles rejetes :
            # une extraction image echouee ne sera pas repetee
            # automatiquement a chaque execution.
            #
            # Exception : une URL GMS encore non resolue
            # reste candidate lors du prochain lancement.

            if mode_rejetes and isinstance(article, dict):

                definir_champ(
                    article,
                    "traite",
                    "oui"
                )

    # --------------------------------------------------------
    # SAUVEGARDE FINALE
    # --------------------------------------------------------

    try:

        sauvegarder_json(
            fichier,
            donnees
        )

    except Exception as erreur:

        print(
            f"ERREUR ENREGISTREMENT : {erreur}"
        )

        print(
            f"Sauvegarde disponible : {sauvegarde}"
        )

        return False

    # --------------------------------------------------------
    # BILAN
    # --------------------------------------------------------

    print("\n===================================")
    print("RESUME FINAL")
    print("===================================")

    print(
        f"Total articles       : {len(articles)}"
    )

    print(
        f"Articles traites     : {len(candidats)}"
    )

    print(
        f"Articles ignores     : {ignores}"
    )

    print(
        f"URL finales ajoutees : {urls_finales_ajoutees}"
    )

    print(
        f"Images ajoutees      : {images_ajoutees}"
    )

    print(
        f"Echecs extraction    : {echecs_extraction}"
    )

    print(
        f"Erreurs articles     : {erreurs_articles}"
    )

    print(
        f"Sauvegarde           : {sauvegarde}"
    )

    print("STATUT : SUCCES")

    return True


# ============================================================
# PROGRAMME PRINCIPAL
# ============================================================

def main():

    print(
        "[DEMARRAGE] Script enrichir_json.py charge.",
        flush=True
    )

    print(
        f"[DOSSIER] {BASE_DIR}",
        flush=True
    )

    print(
        f"[PYTHON] {sys.version.split()[0]}",
        flush=True
    )

    parser = argparse.ArgumentParser(
        description=(
            "SMART PRESS MEDIA - "
            "Enrichissement selectif des fichiers JSON"
        )
    )

    parser.add_argument(
        "--option",
        choices=[
            "tous",
            "fusionnee",
            "rejetes"
        ],
        default="tous",
        help="Fichier a traiter (defaut : tous)"
    )

    args = parser.parse_args()

    if args.option == "tous":

        fichiers = list(
            FICHIERS_JSON.items()
        )

    else:

        fichiers = [
            (
                args.option,
                FICHIERS_JSON[args.option]
            )
        ]

    succes = 0
    echecs = []

    print("\n===================================")
    print("SMART PRESS MEDIA")
    print("ENRICHISSEMENT DES FICHIERS JSON")
    print("===================================")

    for nom, fichier in fichiers:

        print(
            f"\n>>> FICHIER : {nom}"
        )

        print(
            f">>> CHEMIN : {fichier}"
        )

        try:

            resultat = enrichir_fichier(
                fichier,
                mode_rejetes=(nom == "rejetes")
            )

            if resultat:

                succes += 1

                print(
                    f"STATUT FICHIER : SUCCES ({nom})"
                )

            else:

                echecs.append(nom)

                print(
                    f"STATUT FICHIER : ECHEC ({nom})"
                )

        except Exception as erreur:

            echecs.append(nom)

            print(
                f"ERREUR INATTENDUE ({nom}) : {erreur}"
            )

    print("\n===================================")
    print("BILAN GLOBAL")
    print("===================================")

    print(
        f"Fichiers traites : {len(fichiers)}"
    )

    print(
        f"Succes           : {succes}"
    )

    print(
        f"Echecs           : {len(echecs)}"
    )

    if echecs:

        print("\nFICHIERS EN ECHEC :")

        for nom in echecs:
            print(f"- {nom}")

        print(
            "\nSTATUT GLOBAL : ECHEC"
        )

        raise SystemExit(1)

    print(
        "\nSTATUT GLOBAL : SUCCES"
    )

    raise SystemExit(0)


if __name__ == "__main__":
    main()
