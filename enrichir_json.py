#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SMART PRESS MEDIA — ENRICHISSEMENT DES FICHIERS JSON

Fichiers traités :
  - data/data_fusionnee.json
  - data/data_rejetes.json

Règles :
  - Ne remplace jamais une valeur déjà présente.
  - Résout url_final uniquement pour les URL de suivi GMS.
  - Recherche img_url uniquement lorsque ce champ est vide.
  - Une erreur HTTP (403, 404, etc.) sur un média n'interrompt pas
    le traitement des autres articles.
  - Sauvegarde le JSON original dans un fichier .bak avant modification.
  - Enregistre le JSON de manière atomique (fichier temporaire + os.replace).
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

FICHIERS_JSON = {
    "fusionnee": "data/data_fusionnee.json",
    "rejetes": "data/data_rejetes.json",
}

TIMEOUT = 25
NOMBRE_TENTATIVES = 2
DELAI_ENTRE_TENTATIVES = 2
TAILLE_MAX_PDF = 25 * 1024 * 1024
DOSSIER_IMAGES_PDF = "data/images_pdf"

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


# ============================================================
# OUTILS GENERAUX
# ============================================================

def champ_absent(article, champ):
    """Retourne True si le champ est absent, vide ou non textuel."""
    valeur = article.get(champ)

    return (
        valeur is None
        or not isinstance(valeur, str)
        or not valeur.strip()
    )


def est_url_valide(url):
    if not isinstance(url, str) or not url.strip():
        return False

    try:
        resultat = urlparse(url.strip())
        return resultat.scheme in ("http", "https") and bool(resultat.netloc)
    except Exception:
        return False


def est_url_suivi(url):
    """Détecte exclusivement les domaines de suivi GMS autorisés."""
    if not est_url_valide(url):
        return False

    domaine = (urlparse(url).hostname or "").lower()

    return (
        domaine == "email.mg.gmsveille.com"
        or domaine.endswith(".email.mg.gmsveille.com")
        or domaine == "mg.gmsveille.com"
        or domaine.endswith(".mg.gmsveille.com")
    )


def est_probablement_pdf(url, content_type=""):
    chemin = urlparse(url).path.lower()
    type_contenu = (content_type or "").lower()

    return chemin.endswith(".pdf") or "application/pdf" in type_contenu


def afficher_erreur_http(prefixe, erreur):
    """Affiche une erreur réseau sans arrêter le programme."""
    response = getattr(erreur, "response", None)

    if response is not None and response.status_code:
        print(f"{prefixe} HTTP {response.status_code} : {erreur}")
    else:
        print(f"{prefixe} : {erreur}")


def requete_get(url, stream=False):
    """GET avec quelques tentatives en cas d'erreur réseau temporaire."""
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
                    f"  Réseau indisponible "
                    f"(tentative {tentative}/{NOMBRE_TENTATIVES}). "
                    f"Nouvel essai..."
                )
                time.sleep(DELAI_ENTRE_TENTATIVES)

    if derniere_erreur:
        raise derniere_erreur

    return None


# ============================================================
# FILTRAGE DES ARTICLES
# ============================================================

def article_a_traiter(article):
    if not isinstance(article, dict):
        return False

    image_absente = champ_absent(article, "img_url")
    url_finale_absente = champ_absent(article, "url_final")
    url_originale = article.get("url")

    # Une image manquante nécessite une tentative d'extraction.
    if image_absente and est_url_valide(
        article.get("url_final") or url_originale
    ):
        return True

    # Une URL finale manquante ne doit être résolue que pour GMS.
    if (
        url_finale_absente
        and est_url_suivi(url_originale)
    ):
        return True

    return False


# ============================================================
# RESOLUTION URL FINALE GMS
# ============================================================

def recuperer_url_finale(url):
    """
    Résout une URL de suivi GMS.
    N'enregistre pas l'URL si la redirection n'a pas réellement changé.
    """
    if not est_url_suivi(url):
        return None

    reponse = None

    try:
        reponse = requete_get(url, stream=True)

        if reponse is None:
            return None

        url_finale = reponse.url
        statut = reponse.status_code

        # Une redirection peut aboutir à une page qui refuse ensuite
        # l'accès. L'URL résolue reste néanmoins exploitable si elle a changé.
        if url_finale and url_finale != url:
            print(f"  URL finale résolue : {url_finale}")
            return url_finale

        if statut >= 400:
            print(f"  Résolution GMS refusée : HTTP {statut}")

    except requests.RequestException as erreur:
        afficher_erreur_http("  ERREUR REDIRECTION", erreur)

    finally:
        if reponse is not None:
            reponse.close()

    return None


# ============================================================
# EXTRACTION IMAGE HTML
# ============================================================

def extraire_image_html(url):
    """Extrait une image Open Graph, Twitter ou une image HTML."""
    if not est_url_valide(url):
        return None

    reponse = None

    try:
        reponse = requete_get(url, stream=False)

        if reponse is None:
            return None

        # Les médias peuvent refuser les robots (403, 401, etc.).
        # On consigne l'erreur et on passe à l'article suivant.
        if reponse.status_code >= 400:
            print(
                f"  ACCÈS MÉDIA REFUSÉ : HTTP "
                f"{reponse.status_code} — {reponse.url}"
            )
            return None

        content_type = reponse.headers.get("Content-Type", "").lower()

        if "text/html" not in content_type and "application/xhtml" not in content_type:
            print(f"  Réponse non HTML : {content_type or 'type inconnu'}")
            return None

        soup = BeautifulSoup(reponse.text, "html.parser")

        # Priorité aux métadonnées sociales.
        selecteurs = [
            ("property", "og:image"),
            ("property", "og:image:secure_url"),
            ("name", "twitter:image"),
            ("name", "twitter:image:src"),
        ]

        for attribut, valeur in selecteurs:
            balise = soup.find(
                "meta",
                attrs={attribut: valeur},
            )

            if balise and balise.get("content"):
                image = balise["content"].strip()

                if image and not image.startswith("data:"):
                    return urljoin(reponse.url, image)

        # Repli sur les images HTML.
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
                    # Pour srcset, prendre la première URL.
                    image = valeur.split(",")[0].strip().split(" ")[0]
                    break

            if not image or image.startswith("data:"):
                continue

            image_finale = urljoin(reponse.url, image)

            if est_url_valide(image_finale):
                return image_finale

    except requests.RequestException as erreur:
        afficher_erreur_http("  ERREUR HTML", erreur)

    except Exception as erreur:
        print(f"  ERREUR EXTRACTION HTML : {erreur}")

    finally:
        if reponse is not None:
            reponse.close()

    return None


# ============================================================
# EXTRACTION IMAGE PDF
# ============================================================

def extraire_image_pdf(url):
    """
    Génère une miniature JPG de la première page d'un PDF.
    Attention : le JPG est enregistré dans data/images_pdf.
    """
    try:
        import fitz
    except ImportError:
        print("  PyMuPDF absent : pip install pymupdf")
        return None

    reponse = None
    document = None

    try:
        reponse = requete_get(url, stream=False)

        if reponse is None:
            return None

        if reponse.status_code >= 400:
            print(f"  PDF inaccessible : HTTP {reponse.status_code}")
            return None

        contenu = reponse.content

        if len(contenu) > TAILLE_MAX_PDF:
            print("  PDF trop volumineux : limite de 25 Mo.")
            return None

        if not contenu.startswith(b"%PDF"):
            print("  Le contenu reçu n'est pas un PDF valide.")
            return None

        document = fitz.open(
            stream=contenu,
            filetype="pdf",
        )

        if document.page_count == 0:
            print("  PDF sans page.")
            return None

        os.makedirs(DOSSIER_IMAGES_PDF, exist_ok=True)

        identifiant = hashlib.sha256(
            url.encode("utf-8")
        ).hexdigest()[:20]

        chemin = os.path.join(
            DOSSIER_IMAGES_PDF,
            identifiant + ".jpg",
        )

        page = document[0]
        pixmap = page.get_pixmap(
            matrix=fitz.Matrix(1.5, 1.5),
            alpha=False,
        )
        pixmap.save(chemin)

        return chemin.replace("\\", "/")

    except requests.RequestException as erreur:
        afficher_erreur_http("  ERREUR TELECHARGEMENT PDF", erreur)

    except Exception as erreur:
        print(f"  ERREUR PDF : {erreur}")

    finally:
        if document is not None:
            document.close()

        if reponse is not None:
            reponse.close()

    return None


# ============================================================
# DETECTION ET EXTRACTION AUTOMATIQUE
# ============================================================

def extraire_img_url(url):
    if not est_url_valide(url):
        return None

    reponse = None

    try:
        # Détection du type MIME sans télécharger inutilement le corps.
        reponse = requete_get(url, stream=True)

        if reponse is None:
            return None

        statut = reponse.status_code
        content_type = reponse.headers.get("Content-Type", "").lower()
        url_reelle = reponse.url

        reponse.close()
        reponse = None

        if statut >= 400:
            print(f"  ACCÈS REFUSÉ : HTTP {statut} — {url_reelle}")
            return None

        if est_probablement_pdf(url_reelle, content_type):
            return extraire_image_pdf(url_reelle)

        return extraire_image_html(url_reelle)

    except requests.RequestException as erreur:
        afficher_erreur_http("  ERREUR DETECTION", erreur)
        return None

    finally:
        if reponse is not None:
            reponse.close()


# ============================================================
# TRAITEMENT D'UN ARTICLE
# ============================================================

def traiter_article(article):
    if not isinstance(article, dict):
        return {
            "url_ajoutee": False,
            "image_ajoutee": False,
            "erreur": True,
        }

    url_ajoutee = False
    image_ajoutee = False
    erreur = False

    # 1. Résoudre url_final uniquement si l'URL originale est GMS.
    if champ_absent(article, "url_final"):
        url_originale = article.get("url")

        if est_url_suivi(url_originale):
            print("  Résolution URL GMS...")

            url_finale = recuperer_url_finale(url_originale)

            if url_finale:
                article["url_final"] = url_finale
                url_ajoutee = True
            else:
                print("  URL finale non résolue.")

    # 2. Extraire l'image uniquement si img_url est vide.
    if champ_absent(article, "img_url"):
        url_source = (
            article.get("url_final")
            or article.get("url")
        )

        if est_url_valide(url_source):
            print("  Extraction image...")

            image = extraire_img_url(url_source)

            if image:
                article["img_url"] = image
                image_ajoutee = True
                print(f"  IMAGE AJOUTÉE : {image}")
            else:
                print("  Image introuvable.")
                erreur = True

        else:
            print("  Aucune URL exploitable pour rechercher une image.")
            erreur = True

    # Conserve le comportement du script initial.
    if "is_traite" not in article:
        article["is_traite"] = "oui"

    return {
        "url_ajoutee": url_ajoutee,
        "image_ajoutee": image_ajoutee,
        "erreur": erreur,
    }


# ============================================================
# LECTURE ET VALIDATION JSON
# ============================================================

def charger_json(fichier):
    with open(fichier, "r", encoding="utf-8-sig") as f:
        donnees = json.load(f)

    if isinstance(donnees, list):
        articles = donnees
        type_racine = "liste"

    elif isinstance(donnees, dict):
        articles = donnees.get("articles")

        if not isinstance(articles, list):
            raise ValueError(
                "Le JSON est un objet, mais la clé 'articles' "
                "est absente ou ne contient pas une liste."
            )

        type_racine = "objet"

    else:
        raise ValueError(
            "Structure JSON incorrecte : une liste ou un objet est attendu."
        )

    return donnees, articles, type_racine


# ============================================================
# ENREGISTREMENT SECURISE
# ============================================================

def sauvegarder_json(fichier, donnees):
    fichier_temp = fichier + ".tmp"

    try:
        with open(
            fichier_temp,
            "w",
            encoding="utf-8",
        ) as f:
            json.dump(
                donnees,
                f,
                ensure_ascii=False,
                indent=4,
            )
            f.write("\n")

        # Remplacement atomique du fichier original.
        os.replace(fichier_temp, fichier)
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

def enrichir_fichier(fichier):
    print("\n===================================")
    print(f"FICHIER : {fichier}")
    print("===================================")

    if not os.path.exists(fichier):
        print(f"ERREUR : fichier introuvable : {fichier}")
        return False

    # Lecture et validation avant toute modification.
    try:
        donnees, articles, type_racine = charger_json(fichier)

    except (OSError, json.JSONDecodeError, ValueError) as erreur:
        print(f"ERREUR LECTURE / STRUCTURE JSON : {erreur}")
        return False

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

    # Aucun candidat : le fichier est valide et rien n'est à modifier.
    if not candidats:
        print("Aucun enrichissement nécessaire.")
        print("STATUT FICHIER : SUCCÈS (aucune modification)")
        return True

    # Sauvegarde avant modification.
    sauvegarde = fichier + ".bak"

    try:
        shutil.copy2(fichier, sauvegarde)
        print(f"Sauvegarde créée : {sauvegarde}")

    except OSError as erreur:
        print(f"ERREUR SAUVEGARDE : {erreur}")
        return False

    urls_finales_ajoutees = 0
    images_ajoutees = 0
    echecs_extraction = 0
    erreurs_articles = 0

    for index, article in enumerate(candidats, start=1):
        print(f"\nTRAITEMENT {index}/{len(candidats)}")

        try:
            resultat = traiter_article(article)

            if resultat["url_ajoutee"]:
                urls_finales_ajoutees += 1

            if resultat["image_ajoutee"]:
                images_ajoutees += 1

            if resultat["erreur"]:
                echecs_extraction += 1

        except Exception as erreur:
            erreurs_articles += 1
            print(f"ERREUR ARTICLE : {erreur}")

    # Enregistrement même si certaines images n'ont pas été trouvées.
    # Une erreur d'extraction média ne doit pas annuler les autres résultats.
    try:
        sauvegarder_json(fichier, donnees)

    except Exception as erreur:
        print(f"ERREUR ENREGISTREMENT JSON : {erreur}")
        print(f"Le fichier de sauvegarde reste disponible : {sauvegarde}")
        return False

    print("\n===================================")
    print("RÉSUMÉ FINAL")
    print("===================================")
    print(f"Total articles          : {len(articles)}")
    print(f"Articles traités        : {len(candidats)}")
    print(f"Articles ignorés        : {ignores}")
    print(f"URL finales ajoutées    : {urls_finales_ajoutees}")
    print(f"Images ajoutées         : {images_ajoutees}")
    print(f"Échecs extraction       : {echecs_extraction}")
    print(f"Erreurs articles        : {erreurs_articles}")
    print(f"Sauvegarde              : {sauvegarde}")
    print("STATUT : SUCCÈS")

    return True


# ============================================================
# PROGRAMME PRINCIPAL
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="Enrichissement sélectif des fichiers JSON SMART PRESS MEDIA"
    )

    parser.add_argument(
        "--option",
        choices=["tous", "fusionnee", "rejetes"],
        default="tous",
        help="Fichier à traiter (par défaut : tous)",
    )

    args = parser.parse_args()

    if args.option == "tous":
        fichiers = list(FICHIERS_JSON.items())
    else:
        if args.option not in FICHIERS_JSON:
            print(f"ERREUR : option non configurée : {args.option}")
            raise SystemExit(1)

        fichiers = [(args.option, FICHIERS_JSON[args.option])]

    succes = 0
    echecs = []

    print("\n===================================")
    print("SMART PRESS MEDIA")
    print("ENRICHISSEMENT DES FICHIERS JSON")
    print("===================================")

    for nom, fichier in fichiers:
        print(f"\n>>> TRAITEMENT DU FICHIER : {nom}")
        print(f">>> CHEMIN : {fichier}")

        try:
            resultat = enrichir_fichier(fichier)

            if resultat:
                succes += 1
                print(f"STATUT FICHIER : SUCCÈS ({nom})")
            else:
                echecs.append(nom)
                print(f"STATUT FICHIER : ÉCHEC ({nom})")

        except Exception as erreur:
            echecs.append(nom)
            print(f"ERREUR INATTENDUE ({nom}) : {erreur}")

    print("\n===================================")
    print("BILAN GLOBAL")
    print("===================================")
    print(f"Fichiers traités : {len(fichiers)}")
    print(f"Succès           : {succes}")
    print(f"Échecs           : {len(echecs)}")

    if echecs:
        print("\nFICHIERS EN ÉCHEC :")
        for nom in echecs:
            print(f" - {nom}")

        print("\nSTATUT GLOBAL : ÉCHEC")
        raise SystemExit(1)

    print("\nSTATUT GLOBAL : SUCCÈS")
    raise SystemExit(0)


if __name__ == "__main__":
    main()
