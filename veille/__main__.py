"""Utilisation : python -m veille collecter | courriel [--apercu]"""
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import config, hebdo, sorties, sources, synthese

RACINE = Path(__file__).resolve().parent.parent
ARTICLES = RACINE / "site/data/articles.json"
ETAT = RACINE / "data/etat.json"
ATTENTE = RACINE / "data/attente"


def lire(chemin, defaut):
    return json.loads(chemin.read_text("utf-8")) if chemin.exists() else defaut


def ecrire(chemin, donnees):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    temporaire = chemin.with_suffix(".tmp")
    temporaire.write_text(json.dumps(donnees, ensure_ascii=False, indent=1) + "\n", "utf-8")
    temporaire.replace(chemin)


def maintenant():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ajouter(articles, trouves):
    connus, nouveaux = {a["id"] for a in articles}, 0
    for a in trouves:
        a["id"] = hashlib.sha256(a["url"].encode()).hexdigest()[:16]
        texte = a.pop("texte")
        if a["id"] in connus:
            continue
        connus.add(a["id"])
        a.update(ajoute_le=maintenant()[:10], synthese=None)
        if texte:  # rubrique ATIH ou texte du JO : gardé jusqu'à la synthèse
            ATTENTE.mkdir(parents=True, exist_ok=True)
            (ATTENTE / f"{a['id']}.txt").write_text(texte[:config.CARACTERES_MAX], "utf-8")
        articles.append(a)
        nouveaux += 1
    return nouveaux


def lire_texte(article):
    """Texte intégral de la page ; à défaut, le titre et l'extrait déjà collectés."""
    try:
        return sources.texte_integral(article["url"])
    except Exception as e:
        print(f"::warning::Page illisible ({type(e).__name__} : {str(e)[:200]}), "
              f"synthèse sur l'extrait : {article['url']}")
        if not article.get("extrait"):
            raise
        return article["extrait"]


def fournisseur():
    """(clé, modèle, local) ; modèle vaut None quand aucun LLM n'est disponible."""
    cle = os.environ.get("GROQ_API_KEY")
    local = not cle and os.environ.get("LLM_LOCAL") == "1"
    if not cle and not local:
        return None, None, False
    return cle, os.environ.get("LLM_MODEL") or (config.MODELE_LOCAL if local else config.MODELE), local


def completer_syntheses(articles):
    cle, modele, local = fournisseur()
    attente = sorted((a for a in articles if not a["synthese"] and a.get("echecs", 0) < 5),
                     key=lambda a: a["date"], reverse=True)
    if not modele:
        print(f"GROQ_API_KEY absente : {len(attente)} article(s) sans synthèse.")
        return
    maximum = config.SYNTHESES_MAX_LOCAL if local else config.SYNTHESES_MAX
    pause, de_suite = 0 if local else config.PAUSE_SYNTHESE, 0
    print(f"Synthèses avec {modele} ({'local' if local else 'API'}) : {min(len(attente), maximum)} sur {len(attente)} en attente.")
    for a in attente[:maximum]:
        fichier = ATTENTE / f"{a['id']}.txt"
        try:
            texte = fichier.read_text("utf-8") if fichier.exists() else lire_texte(a)
            a["synthese"] = synthese.synthetiser(a, texte, cle, modele)
            a["champs"] = [c for c in config.CHAMPS if c in a["champs"] + a["synthese"]["champs"]]
            a.pop("echecs", None)
            fichier.unlink(missing_ok=True)
            de_suite = 0
            print(f"  Synthèse : {a['titre'][:80]}")
        except synthese.CleRefusee as e:
            print(f"::error::{e}")
            return
        except synthese.QuotaEpuise as e:
            print(f"::notice::Synthèses suspendues ({e}).")
            return
        except Exception as e:
            a["echecs"] = a.get("echecs", 0) + 1
            de_suite += 1
            print(f"::warning::Synthèse impossible ({type(e).__name__} : {str(e)[:300]}) : {a['url']}")
            if de_suite == 3:  # panne probable : on réessaiera à la prochaine exécution
                return
        time.sleep(pause)  # l'offre gratuite limite le débit


def collecter():
    base, etat = lire(ARTICLES, {"articles": []}), lire(ETAT, {})
    articles, suivi = base["articles"], base.get("sources", {})
    # Chaque source a son propre site : les lire en parallèle ne surcharge personne.
    with ThreadPoolExecutor(len(sources.SOURCES)) as pool:
        lectures = {nom: pool.submit(f, etat) if f is sources.journal_officiel else pool.submit(f)
                    for nom, f in sources.SOURCES.items()}
    for nom, lecture in lectures.items():
        try:
            trouves = lecture.result()
            print(f"{nom} : {len(trouves)} retenu(s), {ajouter(articles, trouves)} nouveau(x)")
            suivi[nom] = {"ok": True, "derniere_reussite": maintenant()}
        except Exception as e:  # une source en panne ne bloque pas les autres
            print(f"::warning::{nom} : {type(e).__name__} {e}")
            suivi[nom] = {**suivi.get(nom, {}), "ok": False}
    completer_syntheses(articles)
    articles.sort(key=lambda a: (a["date"], a["id"]), reverse=True)
    cle, modele, _ = fournisseur()
    semaines = hebdo.semaines(articles, base.get("semaines", []), cle, modele, config.HEBDO_MAX)
    ecrire(ARTICLES, {"maj": maintenant(), "sources": suivi, "semaines": semaines, "articles": articles})
    ecrire(ETAT, etat)
    (RACINE / "site/feed.xml").write_bytes(sorties.flux_rss(semaines, articles, os.environ.get("SITE_URL", "")))
    if not any(s["ok"] for s in suivi.values()):
        sys.exit("Toutes les sources ont échoué.")


def courriel(apercu):
    base = lire(ARTICLES, {"articles": []})
    message = sorties.composer(base["articles"], os.environ.get("SITE_URL", ""), semaines=base.get("semaines", []))
    if not message:
        print("Rien de nouveau cette semaine : aucun e-mail.")
    elif apercu:
        (RACINE / "apercu-courriel.html").write_text('<meta charset="utf-8">' + message[2], "utf-8")
        print("Aperçu écrit dans apercu-courriel.html : " + message[0])
    else:
        sorties.envoyer(*message)


if __name__ == "__main__":
    if sys.argv[1:] == ["collecter"]:
        collecter()
    elif sys.argv[1:] in (["courriel"], ["courriel", "--apercu"]):
        courriel("--apercu" in sys.argv)
    else:
        sys.exit(__doc__)
