"""Utilisation : python -m veille collecter | synthetiser | pannes | courriel [--apercu]"""
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, controles, guides, hebdo, sorties, sources, synthese

RACINE = Path(__file__).resolve().parent.parent
ARTICLES = RACINE / "site/data/articles.json"
ETAT = RACINE / "data/etat.json"
ATTENTE = RACINE / "data/textes"  # texte de chaque article, gardé pour pouvoir refaire sa synthèse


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


def a_refaire(a):
    s = a["synthese"]
    return bool(s) and not guides.concerne(a) and a.get("echecs", 0) < 3 and (
        s.get("modele") in config.MODELES_A_REFAIRE or s.get("version", 1) < config.VERSION_SYNTHESE)


def priorite_refaite(a):
    """L'ATIH d'abord ; les avis de la HAS en dernier : les règles fixes les ont déjà corrigés."""
    return config.prioritaire(a), a["synthese"].get("statut") != "avis", a["date"]


def lire_guides(base):
    """Reproduit les passages modifiés des guides. Les synthèses de semaine rédigées avec l'ancienne lecture sont retirées."""
    modifies = guides.mettre_a_jour(base["articles"], texte_conserve)
    lundis = {hebdo.lundi(a["date"]) for a in modifies}
    for s in base.get("semaines", []):
        if s["lundi"] in lundis:
            s.update(synthese=None, empreinte=None)


def texte_conserve(a):
    fichier = ATTENTE / f"{a['id']}.txt"
    return fichier.read_text("utf-8") if fichier.exists() else a.get("extrait", "")


def completer_syntheses(articles, minutes=None):
    """Sans durée : un nombre fixe de synthèses. Avec une durée (collecte de nuit) : autant que possible."""
    cle, modele, local = fournisseur()
    recent = lambda a: (config.prioritaire(a), a["date"])  # l'ATIH d'abord, puis les plus récents
    attente = sorted((a for a in articles if not a["synthese"] and not guides.concerne(a) and a.get("echecs", 0) < 5), key=recent, reverse=True)
    if not modele:
        print(f"Aucun LLM pour cette exécution : {len(attente)} article(s) sans synthèse.")
        return
    if modele not in config.MODELES_A_REFAIRE:
        attente += sorted((a for a in articles if a_refaire(a)), key=priorite_refaite, reverse=True)
    maximum = len(attente) if minutes else config.SYNTHESES_MAX_LOCAL if local else config.SYNTHESES_MAX
    fin = time.monotonic() + minutes * 60 if minutes else None
    pause, de_suite = 0 if local else config.PAUSE_SYNTHESE, 0
    print(f"Synthèses avec {modele} ({'local' if local else 'API'}) : {len(attente)} à faire"
          + (f", pendant {minutes} min au plus." if minutes else f", {min(len(attente), maximum)} cette fois."))
    for a in attente[:maximum]:
        if fin and time.monotonic() > fin:
            print("::notice::Durée écoulée : la suite à la prochaine exécution.")
            return
        fichier, refaite = ATTENTE / f"{a['id']}.txt", bool(a["synthese"])
        try:
            texte = fichier.read_text("utf-8") if fichier.exists() else lire_texte(a)
            debut = time.monotonic()
            a["synthese"] = synthese.synthetiser(a, texte, cle, modele)
            a["champs"] = [c for c in config.CHAMPS if c in a["champs"] + a["synthese"]["champs"]]
            a.pop("echecs", None)
            if not fichier.exists():
                fichier.parent.mkdir(parents=True, exist_ok=True)
                fichier.write_text(texte[:config.CARACTERES_MAX], "utf-8")
            de_suite = 0
            print(f"  {'Refaite' if refaite else 'Synthèse'} ({time.monotonic() - debut:.0f} s) : {a['titre'][:80]}")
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
    articles = base["articles"]
    # Seules les sources encore collectées sont suivies (une source renommée ne reste pas « en panne »).
    suivi = {nom: s for nom, s in base.get("sources", {}).items() if nom in sources.SOURCES}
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
            avant = suivi.get(nom, {})
            suivi[nom] = {**avant, "ok": False, "echec_depuis": avant.get("echec_depuis") or maintenant()}
    lire_guides(base)
    completer_syntheses(articles)
    publier(base, articles, suivi)
    ecrire(ETAT, etat)
    if not any(s["ok"] for s in suivi.values()):
        sys.exit("Toutes les sources ont échoué.")


def publier(base, articles, suivi, maximum_semaines=config.HEBDO_MAX, fin=None):
    # Une exclusion ajoutée dans config.py vaut aussi pour les textes déjà publiés. L'ATIH n'est jamais triée.
    articles = [a for a in articles if a["source"] == "ATIH" or not config.RE_EXCLUS.search(a["titre"])]
    articles.sort(key=lambda a: (a["date"], a["id"]), reverse=True)
    for a in articles:
        a["champs"] = controles.champs_du_titre(a)
        fichier = ATTENTE / f"{a['id']}.txt"
        if a["synthese"] and fichier.exists() and not guides.concerne(a):
            controles.appliquer_regles(a["synthese"], a, controles.source_complete(a, fichier.read_text("utf-8")))
    cle, modele, _ = fournisseur()
    semaines = hebdo.semaines(articles, base.get("semaines", []), cle, modele, maximum_semaines, fin, a_refaire)
    ecrire(ARTICLES, {"maj": maintenant(), "sources": suivi, "semaines": semaines, "articles": articles})
    (RACINE / "site/feed.xml").write_bytes(sorties.flux_rss(semaines, articles, os.environ.get("SITE_URL", "")))


def synthetiser():
    """Collecte de nuit : synthèses des textes pendant SYNTHESE_MINUTES, puis celles des semaines."""
    base, minutes = lire(ARTICLES, {"articles": []}), int(os.environ.get("SYNTHESE_MINUTES") or 240)
    fin = time.monotonic() + (minutes + 30) * 60  # puis 30 min pour commencer les synthèses des semaines
    lire_guides(base)
    completer_syntheses(base["articles"], minutes)
    publier(base, base["articles"], base.get("sources", {}), maximum_semaines=8, fin=fin)


def pannes(suivi, heures=config.PANNE_HEURES, instant=None):
    """Sources en échec depuis plus de `heures` heures : [(nom, dernière réussite ou None)]."""
    limite = (instant or datetime.now(timezone.utc)) - timedelta(hours=heures)
    sortie = []
    for nom, s in sorted(suivi.items()):
        depuis = s.get("derniere_reussite") or s.get("echec_depuis")
        if not s["ok"] and depuis and datetime.fromisoformat(depuis) <= limite:
            sortie.append((nom, s.get("derniere_reussite")))
    return sortie


def rapport_pannes():
    """Corps de l'issue GitHub ouverte par le workflow ; rien s'il n'y a pas de panne durable."""
    liste = pannes(lire(ARTICLES, {}).get("sources", {}))
    if not liste:
        return
    print(f"Ces sources ne répondent plus depuis plus de {config.PANNE_HEURES} heures. "
          "Leurs nouveaux textes ne sont pas collectés.\n")
    for nom, reussite in liste:
        quand = (datetime.fromisoformat(reussite).astimezone(config.FUSEAU).strftime("%d/%m/%Y à %H h %M")
                 if reussite else "jamais")
        print(f"- **{nom}** : dernière collecte réussie {'le ' if reussite else ''}{quand}")
    print("\nLe détail de l'erreur figure dans le journal de l'étape « Collecter et synthétiser » "
          "du workflow « Collecte et publication ». Cette issue se ferme seule quand tout répond de nouveau.")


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
    elif sys.argv[1:] == ["synthetiser"]:
        synthetiser()
    elif sys.argv[1:] == ["pannes"]:
        rapport_pannes()
    elif sys.argv[1:] in (["courriel"], ["courriel", "--apercu"]):
        courriel("--apercu" in sys.argv)
    else:
        sys.exit(__doc__)
