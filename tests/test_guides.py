from veille import __main__ as principal
from veille import guides, synthese
from test_veille import art, synth

URL = "https://www.atih.sante.fr/recueillir-les-donnees/guides-et-documentations/guide-methodologique-mco-2027#v"
JAUNE = {"x0": 0, "x1": 60, "top": 0, "bottom": 10}


def guide(**k):
    return art(source="ATIH", titre="Guide méthodologique MCO 2027 : Version provisoire", url=URL, **k)


def ligne(mot, x=0):
    return [{"text": c, "x0": x + 10 * n, "x1": x + 10 * n + 10, "top": 0, "bottom": 10, "size": 10} for n, c in enumerate(mot)]


def test_seules_les_versions_completes_sont_lues():
    assert guides.a_lire(guide())
    assert not guides.a_lire({**guide(), "titre": "Guide méthodologique HAD 2027 : Correction version provisoire"})
    assert not guides.a_lire({**guide(), "titre": "Guide méthodologique HAD 2027 : Fichier GHPC"})
    assert not guides.a_lire(guide(nouveautes={"points": [], "version": guides.VERSION})) and not guides.a_lire(guide(echecs_guide=3))


def test_jaune():
    assert guides._jaune((1, 1, 0)) and guides._jaune((0, 0, 1, 0))
    assert not guides._jaune((1, 1, 1)) and not guides._jaune((.9, .1, .1)) and not guides._jaune(None)


def test_surligne_et_barre():
    barre = {"x0": 0, "x1": 30, "top": 4.8, "bottom": 5.4}
    souligne = {"x0": 0, "x1": 30, "top": 9.5, "bottom": 10}
    assert guides._marquer(ligne("abcdefgh"), [JAUNE]) == "【abcdef】gh"
    assert guides._marquer(ligne("abcdefgh"), [JAUNE], [barre]) == "〖abc〗【def】gh"
    assert guides._marquer(ligne("abcdefgh"), [JAUNE], [souligne]) == "【abcdef】gh"
    assert guides._marquer(ligne("abc", 100), [JAUNE]) == ""


def test_sommaire_et_annees_ecartes():
    assert not guides._utile("【Janvier 2027】") and not guides._utile("Chapitre 【premier】 ......... 12")
    assert guides._utile("Le code 【principal】 comporte 〖sept〗【cinq】 caractères")


def test_lots_ne_perdent_rien():
    lignes = [(n // 7, "x" * 300) for n in range(200)]
    lots = guides.lots(lignes)
    assert sum(lots, []) == lignes and max(sum(len(l) for _, l in b) for b in lots) <= guides.CARACTERES_LOT + 300


def test_changement_prouve_et_page_retrouvee():
    lot = [(12, "Le code principal comporte 〖sept〗 【cinq caractères au total】"), (14, "【Le recueil est hebdomadaire pour la dialyse】")]
    brut = {"changements": [
        {"texte": "Le recueil de la dialyse est hebdomadaire.", "citation": "Le recueil est hebdomadaire pour la dialyse"},
        {"texte": "Le code comporte cinq caractères.", "citation": "code principal comporte cinq caractères"},
        {"texte": "Le code comporte sept caractères.", "citation": "code principal comporte sept"},
        {"texte": "Le code passe de sept à cinq caractères.", "citation": "Le code principal comporte cinq caractères"},
        {"texte": "Inventé.", "citation": "une phrase absente du guide"},
        {"texte": "Le recueil passe à 35 jours.", "citation": "Le recueil est hebdomadaire pour la dialyse"}]}
    assert guides._controler(brut, lot) == [{"texte": "Le code comporte cinq caractères.", "page": 12},
                                            {"texte": "Le code passe de sept à cinq caractères.", "page": 12},
                                            {"texte": "Le recueil de la dialyse est hebdomadaire.", "page": 14}]


def test_guide_lu_puis_synthetise(monkeypatch, tmp_path):
    monkeypatch.setattr(principal, "ATTENTE", tmp_path)
    monkeypatch.setenv("LLM_LOCAL", "1")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    (tmp_path / "x.txt").write_text("page", "utf-8")
    a = guide(synthese={**synth(), "modele": "qwen3.5:9b", "version": principal.config.VERSION_SYNTHESE})
    monkeypatch.setattr(guides, "lire", lambda *x: {"document": "d", "pages": 1, "version": guides.VERSION, "points": [{"texte": "Nouvelle règle", "page": 3}]})
    monkeypatch.setattr(synthese, "synthetiser", lambda a, t, c, m: {**synth(resume=t), "modele": m, "version": principal.config.VERSION_SYNTHESE})
    principal.completer_syntheses([a], minutes=5)
    assert "- Nouvelle règle" in a["synthese"]["resume"] and not principal.a_refaire(a)


def test_guide_illisible_n_empeche_pas_la_synthese(monkeypatch, tmp_path):
    def echec(*x):
        raise OSError("coupure")
    monkeypatch.setattr(guides, "lire", echec)
    a = guide()
    principal.lire_guide(a, None, "m")
    assert a["echecs_guide"] == 1 and guides.completer(a, "page") == "page"


def test_un_lot_illisible_ne_perd_pas_les_autres(monkeypatch):
    lignes = [(1, "【" + "mot " * 3000 + "】"), (2, "【Le recueil est hebdomadaire pour la dialyse】")]
    monkeypatch.setattr(guides.sources, "telecharger", lambda *a: b"<main><a href='/g.pdf'>Guide</a></main>")
    monkeypatch.setattr(guides, "passages", lambda contenu: (lignes, 2))
    def interroger(consigne, demande):
        if "page 1" in demande:
            raise ValueError("coupée")
        return {"changements": [{"texte": "La dialyse est hebdomadaire.", "citation": "Le recueil est hebdomadaire pour la dialyse"}]}
    r = guides.lire(guide(), interroger)
    assert [p["page"] for p in r["points"]] == [2] and r["document"] == "https://www.atih.sante.fr/g.pdf"


def test_guides_refaits_en_premier_et_avis_en_dernier():
    avis = art(id="a", date="2026-12-18", synthese=synth(statut="avis"))
    texte = art(id="t", date="2026-12-17", synthese=synth())
    g = {**guide(synthese=synth()), "id": "g", "date": "2026-12-10"}
    assert [x["id"] for x in sorted([avis, texte, g], key=principal.priorite_refaite, reverse=True)] == ["g", "t", "a"]


def test_colonnes_de_phrases_lues_l_une_apres_l_autre():
    gauche, droite = ["la surveillance medicale", "peut etre realisee en", "partie a distance selon", "le projet de soins"], \
        ["association avec le MP 25", "est possible a condition", "de tracer les motifs du", "suivi dans le dossier"]
    page = [{"chars": ligne(g) + ligne(d, 400)} for g, d in zip(gauche, droite)]
    textes = ["".join(c["text"] for c in l) for l in guides._lignes(page)]
    assert textes == gauche + droite
    croix = [{"chars": ligne("Soins palliatifs") + ligne("X", 400) + ligne("X", 450)} for _ in range(5)]
    assert guides._lignes(croix) == [l["chars"] for l in croix]


def test_suppression_inventee_refusee():
    lot = [(53, "【les éventuelles modalités : modalité collective, modalité pluriprofessionnelle ;】"),
           (53, "〖les étapes de réalisation de l’appareillage (codes A, B, C) pour les actes〗"),
           (54, "【Les unités de crise ne peuvent pas être des unités ambulatoires】"),
           (55, "【Les actes renseignés dans ces RSS doivent toujours utiliser la nomenclature précédente】")]
    brut = {"changements": [
        {"texte": "Les modalités collective et pluriprofessionnelle ne sont plus renseignées.", "citation": "modalité collective, modalité pluriprofessionnelle"},
        {"texte": "Les étapes de réalisation de l'appareillage ne sont plus renseignées.", "citation": "les étapes de réalisation de l’appareillage"},
        {"texte": "Les unités de crise ne peuvent pas être ambulatoires.", "citation": "Les unités de crise ne peuvent pas être des unités ambulatoires"},
        {"texte": "Les unités de crise ne peuvent plus être ambulatoires.", "citation": "Les unités de crise ne peuvent pas être des unités ambulatoires"},
        {"texte": "Les actes des RSS de radiothérapie utilisent la nomenclature précédente.", "citation": "dans ces RSS doivent toujours utiliser la nomenclature précédente"}]}
    assert [c["texte"][:20] for c in guides._controler(brut, lot)] == ["Les étapes de réalis", "Les unités de crise "]


def test_lecture_ancienne_retiree_du_site():
    a = guide(nouveautes={"points": [{"texte": "Faux", "page": 1}]}, synthese=synth())
    guides.retirer_ancienne_lecture(a)
    assert "nouveautes" not in a and a["synthese"] is None and guides.a_lire(a)
    b = guide(nouveautes={"points": [], "version": guides.VERSION}, synthese=synth())
    guides.retirer_ancienne_lecture(b)
    assert b["synthese"]


def test_nombre_pris_dans_une_autre_page_refuse():
    lot = [(127, "【L'association avec le MP 25 est possible】"), (137, "【Prise en charge de situations à risque de détérioration clinique】")]
    citation = "Prise en charge de situations à risque"
    brut = {"changements": [{"texte": "Le MP 25 vise les situations à risque.", "citation": citation},
                            {"texte": "Un mode vise les situations à risque.", "citation": citation}]}
    assert [c["texte"][:7] for c in guides._controler(brut, lot)] == ["Un mode"]


def test_comparaison_sans_texte_barre_refusee():
    lot = [(10, "Sont exclues du dispositif :"), (10, "【 les activités d’expertises « médicolégales »】")]
    brut = {"changements": [{"texte": "Les expertises médicolégales sont incluses, alors qu'elles étaient exclues précédemment.",
                             "citation": "les activités d’expertises « médicolégales »"}]}
    assert guides._controler(brut, lot) == []
    assert guides.RE_PUCE.match("\uf0b7 les activités") and not guides.RE_PUCE.match("Le recueil")
