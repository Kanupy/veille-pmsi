"""Guides méthodologiques de l'ATIH : ce qui change est surligné en jaune dans le PDF. Ces passages sont reproduits
mot pour mot, sans LLM : reformulés par le modèle, trop d'entre eux devenaient des contresens."""
import io
import re
from collections import Counter
from datetime import date

from . import config, controles, sources

ESSAIS_MAX = 3
VERSION = 3  # à augmenter pour relire les guides déjà lus


def concerne(article):
    """Une version complète d'un guide méthodologique, pas une correction ni un fichier isolé."""
    return (article["source"] == "ATIH" and "/guides-et-documentations/" in article["url"]
            and bool(re.match(r"guide m[ée]thodologique", article["titre"], re.I))
            and bool(re.search(r"version", article["titre"], re.I))
            and not re.search(r"correcti|fichier|erratum", article["titre"], re.I))


def a_lire(article):
    return (concerne(article) and (article.get("nouveautes") or {}).get("version", 1) < VERSION
            and article.get("echecs_guide", 0) < ESSAIS_MAX)


def _jaune(couleur):
    """Jaune vif, en RVB ou en CMJN."""
    if not isinstance(couleur, (list, tuple)):
        return False
    if len(couleur) == 3:
        r, v, b = couleur
        return r > .9 and v > .85 and b < .65
    return len(couleur) == 4 and couleur[2] > .4 and max(couleur[0], couleur[1], couleur[3]) < .15


def _utile(ligne):
    """Écarte le sommaire et les lignes où seule l'année ou un numéro est surligné."""
    marque = " ".join(re.findall(r"[【〖](.*?)[】〗]", ligne))
    return not re.search(r"\.{5,}\s*\d*\s*】?\s*$", ligne) and bool(re.search(r"[^\W\d_]{3,}", marque)) \
        and not re.fullmatch(rf"\W*(?:version provisoire|provisoire|(?:{'|'.join(controles.MOIS)})\W+\d*)\W*", marque, re.I)

RE_PUCE = re.compile(r"[-–•▪❑○✓\uf000-\uf0ff]")
RE_TITRE = re.compile(r"\d+(?:\.\d+)+\.? +[A-ZÀ-Ý]")
PARTOUT = [{"x0": 0, "x1": 10_000, "top": 0, "bottom": 10_000}]


def passages(contenu):
    """[(page, paragraphe)] des passages surlignés, le texte ajouté entre 【 et 】, le texte barré entre 〖 et 〗, et le
    nombre de pages du PDF. Un élément de liste suit la ligne qui annonce la liste : « Sont exclues : » en change le sens."""
    import pdfplumber  # lent à charger, et inutile sans guide à lire
    sortie, annonce = [], None  # annonce : (page, ligne) de la dernière ligne terminée par « : »
    with pdfplumber.open(io.BytesIO(contenu)) as pdf:
        total = len(pdf.pages)
        for page in pdf.pages:
            zones = [r for r in page.rects if r.get("fill") and _jaune(r.get("non_stroking_color"))]
            traits = [t for t in page.rects + page.lines if t["bottom"] - t["top"] < 1.6 and t["x1"] - t["x0"] > 2]
            deja, dessus = None, None  # annonce déjà écrite pour cette page ; ligne retenue juste au-dessus
            for caracteres in _lignes(page.extract_text_lines(return_chars=True)):
                marquee = _marquer(caracteres, zones, traits)
                garde = bool(marquee) and _utile(marquee)
                brute = re.sub("[【】]", "", _marquer(caracteres, PARTOUT))
                puce = bool(RE_PUCE.match(brute))
                if garde and puce and annonce and annonce != deja and page.page_number - annonce[0] <= 1:
                    sortie.append((page.page_number, annonce[1]))
                    deja = annonce
                if garde:
                    if dessus and not puce and not RE_TITRE.match(brute) and _suit(dessus, caracteres):
                        sortie[-1] = (page.page_number, _joindre(sortie[-1][1], marquee))
                    else:
                        sortie.append((page.page_number, marquee))
                dessus = caracteres if garde else None
                if brute.endswith(":") and not puce:
                    annonce = (page.page_number, brute)
                    deja = annonce if garde else deja
                elif RE_TITRE.match(brute):
                    annonce = None
            page.close()  # libère la mémoire : un guide dépasse 150 pages
    return [(p, _lisible(t)) for p, t in sortie], total


def _suit(dessus, dessous):
    """Vrai si une ligne prolonge celle du dessus : même colonne, interligne ordinaire."""
    ecart, hauteur = dessous[0]["top"] - dessus[0]["top"], dessus[0]["bottom"] - dessus[0]["top"]
    return 0 < ecart < 1.9 * hauteur and dessous[0]["x0"] < dessus[-1]["x1"] and dessus[0]["x0"] < dessous[-1]["x1"]


def _joindre(avant, apres):
    texte = f"{avant} {apres}"
    return re.sub("】 【|〗 〖", " ", texte)


def _lisible(texte):
    """Les puces des polices de symboles deviennent un point médian lisible partout."""
    return re.sub(r"[\uf000-\uf0ff]\s*", "• ", texte).strip()


BLANC_COLONNE = 8   # points entre deux colonnes, au moins
LIGNES_COLONNE = 4  # lignes alignées au même endroit pour reconnaître une colonne


def _lignes(lignes):
    """Caractères de chaque ligne. Dans un tableau, les colonnes de texte sont lues l'une après l'autre :
    lues d'un trait, leurs phrases se mélangent. Les tableaux de codes ou de croix restent lus ligne par ligne."""
    lignes = [l["chars"] for l in lignes]
    departs = Counter(x for c in lignes for x in {round(c[n]["x0"]) for n in _blancs(c)})
    colonnes = []
    for x in sorted(departs):
        if departs[x] + departs[x + 1] >= LIGNES_COLONNE and (not colonnes or x - colonnes[-1] > 2):
            colonnes.append(x)
    decoupees = [(c, _decouper(c, colonnes)) for c in lignes]
    if not _phrases_en_colonnes([m for _, m in decoupees if m]):
        return lignes
    sortie, larges, tableau = [], [], []
    for c, morceaux in decoupees + [(None, None)]:
        if morceaux:
            tableau.append(morceaux)
            continue
        if tableau:  # une ligne de pleine largeur termine le tableau
            # Juste avant des colonnes, quelques lignes larges sont des colonnes trop serrées : illisibles.
            sortie += (larges if len(larges) > 4 else []) + [m[rang] for rang in range(len(colonnes) + 1) for m in tableau if rang in m]
            larges, tableau = [], []
        larges += [c] if c else []
    return sortie + larges


def _phrases_en_colonnes(tableau):
    """Vrai si deux colonnes au moins contiennent des phrases, et pas seulement des codes ou des croix."""
    tailles = {}
    for morceaux in tableau:
        for rang, c in morceaux.items():
            tailles.setdefault(rang, []).append(len(c))
    moyennes = [sum(t) / len(t) for t in tailles.values() if len(t) >= LIGNES_COLONNE]
    # Une colonne de codes : chaque ligne se lit avec son libellé, on ne sépare pas les colonnes.
    return sum(m >= 15 for m in moyennes) >= 2 and min(moyennes) >= 5


def _blancs(c):
    """Positions des caractères précédés d'un grand blanc, sauf après une puce ou un numéro."""
    return [n for n in range(4, len(c)) if c[n]["x0"] - c[n - 1]["x1"] > BLANC_COLONNE]


def _decouper(c, colonnes):
    """{colonne: caractères} ; None si la ligne traverse une limite de colonne sans blanc."""
    morceaux, precedent = {}, None
    for n, car in enumerate(c):
        rang = sum(car["x0"] >= x - 1 for x in colonnes)
        if precedent and rang != precedent[0]:
            if n < 6:  # un tiret, une puce ou un numéro en début de ligne n'est pas une colonne
                morceaux = {rang: c[:n]}
            elif car["x0"] - precedent[1]["x1"] < 3.5:  # une espace fait environ 3 points
                return None
        morceaux.setdefault(rang, []).append(car)
        precedent = rang, car
    return morceaux


OUVRE, FERME = {"nouveau": "【", "barre": "〖"}, {"nouveau": "】", "barre": "〗"}


def _marquer(caracteres, zones, traits=()):
    """Texte d'une ligne avec ses passages surlignés et barrés ; vide si rien n'y a changé."""
    def etat(c):
        x, y, h = (c["x0"] + c["x1"]) / 2, (c["top"] + c["bottom"]) / 2, c["bottom"] - c["top"]
        # Un trait à mi-hauteur barre le texte ; plus bas, il le souligne.
        if any(t["x0"] - .5 <= x <= t["x1"] + .5 and abs((t["top"] + t["bottom"]) / 2 - y) < h * .2 for t in traits):
            return "barre"
        return "nouveau" if any(z["x0"] - 1 <= x <= z["x1"] + 1 and z["top"] - 1 <= y <= z["bottom"] + 1 for z in zones) else None

    etats = [etat(c) for c in caracteres]
    if not any(etats):
        return ""
    texte, courant, precedent = "", None, None
    for c, e in zip(caracteres, etats):
        espace = precedent and c["x0"] - precedent["x1"] > c["size"] * .2 and not texte.endswith(" ")
        if e != courant:
            texte += FERME.get(courant, "") + (" " if espace else "") + OUVRE.get(e, "")
            courant = e
        elif espace:
            texte += " "
        texte += c["text"]
        precedent = c
    return re.sub(r"\s+", " ", texte + FERME.get(courant, "")).strip()


def lire(article):
    """Passages modifiés du guide joint à la page."""
    page = sources.soupe(sources.telecharger(article["url"].split("#")[0]))
    pdfs = sources.liens_pdf(page, page.find("main") or page, article["url"])
    if not pdfs:
        raise ValueError("aucun PDF sur la page du guide")
    lignes, total = passages(sources.telecharger(pdfs[0], sources.PDF_MAX))
    if not lignes:
        raise ValueError("aucun passage surligné dans le guide")
    print(f"  Guide lu : {len({p for p, _ in lignes})} pages modifiées sur {total} : {article['titre'][:80]}")
    return {"document": pdfs[0], "pages": total, "version": VERSION, "passages": [{"page": p, "texte": t} for p, t in lignes]}


RE_APPLICABLE = re.compile(rf"applicable (?:à partir du|à compter du|au|le) (\d+)(?: ?er)? ({'|'.join(controles.MOIS)}) (20\d\d)", re.I)


def presenter(article, texte):
    """Présentation d'un guide sans LLM : les mots de l'ATIH, et la date d'application qu'ils donnent."""
    presentation = " ".join(l.strip() for l in texte.splitlines() if l.strip().startswith("Le document")) or article["extrait"]
    m = RE_APPLICABLE.search(presentation)
    dates = [{"date": date(int(m[3]), controles.MOIS.index(m[2].lower()) + 1, int(m[1])).isoformat(),
              "objet": "Application du guide"}] if m else []
    return {"pertinent": True, "titre_court": "", "resume": presentation, "points_cles": [], "champs": article["champs"],
            "theme": "Recueil et transmission", "importance": "forte",
            "justification": "Le guide fixe les règles de recueil et de codage de l'année.",
            "dates": dates, "actions": [], "modele": "aucun", "version": config.VERSION_SYNTHESE}


def mettre_a_jour(articles, lire_texte):
    """Lit les guides nouveaux ou lus par une version précédente. Renvoie les articles modifiés."""
    modifies = []
    for a in filter(a_lire, articles):
        a.pop("nouveautes", None)
        try:
            a["nouveautes"] = lire(a)
            a.pop("echecs_guide", None)
        except Exception as e:  # la présentation reste utile ; nouvel essai à la prochaine exécution
            a["echecs_guide"] = a.get("echecs_guide", 0) + 1
            print(f"::warning::Guide illisible ({type(e).__name__} : {str(e)[:200]}) : {a['url']}")
        a["synthese"] = presenter(a, lire_texte(a))
        modifies.append(a)
    return modifies
