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
