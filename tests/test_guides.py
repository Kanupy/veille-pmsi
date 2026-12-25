from veille import __main__ as principal
from veille import guides
from test_veille import art, synth

URL = "https://www.atih.sante.fr/recueillir-les-donnees/guides-et-documentations/guide-methodologique-mco-2027#v"
JAUNE = {"x0": 0, "x1": 60, "top": 0, "bottom": 10}


def guide(**k):
    return art(source="ATIH", titre="Guide méthodologique MCO 2027 : Version provisoire", url=URL, **k)


def ligne(mot, x=0):
    return [{"text": c, "x0": x + 10 * n, "x1": x + 10 * n + 10, "top": 0, "bottom": 10, "size": 10} for n, c in enumerate(mot)]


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


def test_colonnes_de_phrases_lues_l_une_apres_l_autre():
    gauche, droite = ["la surveillance medicale", "peut etre realisee en", "partie a distance selon", "le projet de soins"], \
        ["association avec le MP 25", "est possible a condition", "de tracer les motifs du", "suivi dans le dossier"]
    page = [{"chars": ligne(g) + ligne(d, 400)} for g, d in zip(gauche, droite)]
    textes = ["".join(c["text"] for c in l) for l in guides._lignes(page)]
    assert textes == gauche + droite
    croix = [{"chars": ligne("Soins palliatifs") + ligne("X", 400) + ligne("X", 450)} for _ in range(5)]
    assert guides._lignes(croix) == [l["chars"] for l in croix]


def test_seules_les_versions_completes_sont_lues():
    assert guides.a_lire(guide()) and guides.a_lire(guide(nouveautes={"points": [], "version": 2}))
    assert not guides.a_lire({**guide(), "titre": "Guide méthodologique HAD 2027 : Correction version provisoire"})
    assert not guides.a_lire({**guide(), "titre": "Guide méthodologique HAD 2027 : Fichier GHPC"})
    assert not guides.a_lire(guide(nouveautes={"version": guides.VERSION})) and not guides.a_lire(guide(echecs_guide=3))


def test_paragraphes_recolles_sans_changer_un_mot():
    haut, bas = ligne("abc"), [{**c, "top": 12, "bottom": 22} for c in ligne("def")]
    loin = [{**c, "top": 80, "bottom": 90} for c in ligne("ghi")]
    assert guides._suit(haut, bas) and not guides._suit(haut, loin) and not guides._suit(bas, haut)
    assert guides._joindre("Le code 【comporte cinq】", "【caractères】 au total") == "Le code 【comporte cinq caractères】 au total"
    assert guides._joindre("〖sept〗", "【cinq】") == "〖sept〗 【cinq】"
    assert guides._lisible("\uf0b7 【les séquences】") == "• 【les séquences】"


def test_presentation_du_guide_sans_llm():
    texte = "Guide\nMise en ligne\nLe document ci-joint est applicable à partir du 1er janvier 2027. Suite."
    s = guides.presenter(guide(), texte)
    assert s["resume"].startswith("Le document ci-joint") and s["actions"] == [] and s["points_cles"] == []
    assert [d["date"] for d in s["dates"]] == ["2027-01-01"]


def test_ancienne_lecture_remplacee_et_semaine_a_reecrire(monkeypatch, tmp_path):
    monkeypatch.setattr(principal, "ATTENTE", tmp_path)
    monkeypatch.setattr(guides, "lire", lambda a: {"document": "d", "pages": 1, "version": guides.VERSION, "passages": []})
    a = guide(nouveautes={"points": [{"texte": "Faux", "page": 1}], "version": 2}, synthese=synth(resume="Faux"))
    lundi = principal.hebdo.lundi(a["date"])
    base = {"articles": [a], "semaines": [{"lundi": lundi, "synthese": {"resume": "Faux"}, "empreinte": "x"},
                                          {"lundi": "2020-01-06", "synthese": {"resume": "Autre"}, "empreinte": "y"}]}
    principal.lire_guides(base)
    assert "points" not in a["nouveautes"] and a["synthese"]["modele"] == "aucun" and not principal.a_refaire(a)
    assert base["semaines"][0]["synthese"] is None and base["semaines"][1]["synthese"]


def test_guide_illisible_garde_sa_presentation(monkeypatch, tmp_path):
    def echec(*x):
        raise OSError("coupure")
    monkeypatch.setattr(principal, "ATTENTE", tmp_path)
    monkeypatch.setattr(guides, "lire", echec)
    a = guide(synthese=None)
    principal.lire_guides({"articles": [a]})
    assert a["echecs_guide"] == 1 and a["synthese"] and guides.a_lire(a)


def test_avis_refaits_en_dernier():
    avis = art(id="a", date="2026-12-18", synthese=synth(statut="avis"))
    texte = art(id="t", date="2026-12-17", synthese=synth())
    assert [x["id"] for x in sorted([avis, texte], key=principal.priorite_refaite, reverse=True)] == ["t", "a"]
