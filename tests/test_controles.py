import pytest

from veille import controles, hebdo, synthese
from test_veille import art, synth

SOURCE = ("Article 1 : le code suivant est ajouté : 3139879 Implants mammaires, pris en charge en sus des prestations "
          "d'hospitalisation. Article 2 : Le présent arrêté prend effet à compter du treizième jour suivant la date de sa publication.")
AVIS = ("Avis n°2026.0083/AC/SEAP du 17 décembre 2026 du collège de la HAS relatif à l’inscription sur la LAP "
        "mentionnée à l’article L. 162-1-7 du CSS, de l’anuscopie haute résolution")


@pytest.mark.parametrize("texte,sens,importance", [
    ("La HAS donne un avis favorable à l’inscription", "favorable à", "moyenne"),
    ("La HAS donne un avis défavorable à l’inscription", "défavorable à", "faible"),
    ("La HAS émet un avis favorable pour A et un avis défavorable pour B", "partagé sur", "moyenne")])
def test_avis_has_n_est_pas_une_decision(texte, sens, importance):
    a = art(source="HAS", titre=AVIS)
    r = controles.appliquer_regles(synth(importance="forte", titre_court="Inscription à la LAP", actions=["Mettre à jour la LAP"]), a, texte)
    assert r["titre_court"] == f"Avis HAS {sens} l'inscription de l'anuscopie haute résolution"
    assert r["statut"] == "avis" and r["importance"] == importance and r["actions"] == []


def test_regle_avis_limitee_aux_actes():
    r = controles.appliquer_regles(synth(importance="forte"), art(source="HAS", titre="Décision approuvant une convention"), "x")
    assert r["importance"] == "forte" and "statut" not in r


@pytest.mark.parametrize("texte,attendu", [
    (SOURCE, "2026-12-30"),
    ("Entrée en vigueur : le texte entre en vigueur le lendemain de sa publication.", "2026-12-18"),
    ("Il entre en vigueur le premier jour du mois suivant celui de sa publication.", "2027-01-01"),
    ("Il entre en vigueur le 1er mars 2027.", None),
    ("La demande est faite le lendemain de sa publication.", None)])
def test_echeance_relative(texte, attendu):
    assert controles.date_relative(art(source="Journal officiel", date="2026-12-17"), texte) == attendu
    assert controles.date_relative(art(source="HAS", date="2026-12-17"), texte) is None


def test_regles_rejouables():
    a = art(source="Journal officiel", date="2026-12-17")
    r = synth(resume="Ajout d'un code. À faire avant la fin du mois.", points_cles=["Pris en charge hors hospitalisation", "Code ajouté"])
    r = controles.appliquer_regles(r, a, SOURCE)
    assert r["resume"] == "Ajout d'un code." and r["points_cles"] == ["Code ajouté"] and len(r["dates"]) == 1
    assert controles.appliquer_regles(dict(r), a, SOURCE) == r


def test_denombrement_non_ecrit_retire():
    assert controles.sans_comptes("Radiation de 14 codes LPP", SOURCE) == "Radiation de codes LPP"
    assert controles.sans_comptes("Un arrêté radie treize spécialités.", SOURCE) == "Un arrêté radie des spécialités."
    assert controles.sans_comptes("14 codes ajoutés", SOURCE) == "Des codes ajoutés"
    assert controles.sans_comptes("Radiation de 14 codes", "liste de 14 codes") == "Radiation de 14 codes"
    assert controles.sans_comptes("Volume minimal de 50 actes", SOURCE) == "Volume minimal de 50 actes"


def test_resume_garde_un_sujet():
    a = art(titre="Arrêté du 1er décembre 2026")
    r = controles.appliquer_regles(synth(resume="À faire avant la fin du mois. Il ajoute un code."), a, SOURCE)
    assert r["resume"] == "Arrêté du 1er décembre 2026. Il ajoute un code."
    assert controles.appliquer_regles(dict(r), a, SOURCE)["resume"] == r["resume"]


def test_citation_doit_exister():
    n = controles.norme("Les pro-\nduits sont pris en  charge en sus des prestations d’hospitalisation")
    assert controles.citation_presente("produits sont pris en charge en sus", n)
    assert not controles.citation_presente("produits sont radiés de la liste", n)
    assert not controles.citation_presente("en sus", n)
    assert controles.citation_presente("Les produits ... en sus des prestations", n)
    assert not controles.citation_presente("Les produits ... sont radiés de la liste", n)


def test_relecture_retire_ce_qui_n_est_pas_prouve():
    r = synth(titre_court="Implants mammaires en sus", resume="Un code est ajouté. Il est retiré ensuite.", points_cles=["Code 3139879"],
              actions=["Intégrer le code", "Former les équipes", "Retirer le code"])
    bonne = "le code suivant est ajouté : 3139879 Implants mammaires"
    verdicts = [(1, bonne, "confirme"), (2, bonne, "confirme"), (3, bonne, "contredit"),
                ("4", "une citation inventée par le modèle", "confirme")]
    r = controles.relire(r, SOURCE, lambda c, d: {"controles": [{"n": n, "citation": x, "verdict": v} for n, x, v in verdicts],
                                                  "actions": [{"n": "A1", "appui": 2}, {"n": 2, "appui": 0}, {"n": 3, "appui": 3}]})
    assert r["titre_court"] and r["resume"] == "Un code est ajouté." and r["points_cles"] == [] and r["actions"] == ["Intégrer le code"]
    assert r["relecture"] == {"controlees": 7, "retirees": 4}


def test_synthese_gardee_si_relecture_impossible(monkeypatch):
    reponses = iter([{"resume": "Un code est ajouté."}, {"rien": 1}])
    monkeypatch.setattr(synthese, "appeler", lambda *a: next(reponses))
    r = synthese.synthetiser(art(source="Journal officiel", date="2026-12-17"), SOURCE, "cle", "m")
    assert r["resume"] == "Un code est ajouté." and "relecture" not in r and r["dates"][0]["date"] == "2026-12-30"


def test_semaine_chiffre_absent_du_texte_cite():
    a, b = art(id="a", synthese=synth(resume="20 codes ajoutés.")), art(id="b", synthese=synth(resume="Hausse de 19 euros."))
    r = {"titre": "", "resume": "Des codes sont ajoutés.", "points_cles": [
        {"texte": "Hausse de 19 euros", "textes": ["a"]}, {"texte": "20 codes ajoutés", "textes": ["a"]}, {"texte": "Sans source", "textes": []}]}
    assert [p["texte"] for p in hebdo._verifier(r, "20 codes ajoutés, 19 euros", [a, b])["points_cles"]] == ["20 codes ajoutés"]


def test_resume_sans_liaison_orpheline_et_actions_a_l_infinitif():
    assert controles.sans_liaison("Par ailleurs, la HAS est favorable.") == "La HAS est favorable."
    assert controles.sans_liaison("La HAS est favorable. Enfin, rien.") == "La HAS est favorable. Enfin, rien."
    ok = lambda x: bool(controles.RE_CONSIGNE.match(x))
    assert ok("Mettre à jour le LPP") and ok("Ne pas coder l'acte") and ok("S'assurer du suivi") and not ok("Radié le code 3423161")


def test_debut_de_periode_ajoute_et_dates_passees_ecartees():
    texte = "Le recueil s'étend du 1er février au 31 mars 2027. Formation du 3 au 5 mai 2027."
    r = {"dates": [{"date": "2024-01-04", "objet": "Fin de l'autorisation"}, {"date": "2027-03-31", "objet": "Clôture"}]}
    for _ in range(2):  # rejoué à chaque publication, sans doublon
        r = controles.sans_dates_passees(controles.ajouter_debuts(r, texte), {"date": "2026-12-15"})
    assert [(d["date"], d["objet"]) for d in r["dates"]] == [
        ("2027-02-01", "Début de la période qui se termine le 31 mars 2027"), ("2027-03-31", "Clôture")]


def test_liste_de_champs_incomplete_retiree():
    titre = ("Arrêté relatif au recueil en hospitalisation à domicile, en médecine, chirurgie, obstétrique et odontologie "
             "et en soins médicaux et de réadaptation")
    assert controles.champs_oublies("Le recueil HAD et SMR change.", titre) == {"MCO"}
    assert not controles.champs_oublies("Le recueil MCO, HAD et SMR change.", titre)
    assert not controles.champs_oublies("Le catalogue change en SMR.", titre)  # une disposition propre à un champ
    assert not controles.champs_oublies("Le recueil HAD et SMR change.", "Arrêté relatif aux tarifs")
    assert controles.champs_du_titre({"titre": titre, "champs": ["SMR", "HAD"]}) == ["MCO", "SMR", "HAD"]
    h = {"resume": "Le recueil HAD et SMR change. La HAS est favorable.",
         "points_cles": [{"texte": "Recueil HAD et SMR modifié.", "textes": ["a"]}, {"texte": "Avis favorable.", "textes": ["b"]}]}
    hebdo.retirer_champs_oublies(h, {"a": titre, "b": "Avis"})
    assert h["resume"] == "La HAS est favorable." and [p["textes"] for p in h["points_cles"]] == [["b"]]


@pytest.mark.parametrize("source,titre,action,gardee", [
    ("FHF", "PLFSS 2027", "Mettre à jour les tarifs des séjours", False),
    ("Journal officiel", "Arrêté fixant pour l'année 2026 le montant des dotations régionales", "Vérifier les logiciels de facturation", False),
    ("Journal officiel", "Arrêté fixant pour l'année 2026 l'objectif de dépenses d'assurance maladie", "Vérifier les logiciels de facturation", False),
    ("Journal officiel", "Arrêté fixant les tarifs nationaux des prestations d'hospitalisation", "Mettre à jour les tarifs des GHS", True),
    ("Journal officiel", "Décret relatif au financement", "Réintégrer dans l’ONDAM 2026 les crédits des séjours", False),
    ("Journal officiel", "Décret relatif au financement", "Vérifier que le recueil des données d’activité est conforme", True),
    ("ATIH", "Transmission DRUIDES", "Autoriser l'accès au dépôt sur le port 443 pour DRUIDES", False),
    ("ATIH", "Transmission DRUIDES", "Passer à la version MAGIC 5.12.1", True),
    ("ATIH", "CIM-10 2027", "Télécharger la nomenclature CIM-10 2027", True),
    ("Journal officiel", "Arrêté", "Inclure le code UCD 130MG PERF FL26ML", False),
    ("Journal officiel", "Arrêté", "Inclure les codes UCD 3400890054430 et 3400890054447", True),
    ("ATIH", "Actualité", "Consulter le replay du webinaire", False),
])
def test_actions_a_la_portee_d_un_dim(source, titre, action, gardee):
    assert controles.actions_dim([action], {"source": source, "titre": titre}) == ([action] if gardee else [])


def test_action_retiree_d_un_texte_l_est_de_sa_semaine():
    from veille import hebdo
    a = {"id": "a", "source": "ATIH", "titre": "T", "date": "2026-10-27", "synthese": synth(actions=["Coder"])}
    h = {"titre": "T", "resume": "R", "points_cles": [], "actions": ["Coder", "Redresser l'ONDAM"], "version": 2}
    s = hebdo.semaines([a], [{"lundi": "2026-10-26", "synthese": h, "empreinte": None}], None, None, 0)
    assert s[0]["synthese"]["actions"] == ["Coder"]


@pytest.mark.parametrize("titre,code", [
    ("Arrêté modifiant la liste des spécialités pharmaceutiques prises en charge en sus des prestations d’hospitalisation", "UCD"),
    ("Arrêté fixant la liste des produits et prestations mentionnés à l'article L. 165-1 pris en charge en sus des prestations d'hospitalisation", "LPP"),
])
def test_liste_en_sus_garde_une_action(titre, code):
    a = art(source="Journal officiel", titre=titre)
    r = controles.appliquer_regles(synth(actions=["Prévenir les prescripteurs"]), a, "texte")
    assert len(r["actions"]) == 1 and code in r["actions"][0]
    assert controles.appliquer_regles(r, a, "texte")["actions"] == r["actions"]
    r = controles.appliquer_regles(synth(actions=["Intégrer le code LPP 3139879"]), a, "texte 3139879")
    assert r["actions"] == ["Intégrer le code LPP 3139879"]
    assert controles.action_en_sus(art(titre="CIM-10 2027")) == []
