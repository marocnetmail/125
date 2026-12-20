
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
