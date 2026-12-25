
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SMART PRESS MEDIA
ENRICHISSEMENT DES FICHIERS JSON

Fichiers traités :
- data/data_fusionnee.json
- data/data_rejetes.json

Fonctionnalités :
- Résolution des URL de suivi GMS uniquement.
- Extraction des images HTML.
- Génération des miniatures PDF.
- Conservation des données existantes.
- Gestion des erreurs HTTP sans interrompre le traitement.
- Sauvegarde .bak avant modification.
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

# Sortie immédiate dans les journaux GitHub Actions.
try:
    sys.stdout.reconfigure(line_buffering=True, write_through=True)
    sys.stderr.reconfigure(line_buffering=True, write_through=True)
except (AttributeError, OSError):
    pass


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


# ============================================================
# OUTILS GENERAUX
# ============================================================

def champ_absent(article, champ):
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

        return (
            resultat.scheme in ("http", "https")
            and bool(resultat.netloc)
        )

    except Exception:
        return False


def est_url_suivi(url):
    """Détecte exclusivement les domaines de suivi GMS."""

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

    return (
        chemin.endswith(".pdf")
        or "application/pdf" in type_contenu
    )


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
                    f"Réseau indisponible "
                    f"({tentative}/{NOMBRE_TENTATIVES}). "
                    f"Nouvel essai..."
                )

                time.sleep(DELAI_ENTRE_TENTATIVES)

    if derniere_erreur:
        raise derniere_erreur

    return None


# ============================================================
# FILTRAGE
# ============================================================

def article_a_traiter(article, mode_rejetes=False):
    """Filtre les articles avant toute requête réseau.

    - Un HTTP 403 GMS marqué "error" n'est jamais retenté.
    - Dans data_rejetes, un article déjà traité ou déjà illustré est ignoré.
    - Les erreurs réseau temporaires restent candidates au prochain lancement.
    """
    if not isinstance(article, dict):
        return False

    statut_traitement = str(article.get("traite", "")).strip().lower()

    # Erreur définitive (notamment HTTP 403 GMS) : aucun nouvel essai.
    if statut_traitement == "error":
        return False

    if mode_rejetes:
        if statut_traitement == "oui":
            return False

        if not champ_absent(article, "img_url"):
            return False

        return (
            est_url_valide(article.get("url_final"))
            or est_url_valide(article.get("url"))
        )

    url_finale = article.get("url_final")
    url_originale = article.get("url")
    image_manquante = champ_absent(article, "img_url")
    url_finale_manquante = champ_absent(article, "url_final")

    if image_manquante and (
        est_url_valide(url_finale) or est_url_valide(url_originale)
    ):
        return True

    if url_finale_manquante and est_url_suivi(url_originale):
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

        reponse = requete_get(url, stream=True)

        if reponse is None:
            return None

        url_finale = reponse.url
        statut = reponse.status_code

        # HTTP 403 est considéré comme définitif pour cette URL GMS :
        # on le signale au traitement appelant pour marquer traite="error".
        if statut == 403:
            print("Résolution GMS refusée : HTTP 403 (erreur définitive).")
            return "HTTP_403"

        if (
            url_finale
            and url_finale != url
            and statut < 400
        ):
            print(f"URL finale : {url_finale}")
            return url_finale

        if statut >= 400:
            print(f"Résolution GMS refusée : HTTP {statut}")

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
                f"ACCÈS MÉDIA REFUSÉ : "
                f"HTTP {reponse.status_code}"
            )

            return None

        content_type = reponse.headers.get(
            "Content-Type", ""
        ).lower()

        if (
            "text/html" not in content_type
            and "application/xhtml" not in content_type
        ):

            print(f"Réponse non HTML : {content_type}")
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

                if (
                    image
                    and not image.startswith("data:")
                    and est_url_valide(
                        urljoin(reponse.url, image)
                    )
                ):

                    return urljoin(reponse.url, image)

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

            image_finale = urljoin(reponse.url, image)

            if est_url_valide(image_finale):
                return image_finale

    except requests.RequestException as erreur:

        afficher_erreur_http(
            "ERREUR HTML",
            erreur
        )

    except Exception as erreur:

        print(f"ERREUR EXTRACTION HTML : {erreur}")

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
            "PyMuPDF absent : "
            "pip install pymupdf"
        )

        return None

    reponse = None
    document = None

    try:

        reponse = requete_get(url)

        if reponse is None:
            return None

        if reponse.status_code >= 400:

            print(
                f"PDF inaccessible : "
                f"HTTP {reponse.status_code}"
            )

            return None

        contenu = reponse.content

        if len(contenu) > TAILLE_MAX_PDF:

            print("PDF trop volumineux : limite 25 Mo.")
            return None

        if not contenu.startswith(b"%PDF"):

            print("Contenu reçu non PDF.")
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

        print(f"Miniature PDF créée : {chemin}")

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

        print(f"ERREUR PDF : {erreur}")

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

        content_type = reponse.headers.get(
            "Content-Type", ""
        ).lower()

        url_reelle = reponse.url

        reponse.close()
        reponse = None

        if statut >= 400:

            print(
                f"ACCÈS REFUSÉ : HTTP {statut} "
                f"— {url_reelle}"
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

        return None

    finally:

        if reponse is not None:
            reponse.close()


# ============================================================
# TRAITEMENT ARTICLE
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

    url_originale = article.get("url")
    url_finale = article.get("url_final")

    # 1. Résoudre uniquement les URL de suivi GMS.
    if not est_url_valide(url_finale) and est_url_suivi(url_originale):
        print("Résolution URL GMS...")
        url_resolue = recuperer_url_finale(url_originale)

        if url_resolue == "HTTP_403":
            article["traite"] = "error"
            article["erreur"] = "HTTP 403 - GMS"
            print("Article marqué traite=error : il ne sera plus retenté.")
            return {
                "url_ajoutee": False,
                "image_ajoutee": False,
                "erreur": True,
            }

        if url_resolue:
            article["url_final"] = url_resolue
            url_finale = url_resolue
            url_ajoutee = True
        else:
            print("URL finale GMS non résolue.")

    # 2. Extraire une image seulement si img_url est vide.
    if champ_absent(article, "img_url"):
        url_source = url_finale if est_url_valide(url_finale) else url_originale

        # Si le lien GMS n'a pas été résolu, ne pas faire une deuxième
        # requête inutile sur le même lien de suivi.
        if est_url_suivi(url_source) and not est_url_valide(url_finale):
            print("Extraction ignorée : URL GMS non résolue.")
            erreur = True
        elif est_url_valide(url_source):
            print(f"Extraction image depuis : {url_source}")
            image = extraire_img_url(url_source)

            if image:
                article["img_url"] = image
                image_ajoutee = True
                print(f"IMAGE AJOUTÉE : {image}")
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
                "La clé 'articles' est absente "
                "ou ne contient pas une liste."
            )

    else:

        raise ValueError(
            "Structure JSON incorrecte."
        )

    return donnees, articles


# ============================================================
# ENREGISTREMENT ATOMIQUE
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
# ENRICHISSEMENT FICHIER
# ============================================================

def enrichir_fichier(fichier, mode_rejetes=False):

    print("\n===================================")
    print(f"FICHIER : {fichier}")
    print("===================================")

    if not os.path.exists(fichier):

        print(f"Fichier introuvable : {fichier}")
        return False

    try:

        donnees, articles = charger_json(fichier)

    except Exception as erreur:

        print(f"ERREUR LECTURE JSON : {erreur}")
        return False

    # FILTRAGE EN MÉMOIRE : seules les lignes candidates seront traitées
    # et seules elles déclencheront des requêtes HTTP.
    candidats = [
        article
        for article in articles
        if article_a_traiter(article, mode_rejetes=mode_rejetes)
    ]

    ignores = len(articles) - len(candidats)

    print("\n--- FILTRAGE INTELLIGENT ---")
    print(f"Total dans le JSON   : {len(articles)}")
    print(f"Articles candidats   : {len(candidats)}")
    print(f"Articles ignorés     : {ignores}")
    print("INFO : seuls les candidats déclenchent des requêtes HTTP.")
    if mode_rejetes:
        deja_marques = sum(
            1 for a in articles
            if isinstance(a, dict)
            and str(a.get("traite", "")).strip().lower() == "oui"
        )
        avec_image = sum(
            1 for a in articles
            if isinstance(a, dict) and not champ_absent(a, "img_url")
        )
        print(f"Déjà marqués traite  : {deja_marques}")
        print(f"Avec image existante : {avec_image}")
    print("----------------------------\n")

    if not candidats:

        print("Aucun enrichissement nécessaire.")
        return True

    sauvegarde = fichier + ".bak"

    try:

        shutil.copy2(
            fichier,
            sauvegarde
        )

        print(f"Sauvegarde créée : {sauvegarde}")

    except OSError as erreur:

        print(f"ERREUR SAUVEGARDE : {erreur}")
        return False

    urls_finales_ajoutees = 0
    images_ajoutees = 0
    echecs_extraction = 0
    erreurs_articles = 0

    for index, article in enumerate(candidats, start=1):
        identifiant = article.get("id", "sans_id") if isinstance(article, dict) else "invalide"
        print(f"\nTRAITEMENT {index}/{len(candidats)} | ID : {identifiant}", flush=True)

        try:
            resultat = traiter_article(article, mode_rejetes=mode_rejetes)

            if resultat["url_ajoutee"]:
                urls_finales_ajoutees += 1
            if resultat["image_ajoutee"]:
                images_ajoutees += 1
            if resultat["erreur"]:
                echecs_extraction += 1

        except Exception as erreur:
            erreurs_articles += 1
            print(f"ERREUR ARTICLE : {erreur}")

        finally:
            # Ne jamais écraser l'état définitif error (HTTP 403 GMS).
            # Une URL GMS non résolue pour une raison temporaire reste
            # candidate au prochain lancement : ne pas la marquer "oui".
            if mode_rejetes and isinstance(article, dict):
                statut = str(article.get("traite", "")).strip().lower()
                url_originale = article.get("url")
                url_finale = article.get("url_final")
                gms_non_resolu = (
                    est_url_suivi(url_originale)
                    and not est_url_valide(url_finale)
                )

                if statut != "error" and not gms_non_resolu:
                    article["traite"] = "oui"

    try:

        sauvegarder_json(
            fichier,
            donnees
        )

    except Exception as erreur:

        print(f"ERREUR ENREGISTREMENT : {erreur}")
        print(f"Sauvegarde disponible : {sauvegarde}")

        return False

    print("\n===================================")
    print("RÉSUMÉ FINAL")
    print("===================================")

    print(f"Total articles       : {len(articles)}")
    print(f"Articles traités     : {len(candidats)}")
    print(f"Articles ignorés     : {ignores}")
    print("INFO : seuls les candidats déclenchent des requêtes HTTP.")

    print(
        f"URL finales ajoutées : "
        f"{urls_finales_ajoutees}"
    )

    print(f"Images ajoutées      : {images_ajoutees}")
    print(f"Échecs extraction    : {echecs_extraction}")
    print(f"Erreurs articles     : {erreurs_articles}")

    print(f"Sauvegarde           : {sauvegarde}")
    print("STATUT : SUCCÈS")

    return True


# ============================================================
# PROGRAMME PRINCIPAL
# ============================================================

def main():

    print("[DÉMARRAGE] Script enrichir_json.py chargé.", flush=True)
    print(f"[DOSSIER] {BASE_DIR}", flush=True)
    print(f"[PYTHON] {sys.version.split()[0]}", flush=True)

    parser = argparse.ArgumentParser(
        description=(
            "SMART PRESS MEDIA - "
            "Enrichissement des fichiers JSON"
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
        help="Fichier à traiter (défaut : tous)"
    )

    args = parser.parse_args()

    if args.option == "tous":

        fichiers = list(FICHIERS_JSON.items())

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

        print(f"\n>>> FICHIER : {nom}")
        print(f">>> CHEMIN : {fichier}")

        try:

            resultat = enrichir_fichier(
                fichier,
                mode_rejetes=(nom == "rejetes")
            )

            if resultat:

                succes += 1

                print(
                    f"STATUT FICHIER : SUCCÈS ({nom})"
                )

            else:

                echecs.append(nom)

                print(
                    f"STATUT FICHIER : ÉCHEC ({nom})"
                )

        except Exception as erreur:

            echecs.append(nom)

            print(
                f"ERREUR INATTENDUE ({nom}) : {erreur}"
            )

    print("\n===================================")
    print("BILAN GLOBAL")
    print("===================================")

    print(f"Fichiers traités : {len(fichiers)}")
    print(f"Succès           : {succes}")
    print(f"Échecs           : {len(echecs)}")

    if echecs:

        print("\nFICHIERS EN ÉCHEC :")

        for nom in echecs:
            print(f"- {nom}")

        print("\nSTATUT GLOBAL : ÉCHEC")

        raise SystemExit(1)

    print("\nSTATUT GLOBAL : SUCCÈS")

    raise SystemExit(0)


if __name__ == "__main__":
    main()
