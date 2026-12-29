import io
import json
import tarfile
from datetime import date, timedelta

import pytest

from veille import __main__ as principal
from veille import config, sorties, sources, synthese

AUJ = date.today().isoformat()


def art(**k):
    return {"id": "x", "source": "ATIH", "titre": "T", "url": "https://a.fr/x", "date": AUJ,
            "ajoute_le": AUJ, "extrait": "", "champs": [], "synthese": None, **k}


def synth(**k):
    return {"pertinent": True, "titre_court": "", "resume": "R", "points_cles": [], "champs": [],
            "theme": "Autre", "importance": "moyenne", "justification": "", "dates": [], "actions": [], **k}


@pytest.mark.parametrize("titre,attendu", [
    ("Arrêté modifiant la liste des spécialités prises en charge en sus des prestations d'hospitalisation", True),
    ("Décision relative à la liste des actes et prestations pris en charge", True),
    ("Arrêté relatif au recueil et au traitement des données d’activité médicale et PMSI", True),
    ("Arrêté fixant la liste des personnes autorisées à exercer, loi de financement de la sécurité sociale", False),
    ("Arrêté portant nomination à l'ATIH", False),
    ("Arrêté fixant le montant dû au titre de l’activité des soins médicaux et de réadaptation au Service de santé des armées", False),
    ("Décret relatif au financement des établissements de santé et du Service de santé des armées", True),
    ("Arrêté relatif au statut de protection du loup", False)])
def test_tri(titre, attendu):
    assert config.est_pertinent(titre) is attendu


def test_champs():
    assert config.detecter_champs("Programme de Groupage MCO,HAD,SMR") == ["MCO", "SMR", "HAD"]
    assert config.detecter_champs("Un shaddock") == []


def test_guide_atih_une_entree_par_rubrique():
    html = """<main><h1>Guide HAD 2027</h1><h2 id="b">Mise en ligne du 17/12/26 : Fichier GHPC</h2><p>Texte B</p>
      <h2>Mise en ligne 09/12/2026</h2><p>Texte A</p><h2>Contact</h2><p>Non</p></main>"""
    a, b = sources.lire_atih_guide(html, "https://x.fr/g")
    assert (a["titre"], a["date"], a["url"]) == ("Guide HAD 2027 : Fichier GHPC", "2026-12-17", "https://x.fr/g#b")
    assert b["date"] == "2026-12-09" and "Texte A" in b["texte"] and "Non" not in b["texte"]


def test_liens_pdf():
    page = sources.soupe("""<base href="https://h.fr/"><main><a href="docs/a.pdf">A</a><a href="b/avis">Télécharger l'avis</a>
      <a href="https://autre.fr/c.pdf">C</a><a href="d">Autre</a></main>""")
    assert sources.liens_pdf(page, page.main, "https://h.fr/x/y") == ["https://h.fr/docs/a.pdf", "https://h.fr/b/avis"]


def test_pdf_affiche():
    html = """<base href="https://h.fr/"><iframe src="https://autre.fr/z.pdf"></iframe><embed src='upload/a.pdf'>"""
    assert sources.pdf_affiche(html, "https://h.fr/x/y") == "https://h.fr/upload/a.pdf"


def test_rss_date_future_et_lien_douteux():
    xml = """<rss><channel>
      <item><title>A</title><link>https://a.fr</link><pubDate>Sun, 25 Jul 2100 18:52:49 +0200</pubDate></item>
      <item><title>B</title><link>javascript:alert(1)</link></item></channel></rss>"""
    trouves = sources.lire_rss(xml, "S")
    assert [(a["titre"], a["date"]) for a in trouves] == [("A", AUJ)]


def test_archive_jo():
    def version(cid, titre, jour):
        return (f"<T><ID>{cid}</ID><DATE_PUBLI>{jour}</DATE_PUBLI><TITREFULL>{titre}</TITREFULL></T>")
    fichiers = {
        "j/texte/version/1.xml": version("C1", "Arrêté relatif au PMSI", AUJ),
        "j/texte/version/2.xml": version("C2", "Arrêté ancien relatif au PMSI", "2010-01-01"),
        "j/texte/version/3.xml": version("C3", "Arrêté sur la pêche", AUJ),
        "j/article/1.xml": "<A><META_ARTICLE><NUM>1</NUM></META_ARTICLE><CONTEXTE><TEXTE cid='C1'/></CONTEXTE>"
                           "<BLOC_TEXTUEL><CONTENU><p>Le recueil change.</p></CONTENU></BLOC_TEXTUEL></A>"}
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode="w:gz") as t:
        for nom, contenu in fichiers.items():
            i = tarfile.TarInfo(nom)
            i.size = len(contenu.encode())
            t.addfile(i, io.BytesIO(contenu.encode()))
    [a] = sources.lire_archive_jo(tampon.getvalue())
    assert a["url"].endswith("/C1") and "Article 1 : Le recueil change." in a["texte"]


@pytest.mark.parametrize("iso,texte,attendu", [
    ("2027-03-01", "à compter du 1er mars 2027", True), ("2027-03-01", "au 01/03/27", True),
    ("2027-03-01", "au 11 mars 2027", False), ("2027-03-01", "en mars 2027", False),
    ("2027-08-15", "le 15 aout 2027", True), ("demain", "demain", False), (None, "", False)])
def test_date_presente(iso, texte, attendu):
    assert synthese.date_presente(iso, texte) is attendu


def test_controle_de_la_reponse():
    r = synthese.controler({"resume": " ok ", "champs": ["MCO", "XYZ"], "theme": "inconnu", "importance": "énorme",
                            "points_cles": "pas une liste", "actions": ["a", 3, ""],
                            "dates": [{"date": "2027-03-01", "objet": "vrai"}, {"date": "2027-04-01", "objet": "inventé"}]},
                           "au 1er mars 2027")
    assert r["champs"] == ["MCO"] and r["theme"] == "Autre" and r["importance"] == "moyenne"
    assert r["points_cles"] == [] and r["actions"] == ["a"] and [d["objet"] for d in r["dates"]] == ["vrai"]
    with pytest.raises(ValueError):
        synthese.controler({"points_cles": []}, "")


class Reponse:
    def __init__(self, code, contenu=None):
        self.status_code, self.contenu = code, contenu
        self.ok, self.text, self.headers = code < 400, "détail de l'erreur", {}

    def json(self):
        return {"choices": [{"message": {"content": self.contenu}}]}


def test_appel_llm_reprend_apres_429(monkeypatch):
    reponses = [Reponse(429), Reponse(200, json.dumps({"resume": "ok"}))]
    monkeypatch.setattr(synthese.requests, "post", lambda *a, **k: reponses.pop(0))
    monkeypatch.setattr(synthese.time, "sleep", lambda s: None)
    assert synthese.synthetiser(art(), "texte", "cle", "m")["resume"] == "ok"


def test_erreur_llm_donne_le_code(monkeypatch):
    monkeypatch.setattr(synthese.requests, "post", lambda *a, **k: Reponse(400))
    with pytest.raises(RuntimeError, match="400"):
        synthese.synthetiser(art(), "texte", "cle", "m")


def test_quota_du_jour_arrete_les_syntheses(monkeypatch):
    r = Reponse(429)
    r.headers = {"retry-after": "7200"}
    monkeypatch.setattr(synthese.requests, "post", lambda *a, **k: r)
    with pytest.raises(synthese.QuotaEpuise):
        synthese.synthetiser(art(), "texte", "cle", "m")


def test_synthese_locale_sans_cle(monkeypatch):
    envoye = {}
    class R:
        ok = True
        def json(self):
            return {"message": {"content": json.dumps({"resume": "local"})}}
    def post(url, json, timeout):
        envoye.update(url=url, corps=json)
        return R()
    monkeypatch.setattr(synthese.requests, "post", post)
    r = synthese.synthetiser(art(), "x" * 20000, None, "petit")
    assert r["resume"] == "local" and envoye["url"] == synthese.config.OLLAMA_URL
    assert len(envoye["corps"]["messages"][1]["content"]) < 16000


def test_dates_de_publication_ecartees():
    a = art(titre="Avis du 17 décembre 2026", date="2026-12-18")
    brut = {"resume": "r", "dates": [{"date": "2026-12-17", "objet": "signature"},
                                     {"date": "2026-12-18", "objet": "publication"},
                                     {"date": "2027-03-01", "objet": "entrée en vigueur"}]}
    texte = "17 décembre 2026, 18 décembre 2026, applicable au 1er mars 2027"
    assert [d["objet"] for d in synthese._resultat(brut, a, texte, "m")["dates"]] == ["entrée en vigueur"]


def test_page_illisible_synthese_sur_extrait(monkeypatch):
    def echec(url):
        raise OSError("403")
    monkeypatch.setattr(principal.sources, "texte_integral", echec)
    assert principal.lire_texte({"url": "u", "extrait": "résumé"}) == "résumé"
    with pytest.raises(OSError):
        principal.lire_texte({"url": "u", "extrait": ""})


def test_syntheses_enregistrees_et_texte_garde(monkeypatch, tmp_path):
    monkeypatch.setattr(principal, "ATTENTE", tmp_path)
    monkeypatch.setattr(principal.time, "sleep", lambda s: None)
    monkeypatch.setenv("GROQ_API_KEY", "factice")
    articles = []
    nouveau = {**art(), "texte": "corps"}
    assert principal.ajouter(articles, [dict(nouveau), dict(nouveau)]) == 1
    assert len(list(tmp_path.iterdir())) == 1
    monkeypatch.setattr(synthese, "synthetiser", lambda a, t, c, m: synth(champs=["HAD"], resume=t))
    principal.completer_syntheses(articles)
    assert articles[0]["synthese"]["resume"] == "corps" and articles[0]["champs"] == ["HAD"]
    assert len(list(tmp_path.iterdir())) == 1  # texte gardé pour refaire la synthèse plus tard


def test_une_source_en_panne_ne_bloque_pas(monkeypatch, tmp_path):
    def panne():
        raise OSError("hors ligne")
    monkeypatch.setattr(principal, "RACINE", tmp_path)
    monkeypatch.setattr(principal, "ARTICLES", tmp_path / "site/data/articles.json")
    monkeypatch.setattr(principal, "ETAT", tmp_path / "data/etat.json")
    monkeypatch.setattr(principal, "ATTENTE", tmp_path / "attente")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(sources, "SOURCES", {"A": panne, "B": lambda: [{**art(), "texte": None}]})
    principal.collecter()
    d = json.loads((tmp_path / "site/data/articles.json").read_text("utf-8"))
    assert len(d["articles"]) == 1 and d["sources"]["A"]["ok"] is False and d["sources"]["B"]["ok"] is True
    assert d["sources"]["A"]["echec_depuis"] and "echec_depuis" not in d["sources"]["B"]
    assert b"<item>" in (tmp_path / "site/feed.xml").read_bytes()


def test_courriel():
    j = date(2026, 12, 21)
    ok = art(titre="<b>Neuf</b>", date="2026-12-18", ajoute_le="2026-12-18",
             synthese=synth(importance="forte", actions=["Tester"], dates=[{"date": "2027-01-01", "objet": "Début"}]))
    ancien = art(titre="Ancien", date="2026-12-14", ajoute_le="2026-12-14")
    hors = art(titre="Hors", date="2026-12-18", ajoute_le="2026-12-18", synthese=synth(pertinent=False))
    sujet, texte, html = sorties.composer([ancien, hors, ok], "https://s.fr/", j)
    assert sujet == "Veille PMSI : 1 nouveauté cette semaine"
    assert "01/01/2027 : Début" in texte and "Ancien" not in texte and "Hors" not in texte
    assert "&lt;b&gt;Neuf" in html and "<b>Neuf" not in html
    assert sorties.composer([ancien], "", j + timedelta(days=30)) is None


def test_envoi_smtp(monkeypatch):
    envois = []

    class Smtp:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self, context): envois.append("tls")
        def login(self, u, p): envois.append("login")
        def send_message(self, m, to_addrs): envois.append((m["To"], to_addrs))
    for n, v in {"SMTP_HOST": "h", "SMTP_USER": "u", "SMTP_PASSWORD": "p", "MAIL_FROM": "de@x.test",
                 "MAIL_TO": "a@x.test, b@x.test"}.items():
        monkeypatch.setenv(n, v)
    monkeypatch.delenv("SMTP_PORT", raising=False)
    monkeypatch.setattr(sorties.smtplib, "SMTP", Smtp)
    sorties.envoyer("s", "t", "<p>h</p>")
    assert envois == ["tls", "login", ("de@x.test", ["a@x.test", "b@x.test"])]


def test_semaines_redigees_quand_tous_les_textes_sont_prets(monkeypatch):
    from veille import hebdo
    appels = []
    def appeler(consigne, demande, cle, modele, reflexion=None):
        appels.append(demande)
        return {"titre": "T", "resume": "R", "points_cles": [{"texte": "P", "textes": [1, 9]}], "actions": ["1.1", "4.2", "Inventée"]}
    monkeypatch.setattr(synthese, "appeler", appeler)
    monkeypatch.setattr(hebdo.controles, "confirmees", lambda affirmations, *a: (set(range(len(affirmations))), set()))
    pret = art(id="a", date="2026-12-15", synthese=synth(importance="forte", actions=["Mettre à jour la LPP"]))
    hors = art(id="b", date="2026-12-16", synthese=synth(pertinent=False))
    attente = art(id="c", date="2026-12-08", synthese=None)
    s = hebdo.semaines([pret, hors, attente], [], None, "m", 3)
    assert [x["lundi"] for x in s] == ["2026-12-14", "2026-12-07"]
    assert s[0]["synthese"]["points_cles"] == [{"texte": "P", "textes": ["a"]}]
    assert s[0]["synthese"]["actions"] == ["Mettre à jour la LPP"]  # copiée, jamais rédigée par le LLM
    assert s[0]["textes"] == ["b", "a"] and s[1]["synthese"] is None and s[1]["en_attente"] == 1
    assert len(appels) == 1 and "[1] " in appels[0] and "[2]" not in appels[0]
    # Rien n'a changé : pas de nouvel appel.
    hebdo.semaines([pret, hors, attente], s, None, "m", 3)
    assert len(appels) == 1


def test_periode_et_flux_hebdomadaire():
    assert sorties.periode("2026-12-14") == "14 au 20 décembre 2026"
    assert sorties.periode("2026-11-30") == "30 novembre au 6 décembre 2026"
    assert sorties.periode("2026-12-28") == "28 décembre 2026 au 3 janvier 2027"
    a = art(id="a", date="2026-12-15")
    sem = [{"lundi": "2026-12-14", "textes": ["a"], "synthese": {"titre": "Titre", "resume": "R <b>", "points_cles": [], "actions": []}}]
    xml = sorties.flux_rss(sem, [a], "https://s.fr/").decode()
    assert "Semaine du 14 au 20 décembre 2026 : Titre" in xml and "#semaine-2026-12-14" in xml and "<b>" not in xml


def test_chiffres_inventes_retires():
    source = "Le tarif passe à 1 500 euros au 1er mars 2027 pour le GHM 06K04."
    r = {"titre_court": "Tarifs 2026", "justification": "", "resume": "Le tarif passe à 1500 euros. Il vaut 2 300 euros en 2026.",
         "points_cles": ["GHM 06K04 concerné", "Hausse de 12 %"], "actions": ["Vérifier le GHM 06K04"]}
    r = synthese.sans_nombres_inventes(r, source)
    assert r["titre_court"] == "" and r["resume"] == "Le tarif passe à 1500 euros."
    assert r["points_cles"] == ["GHM 06K04 concerné"] and r["actions"] == ["Vérifier le GHM 06K04"]


def test_synthese_refaite_si_ancien_modele(monkeypatch, tmp_path):
    monkeypatch.setattr(principal, "ATTENTE", tmp_path)
    monkeypatch.setenv("LLM_LOCAL", "1")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    (tmp_path / "x.txt").write_text("texte gardé", "utf-8")
    ancien = art(synthese={**synth(), "modele": "qwen3.5:4b"})
    monkeypatch.setattr(synthese, "synthetiser", lambda a, t, c, m: {**synth(resume=t), "modele": m})
    principal.completer_syntheses([ancien], minutes=5)
    assert ancien["synthese"]["resume"] == "texte gardé" and ancien["synthese"]["modele"] == "qwen3.5:9b"


def test_pannes_durables_seulement(monkeypatch, tmp_path, capsys):
    from datetime import datetime, timezone
    instant = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
    suivi = {"A": {"ok": False, "derniere_reussite": "2026-12-18T10:00:00+00:00"},
             "B": {"ok": False, "derniere_reussite": "2026-12-19T09:00:00+00:00"},
             "C": {"ok": True, "derniere_reussite": "2026-12-19T11:00:00+00:00"},
             "D": {"ok": False, "echec_depuis": "2026-12-17T08:00:00+00:00"}}
    assert principal.pannes(suivi, instant=instant) == [("A", "2026-12-18T10:00:00+00:00"), ("D", None)]
    monkeypatch.setattr(principal, "ARTICLES", tmp_path / "articles.json")
    principal.ecrire(principal.ARTICLES, {"sources": {"C": suivi["C"]}})
    principal.rapport_pannes()
    assert capsys.readouterr().out == ""
    # rapport_pannes() compare à l'heure réelle : B doit rester une panne récente quel que soit le jour du test.
    suivi["B"]["derniere_reussite"] = principal.maintenant()
    principal.ecrire(principal.ARTICLES, {"sources": suivi})
    principal.rapport_pannes()
    sortie = capsys.readouterr().out
    assert "**A** : dernière collecte réussie le 18/12/2026 à 11 h 00" in sortie and "**D** : dernière collecte réussie jamais" in sortie
    assert "**B**" not in sortie


def test_exclusion_retire_les_textes_deja_publies(monkeypatch, tmp_path):
    monkeypatch.setattr(principal, "RACINE", tmp_path)
    monkeypatch.setattr(principal, "ARTICLES", tmp_path / "site/data/articles.json")
    monkeypatch.setattr(principal, "ATTENTE", tmp_path)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    exclu = art(id="e", source="Journal officiel", titre="Arrêté portant nomination")
    principal.publier({}, [exclu, art(id="g", source="Journal officiel"), art(id="h", titre="Arrêté portant nomination")], {})
    d = json.loads(principal.ARTICLES.read_text("utf-8"))
    assert {a["id"] for a in d["articles"]} == {"g", "h"} and "e" not in d["semaines"][0]["textes"]


def test_atih_en_tete_de_la_semaine(monkeypatch):
    from veille import hebdo
    demandes = []
    def appeler(consigne, demande, cle, modele, reflexion=None):
        demandes.append(demande)
        return {"titre": "T", "resume": "R", "points_cles": [{"texte": "Arrêté", "textes": [2]}, {"texte": "Guide", "textes": [1]}],
                "actions": ["2.1", "1.1"]}
    monkeypatch.setattr(synthese, "appeler", appeler)
    monkeypatch.setattr(hebdo.controles, "confirmees", lambda affirmations, *a: (set(range(len(affirmations))), set()))
    jo = art(id="j", source="Journal officiel", date="2026-12-15", synthese=synth(importance="forte", actions=["Mettre à jour la LPP"]))
    guide = art(id="g", source="ATIH", date="2026-12-16", synthese=synth(importance="moyenne", actions=["Coder selon le guide"]))
    coquille = art(id="c", source="ATIH", date="2026-12-17", synthese=synth(importance="faible"))
    s = hebdo.semaines([jo, coquille, guide], [], None, "m", 3)
    assert [l[:9] for l in demandes[0].splitlines() if l.startswith("[")] == ["[1] ATIH,", "[2] Journ", "[3] ATIH,"]
    assert [p["texte"] for p in s[0]["synthese"]["points_cles"]] == ["Guide", "Arrêté"]
    assert s[0]["synthese"]["actions"] == ["Coder selon le guide", "Mettre à jour la LPP"]
    # Une semaine déjà publiée est réordonnée sans appeler le modèle.
    s[0]["synthese"]["points_cles"].reverse()
    s[0]["synthese"]["titre"] = ""
    guide["synthese"]["titre_court"] = "Guide 2027"
    s = hebdo.semaines([jo, coquille, guide], s, None, None, 3)
    assert s[0]["synthese"]["points_cles"][0]["texte"] == "Guide" and len(demandes) == 1
    assert s[0]["synthese"]["titre"] == "Guide 2027"


def test_atih_en_tete_du_courriel_et_de_la_nuit(monkeypatch, tmp_path):
    from datetime import date
    jo = art(id="j", source="Journal officiel", date="2026-12-16", ajoute_le="2026-12-16", synthese=synth(importance="forte"))
    atih = art(id="a", source="ATIH", date="2026-12-15", ajoute_le="2026-12-16", synthese=synth(importance="moyenne"))
    assert [a["id"] for a in sorties.selection_semaine([jo, atih], date(2026, 12, 18))] == ["a", "j"]
    ordre = []
    monkeypatch.setattr(principal, "ATTENTE", tmp_path)
    monkeypatch.setattr(principal, "lire_texte", lambda a: "texte")
    monkeypatch.setenv("LLM_LOCAL", "1")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setattr(synthese, "synthetiser", lambda a, *_: ordre.append(a["id"]) or synth())
    principal.completer_syntheses([{**jo, "synthese": None}, {**atih, "synthese": None}], minutes=5)
    assert ordre == ["a", "j"]
