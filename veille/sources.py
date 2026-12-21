"""Collecte : chaque source rend une liste d'articles au même format."""
import io
import re
import tarfile
import time
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import config

ATIH = "https://www.atih.sante.fr"
BO = "https://bulletins-officiels.social.gouv.fr"
DILA = "https://echanges.dila.gouv.fr/OPENDATA/JORF/"
RE_JO = re.compile(r"JORF_\d{8}-\d{6}\.tar\.gz")
PDF_MAX = 15_000_000

_session = requests.Session()
# En-têtes d'un navigateur : certains pare-feu refusent (403) les requêtes qui n'en ont pas.
_session.headers.update({
    "User-Agent": config.USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.5",
})
# Coupures de connexion passagères (« Remote end closed connection ») : jusqu'à 5 nouvelles
# tentatives espacées de 5, 10, 20, 40 puis 80 s, soit environ 2 min 30 de patience.
_session.mount("https://", HTTPAdapter(max_retries=Retry(
    total=5, backoff_factor=5, status_forcelist=[429, 500, 502, 503, 504])))
_dernier = {}


def telecharger(url, limite=None):
    hote = urlsplit(url).hostname
    if hote in _dernier:
        pause = _dernier[hote] + config.DELAIS.get(hote, config.DELAI_DEFAUT) - time.monotonic()
        time.sleep(max(0, pause))
    try:
        with _session.get(url, timeout=60, stream=True) as r:
            r.raise_for_status()
            morceaux, taille = [], 0
            for m in r.iter_content(65536):
                taille += len(m)
                if limite and taille > limite:
                    raise ValueError("fichier trop volumineux")
                morceaux.append(m)
            return b"".join(morceaux)
    finally:
        _dernier[hote] = time.monotonic()


def soupe(contenu):
    return BeautifulSoup(contenu, "html.parser")


def propre(texte):
    return re.sub(r"\s+", " ", texte or "").strip()


def texte_html(fragment):
    return propre(soupe(fragment or "").get_text(" "))


def date_fr(texte):
    """Première date jj/mm/aaaa, jj.mm.aaaa ou jj/mm/aa, au format ISO."""
    m = re.search(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4}|\d{2})\b", texte or "")
    if not m:
        return None
    j, mois, a = (int(x) for x in m.groups())
    try:
        return date(a + 2000 if a < 100 else a, mois, j).isoformat()
    except ValueError:
        return None


def ancre(texte):
    s = unicodedata.normalize("NFD", texte.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:100]


def article(source, titre, url, jour, extrait="", texte=None):
    titre, extrait = propre(titre), propre(extrait)
    return {"source": source, "titre": titre, "url": url, "date": jour,
            "extrait": extrait if len(extrait) <= 300 else extrait[:299].rsplit(" ", 1)[0] + "…",
            "champs": config.detecter_champs(titre + " " + extrait), "texte": texte}


def recent(jour, jours=config.JOURS_MAX):
    return bool(jour) and jour >= (date.today() - timedelta(days=jours)).isoformat()


def filtrer(articles):
    return [a for a in articles if recent(a["date"])
            and config.est_pertinent(a["titre"] + " " + a["extrait"])]


def exiger(articles, page):
    """Une page sans aucun article signale un changement de mise en page."""
    if not articles:
        raise ValueError(f"aucun article trouvé sur {page}, la page a peut-être changé")
    return articles


# --- ATIH ---------------------------------------------------------------------

def lire_atih_actualites(html):
    sortie = []
    for a in soupe(html).select("a.actualite[href]"):
        titre, jour = a.select_one(".actualite__titre"), a.select_one(".actualite__date--debut")
        if titre and jour:
            sortie.append(article("ATIH", titre.get_text(" "), urljoin(ATIH, a["href"]),
                                  date_fr(jour.get_text())))
    return sortie


def lire_atih_guide(html, url):
    """Une page de guide donne un article par rubrique « Mise en ligne du … »."""
    page = soupe(html)
    zone = page.find("main") or page
    h1 = zone.find("h1")
    nom = propre(h1.get_text(" ")) if h1 else url.rsplit("/", 1)[-1]
    sortie = []
    for h in zone.find_all(["h2", "h3"]):
        intitule = propre(h.get_text(" "))
        jour = date_fr(intitule)
        if not jour or not re.search(r"mise (en ligne|à jour)", intitule, re.I):
            continue
        blocs = []
        for voisin in h.find_next_siblings():
            if voisin.name in ("h1", "h2", h.name):
                break
            blocs.append(voisin.get_text(" "))
        texte = propre(" ".join(blocs))
        detail = propre(intitule.split(":", 1)[1]) if ":" in intitule else "mise en ligne"
        sortie.append(article("ATIH", f"{nom} : {detail}",
                              f"{url}#{h.get('id') or ancre(intitule)}", jour, texte,
                              f"{nom}\n{intitule}\n{texte}"))
    return sortie


def atih():
    articles = exiger(lire_atih_actualites(telecharger(ATIH + "/actualites")), "ATIH")
    index = "/recueillir-les-donnees/guides-et-documentations"
    pages = {urljoin(ATIH, a["href"]) for a in
             soupe(telecharger(ATIH + index)).select(f'a[href*="{index}/"]')}
    pages |= {i["url"] for i in lire_rss(telecharger(ATIH + "/rss.xml"), "ATIH") if index in i["url"]}
    for url in sorted(pages):
        articles += lire_atih_guide(telecharger(url), url)
    return [a for a in articles if recent(a["date"])]


# --- Flux RSS -----------------------------------------------------------------

def lire_rss(xml, source):
    sortie, aujourdhui = [], date.today().isoformat()
    for i in ET.fromstring(xml).iter("item"):
        try:
            jour = parsedate_to_datetime(i.findtext("pubDate")).date().isoformat()
        except (TypeError, ValueError):
            jour = aujourdhui
        lien = propre(i.findtext("link"))
        if lien.startswith("https://"):
            # Certains flux publient des dates futures erronées, d'où le min().
            sortie.append(article(source, texte_html(i.findtext("title")), lien, min(jour, aujourdhui),
                                  texte_html(i.findtext("description"))))
    return sortie


def rss(source, *urls):
    return filtrer([a for u in urls for a in exiger(lire_rss(telecharger(u), source), u)])


# Deux flux suivis séparément, pour qu'une panne de l'un n'empêche pas de lire l'autre.
# Les textes des deux restent publiés sous le même nom de source.
def bo_sante():
    return rss("Ministère / BO Santé", BO + "/rss.xml")


def ministere():
    return rss("Ministère / BO Santé", "https://sante.gouv.fr/rss.xml")


def has():
    base = "https://www.has-sante.fr/feed/Rss2.jsp?id="
    return rss("HAS", base + "p_3082237", base + "p_3113093")


# --- Pages HTML ---------------------------------------------------------------

def lire_ameli(html):
    sortie = []
    for n in soupe(html).select("article[about]"):
        jour, lien = n.select_one(".date-actus"), n.select_one(".titre-actus a")
        chapo = n.select_one(".wrapper-content")
        if jour and lien:
            sortie.append(article("Assurance Maladie", lien.get_text(" "),
                                  urljoin("https://www.ameli.fr", lien["href"]),
                                  date_fr(jour.get_text()), chapo.get_text(" ") if chapo else ""))
    return sortie


def ameli():
    return filtrer(exiger(lire_ameli(telecharger("https://www.ameli.fr/etablissement/actualites")), "ameli.fr"))


def lire_fhf(html):
    sortie = []
    for n in soupe(html).select("article[about]"):
        jour, titre = n.select_one(".card-info"), n.select_one(".card-title")
        chapo = n.select_one(".field--name-field-teaser")
        if jour and titre:
            sortie.append(article("FHF", titre.get_text(" "), urljoin("https://www.fhf.fr", n["about"]),
                                  date_fr(jour.get_text()), chapo.get_text(" ") if chapo else ""))
    return sortie


def fhf():
    base = "https://www.fhf.fr/actualites/"
    return filtrer([a for p in ("articles", "communiques-de-presse")
                    for a in exiger(lire_fhf(telecharger(base + p)), base + p)])


def fhp():
    return rss("FHP", "https://fhp.fr/feed/")


# --- Journal officiel (open data de la DILA, sans clé) --------------------------

def lire_archive_jo(contenu):
    """Textes pertinents d'une archive quotidienne, lue en mémoire sans extraction."""
    retenus, corps = {}, {}
    with tarfile.open(fileobj=io.BytesIO(contenu), mode="r:gz") as t:
        for m in t:
            if not m.isfile() or not m.name.endswith(".xml"):
                continue
            if "/texte/version/" in m.name:
                x = ET.fromstring(t.extractfile(m).read())
                titre, jour = propre(x.findtext(".//TITREFULL")), x.findtext(".//DATE_PUBLI")
                # L'archive contient aussi d'anciens textes retouchés : on les ignore.
                if recent(jour, config.JOURS_MAX_JO) and config.est_pertinent(titre):
                    debut = " ".join(propre(" ".join(n.itertext()))
                                     for tag in ("NOTICE", "VISAS") for n in x.iter(tag))
                    retenus[x.findtext(".//ID")] = (titre, jour, debut)
            elif "/article/" in m.name:
                x = ET.fromstring(t.extractfile(m).read())
                parent, bloc = x.find(".//CONTEXTE/TEXTE"), x.find("BLOC_TEXTUEL")
                if parent is not None and bloc is not None:
                    num = propre(x.findtext(".//META_ARTICLE/NUM"))
                    corps.setdefault(parent.get("cid"), []).append(
                        (m.name, f"Article {num} : " + propre(" ".join(bloc.itertext()))))
    return [article("Journal officiel", titre, f"https://www.legifrance.gouv.fr/jorf/id/{cid}", jour, "",
                    "\n".join([titre, debut] + [c for _, c in sorted(corps.get(cid, []))]))
            for cid, (titre, jour, debut) in retenus.items()]


def journal_officiel(etat):
    noms = exiger(sorted(set(RE_JO.findall(telecharger(DILA).decode("utf-8", "replace")))), DILA)
    seuil = "JORF_" + (date.today() - timedelta(days=config.JOURS_MAX_JO)).strftime("%Y%m%d")
    depuis = max(etat.get("jo_derniere_archive", ""), seuil)
    articles, derniere = [], depuis
    for nom in (n for n in noms if n > depuis):
        articles += lire_archive_jo(telecharger(DILA + nom))
        derniere = nom
    # Enregistré seulement si toutes les archives ont été lues : rien n'est sauté.
    etat["jo_derniere_archive"] = derniere
    return articles


# --- Texte intégral transmis au LLM ---------------------------------------------

def liens_pdf(page, zone, url):
    """Documents joints du même site. La HAS n'affiche pas l'extension .pdf dans ses liens."""
    base = page.find("base", href=True)
    racine, hote, liens = urljoin(url, base["href"]) if base else url, urlsplit(url).hostname, []
    for a in zone.select("a[href]"):
        lien = urljoin(racine, a["href"])
        est_pdf = urlsplit(lien).path.lower().endswith(".pdf") or \
            re.match(r"télécharger (l.avis|la décision|le document)", propre(a.get_text(" ")), re.I)
        if est_pdf and urlsplit(lien).hostname == hote and lien not in liens:
            liens.append(lien)
    return liens


def pdf_affiche(html, url):
    """Adresse du PDF qu'une page affiche dans sa visionneuse, sur le même site."""
    base = soupe(html).find("base", href=True)
    racine = urljoin(url, base["href"]) if base else url
    for chemin in re.findall(r"""[^"'\s=]+\.pdf""", html):
        lien = urljoin(racine, chemin)
        if urlsplit(lien).hostname == urlsplit(url).hostname:
            return lien
    raise ValueError("aucun PDF sur la page")


def texte_integral(url):
    page = soupe(telecharger(url))
    zone = page.find("main") or page.find("article") or page.body or page
    for n in zone.select("nav, script, style, form"):
        n.decompose()
    textes = [zone.get_text(" ", strip=True)]
    for lien in liens_pdf(page, zone, url)[:2]:
        try:
            contenu = telecharger(lien, PDF_MAX)
            if not contenu.lstrip().startswith(b"%PDF"):  # HAS : le PDF est sur la page suivante
                contenu = telecharger(pdf_affiche(contenu.decode("utf-8", "replace"), lien), PDF_MAX)
            pages = PdfReader(io.BytesIO(contenu)).pages
            textes.append("Document joint :\n" + "\n".join(p.extract_text() or "" for p in pages[:40]))
        except Exception as e:  # un PDF illisible ne doit pas bloquer la synthèse
            print(f"  PDF ignoré ({type(e).__name__}) : {lien}")
    return "\n\n".join(textes)[:config.CARACTERES_MAX]


SOURCES = {"ATIH": atih, "Journal officiel": journal_officiel, "BO Santé": bo_sante,
           "Ministère de la Santé": ministere,
           "Assurance Maladie": ameli, "HAS": has, "FHF": fhf, "FHP": fhp}
