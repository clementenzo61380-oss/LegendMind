"""Associations d'un département payées par l'État en 2025 : comptes trouvables au JO ?

Lancement : python v1.py --dep 35
Version actuelle : ÉTAPE 1 seulement (contrôle des sources, aucun résultat).
"""
import argparse
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import requests

JAUNE = Path(__file__).parent / "data" / "jaune.xlsx"
URL_JAUNE = "https://www.budget.gouv.fr/documentation/fid-download/85357"
URL_JO = ("https://journal-officiel-datadila.opendatasoft.com/api/explore/v2.1"
          "/catalog/datasets/jo_associations")
URL_PDF = "https://www.journal-officiel.gouv.fr/associations/detail-annonce/associations_a"
URL_API = "https://recherche-entreprises.api.gouv.fr/search"

# Valeurs de contrôle du fichier Jaune
NB_LIGNES, NB_COLONNES, TOTAL_CENTIMES = 132_660, 15, 1_050_425_335_519
COLONNES = ["Programme", "SIREN", "Montant", "Objet 2025", "Nomenclature juridique", "Code adresse"]
CHAMPS_JO = ["id", "titre", "dateparution", "dca_siren", "dca_datecloture",
             "dca_datevalidation", "dca_rectificatif_version"]
SIREN_TEST = "509618500"


def stop(message):
    sys.exit(f"\nARRÊT : {message}")


def euros(x):
    return f"{x:,.2f} €".replace(",", " ").replace(".", ",")


def siren_valide(s):
    """9 chiffres + clé de Luhn."""
    if not (len(s) == 9 and s.isascii() and s.isdigit()):
        return False
    return sum(sum(divmod(int(c) * (1 + i % 2), 10)) for i, c in enumerate(s)) % 10 == 0


def charger_jaune():
    """Lit l'Excel en trouvant la ligne d'en-tête, sans rien corriger."""
    if not JAUNE.exists():
        stop(f"fichier absent : {JAUNE}\nÀ télécharger à la main : {URL_JAUNE}")
    trouves = []
    for nom, brut in pd.read_excel(JAUNE, sheet_name=None, header=None, dtype=object).items():
        print(f"Feuille « {nom} » : {brut.shape[0]} lignes x {brut.shape[1]} colonnes")
        for i in range(min(20, len(brut))):
            entete = [str(v).strip() for v in brut.iloc[i]]
            if "SIREN" in entete and "Montant" in entete:
                df = brut.iloc[i + 1:].dropna(how="all")
                df.columns = entete
                trouves.append(df.reset_index(drop=True))
                break
    if len(trouves) != 1:
        stop(f"{len(trouves)} feuille(s) avec les colonnes SIREN et Montant, 1 attendue.")
    return trouves[0]


def controler_jaune(df):
    print("\nColonnes réelles :")
    for c in df.columns:
        print("  -", c)
    print("\n5 premières lignes :")
    for i, ligne in df.head(5).iterrows():
        print(f"  [{i + 1}]", " | ".join(f"{c}={v}" for c, v in ligne.items()))

    manquantes = [c for c in COLONNES if c not in df.columns]
    if manquantes or df.shape[1] != NB_COLONNES or df.columns.duplicated().any():
        stop(f"colonnes différentes de la consigne. Nombre : {df.shape[1]}, manquantes : {manquantes}")

    montants = pd.to_numeric(df["Montant"], errors="coerce")
    total = round(montants.sum() * 100)
    siren = df["SIREN"].fillna("").astype(str).str.strip()
    print(f"\nLignes : {len(df)} (attendu {NB_LIGNES})")
    print(f"Total : {euros(total / 100)} (attendu {euros(TOTAL_CENTIMES / 100)})")
    print(f"Montants illisibles : {montants.isna().sum()} ; négatifs (gardés) : {(montants < 0).sum()}")
    print(f"SIREN vides : {(siren == '').sum()} ; "
          f"invalides : {sum(s != '' and not siren_valide(s) for s in siren)}")
    if len(df) != NB_LIGNES or total != TOTAL_CENTIMES or montants.isna().any():
        stop("les contrôles du fichier Jaune ne collent pas.")
    print("Contrôles du Jaune : OK")


def tester_jo():
    r = requests.get(URL_JO + "/records", timeout=60, params={
        "select": ",".join(CHAMPS_JO), "order_by": "dca_datecloture desc", "limit": 100,
        "where": f"dca_siren='{SIREN_TEST}' and dca_datecloture >= date'2019-01-01'"})
    r.raise_for_status()
    lignes = r.json()["results"]
    if not lignes or set(lignes[0]) != set(CHAMPS_JO):
        stop("source 2 : réponse vide ou champs différents de la consigne.")
    print(f"\nSource 2 (JO), SIREN {SIREN_TEST} : {len(lignes)} dépôts depuis 2019")
    for x in lignes:
        print("  -", x["id"], "| publié le", x["dateparution"])
    # Le lien PDF se déduit de l'id : SIREN_JJMMAAAA[_rectifN]
    jour = lignes[0]["id"].split("_")[1]
    lien = f"{URL_PDF}/{jour[4:]}/{jour[:4]}/{lignes[0]['id']}.pdf"
    with requests.get(lien, timeout=60, stream=True) as p:
        genre = p.headers.get("Content-Type", "")
        print(f"  PDF : HTTP {p.status_code} {genre}\n  {lien}")
        if p.status_code != 200 or "pdf" not in genre:
            stop("source 2 : le lien PDF ne répond pas comme prévu.")


def tester_api():
    # minimal + include=siege : la réponse ne contient aucun nom de dirigeant
    r = requests.get(URL_API, timeout=60,
                     params={"q": SIREN_TEST, "minimal": "true", "include": "siege"})
    r.raise_for_status()
    exact = [x for x in r.json()["results"] if x["siren"] == SIREN_TEST]
    if len(exact) != 1:
        stop("source 3 : SIREN de test introuvable.")
    x = exact[0]
    print(f"\nSource 3 (API entreprises), SIREN {SIREN_TEST} :")
    print(f"  {x['nom_complet']}\n  forme {x['nature_juridique']} | siège {x['siege']['libelle_commune']}"
          f" ({x['siege']['departement']}) | état {x['etat_administratif']} (A = active)")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # accents sous Windows
    p = argparse.ArgumentParser()
    p.add_argument("--dep", default="35", help="département (35 par défaut)")
    dep = p.parse_args().dep
    print(f"ÉTAPE 1 — contrôle des sources, le {date.today():%d/%m/%Y} (département {dep}, pas encore utilisé)")
    try:
        tester_jo()
        tester_api()
    except requests.RequestException as e:
        stop(f"source en ligne inaccessible : {e}")
    print("\nSource 1 (Jaune)")
    controler_jaune(charger_jaune())
    print("\nÉTAPE 1 terminée. En attente du feu vert.")


if __name__ == "__main__":
    main()
