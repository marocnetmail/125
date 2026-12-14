
import json
import os
import shutil
import argparse

# ============================================================
# CONFIGURATION DES FICHIERS JSON
# ============================================================

FICHIERS_JSON = {
    "fusionnee": "data/data_fusionnee.json",
    "rejetes": "data/data_rejetes.json"
}

# ============================================================
# FONCTION D'ENRICHISSEMENT
# ============================================================

def enrichir_fichier(fichier):

    print("\n===================================")
    print(f"TRAITEMENT : {fichier}")
    print("===================================")

    if not os.path.exists(fichier):
        print(f"ERREUR : fichier introuvable : {fichier}")
        return False

    try:
        with open(fichier, "r", encoding="utf-8") as f:
            donnees = json.load(f)

    except (json.JSONDecodeError, OSError) as e:
        print(f"ERREUR LECTURE : {e}")
        return False

    # Détection de la structure JSON
    if isinstance(donnees, list):
        articles = donnees

    elif isinstance(donnees, dict):
        articles = donnees.get("articles", [])

    else:
        print("ERREUR : structure JSON non reconnue.")
        return False

    if not isinstance(articles, list):
        print("ERREUR : liste des articles introuvable.")
        return False

    # Sauvegarde de sécurité
    try:
        shutil.copy2(fichier, fichier + ".bak")
    except OSError as e:
        print(f"ERREUR SAUVEGARDE : {e}")
        return False

    ajoutes = 0
    deja_presents = 0
    ignores = 0

    # Ajout du champ is_traite
    for article in articles:

        if not isinstance(article, dict):
            ignores += 1
            continue

        if "is_traite" not in article:
            article["is_traite"] = "oui"
            ajoutes += 1

        else:
            deja_presents += 1

    # Enregistrement JSON
    try:
        with open(fichier, "w", encoding="utf-8") as f:
            json.dump(
                donnees,
                f,
                ensure_ascii=False,
                indent=4
            )

    except OSError as e:
        print(f"ERREUR ENREGISTREMENT : {e}")
        return False

    print(f"Fichier traité       : {fichier}")
    print(f"Champs ajoutés       : {ajoutes}")
    print(f"Déjà présents        : {deja_presents}")
    print(f"Éléments ignorés     : {ignores}")
    print(f"Total articles       : {len(articles)}")
    print(f"Sauvegarde           : {fichier}.bak")
    print("STATUT : SUCCÈS")

    return True


# ============================================================
# PROGRAMME PRINCIPAL
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="Enrichissement des fichiers JSON"
    )

    parser.add_argument(
        "--option",
        choices=["tous", "fusionnee", "rejetes"],
        default="tous",
        help="Choisir les fichiers à enrichir"
    )

    args = parser.parse_args()

    print("\n===================================")
    print("       ENRICHISSEMENT JSON")
    print("===================================")

    if args.option == "tous":
        fichiers = list(FICHIERS_JSON.values())

    else:
        fichiers = [FICHIERS_JSON[args.option]]

    succes = 0

    for fichier in fichiers:
        if enrichir_fichier(fichier):
            succes += 1

    print("\n===================================")
    print("RÉSUMÉ FINAL")
    print("===================================")
    print(f"Fichiers traités : {len(fichiers)}")
    print(f"Succès           : {succes}")
    print(f"Échecs           : {len(fichiers) - succes}")
    print("===================================")

    if succes != len(fichiers):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
