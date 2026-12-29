"""Réglages de la veille : c'est le seul fichier à modifier pour ajuster le tri."""
import json
import re
from zoneinfo import ZoneInfo

# Un texte hors ATIH n'est retenu que si son titre ou son chapeau contient
# l'une de ces expressions (majuscules ignorées). L'ATIH est conservée en entier.
MOTS_CLES = [
    r"\bPMSI\b", r"\bATIH\b", r"programme de médicalisation", r"information médicale",
    r"agence technique de l.information sur l.hospitalisation",
    r"tarification à l.activité", r"\bT2A\b", r"\bFIDES\b", r"\bGHM\b", r"\bGHS\b",
    r"prestations d.hospitalisation", r"activités? d.hospitalisation",
    r"L\. ?162-22", r"L\. ?162-23", r"L\. ?6113-[78]",
    r"tarifs? (nationaux|hospitaliers?)", r"campagne (tarifaire|budgétaire)",
    r"(financement|dotations?|forfaits?|ressources|tarifs?)\b.{0,80}établissements? (publics? |privés? )?de santé",
    r"établissements? de santé\b.{0,80}(financement|dotations?|tarif|facturation)",
    r"missions d.intérêt général", r"\bMIGAC\b", r"\bIFAQ\b",
    r"incitation financière à l.amélioration de la qualité",
    r"fonds d.intervention régional", r"coefficient prudentiel",
    r"classification commune des actes médicaux", r"\bCCAM\b", r"\bCIM-?1[01]\b",
    r"\bCSAR\b", r"liste des actes et prestations",
    r"nomenclature.{0,40}actes", r"\bcodage", r"facturation.{0,60}(hôpita|hospital|établissement)",
    r"hospitalisation à domicile", r"soins médicaux et de réadaptation",
    r"financement.{0,40}psychiatrie", r"réforme.{0,40}(dialyse|radiothérapie|urgences)",
    r"financement de la sécurité sociale", r"\bP?LFSS\b", r"\bONDAM\b",
    r"objectif.{0,30}dépenses d.assurance maladie",
    r"système national des données de santé", r"\bSNDS\b",
    r"indicateurs? de (qualité|vigilance)",
]
# Textes individuels sans intérêt pour la veille, même s'ils contiennent un mot-clé.
EXCLUSIONS = [
    r"portant (nomination|délégation|inscription|cessation)", r"tableau d.avancement",
    r"liste d.aptitude", r"délégation de signature", r"commission administrative paritaire",
    r"personnes autorisées à exercer", r"parcours de consolidation des compétences",
    # Versements mensuels propres à un seul établissement.
    r"fixant les? montants?\b.*service de santé des armées",
]
RE_MOTS = re.compile("|".join(MOTS_CLES), re.I)
RE_EXCLUS = re.compile("|".join(EXCLUSIONS), re.I)

# Ancienneté maximale (jours) d'un texte au moment où il est découvert.
JOURS_MAX = 60
JOURS_MAX_JO = 30

CHAMPS = ["MCO", "SMR", "HAD", "Psychiatrie"]
THEMES = ["Codage et nomenclatures", "Groupage et logiciels", "Financement et tarifs",
          "Recueil et transmission", "Contrôle et facturation", "Qualité et indicateurs",
          "Analyses et positions", "Autre"]
CHAMPS_JSON = json.dumps(CHAMPS, ensure_ascii=False)
THEMES_JSON = json.dumps(THEMES, ensure_ascii=False)

USER_AGENT = "Mozilla/5.0 (compatible; veille-pmsi/1.0)"
# Secondes entre deux requêtes vers un même site. ameli.fr demande 10 s (robots.txt).
DELAIS = {"www.ameli.fr": 10}
DELAI_DEFAUT = 1

# Groq, offre gratuite : 8 000 jetons par minute et 200 000 par jour pour gpt-oss-120b.
# Toute API compatible OpenAI convient : changez l'adresse et le modèle.
API_URL = "https://api.groq.com/openai/v1/chat/completions"
MODELE = "openai/gpt-oss-120b"
CARACTERES_MAX = 15_000   # texte conservé et transmis au LLM, par article
SYNTHESES_MAX = 12        # par exécution : reste sous le quota quotidien
PAUSE_SYNTHESE = 50       # secondes entre deux synthèses : reste sous le quota par minute

# Sans clé GROQ_API_KEY : modèle local servi par Ollama sur la machine GitHub (sans carte graphique).
OLLAMA_URL = "http://localhost:11434/api/chat"
MODELE_LOCAL = "qwen3.5:9b"   # le plus gros modèle qui tient dans les 16 Go de la machine GitHub
CARACTERES_MAX_LOCAL = 15_000
# Réflexion (le modèle raisonne avant de répondre) : plus juste, mais environ 30 min par réponse sans carte
# graphique. Gardée pour la synthèse de la semaine, pas pour chaque texte (environ 6 min sans réflexion).
REFLEXION_LOCALE = False
REFLEXION_HEBDO = True
# Synthèses refaites avec le modèle actuel quand elles viennent de ces modèles moins bons.
MODELES_A_REFAIRE = {"qwen3.5:4b"}
# À augmenter quand la consigne ou les contrôles changent : les synthèses d'une version antérieure sont refaites la nuit.
VERSION_SYNTHESE = 2
SYNTHESES_MAX_LOCAL = 15
CARACTERES_MAX_HEBDO = 9_000   # synthèses des textes transmises pour rédiger celle de la semaine
HEBDO_MAX = 3                  # synthèses hebdomadaires rédigées par exécution
# Source mise en avant partout (synthèse de la semaine, ordre de passage la nuit, e-mail, flux) : le plus souvent,
# ce sont ses textes qui changent la pratique d'un DIM.
SOURCE_PRIORITAIRE = "ATIH"
PANNE_HEURES = 24              # au-delà, une source en échec fait ouvrir une issue GitHub
FUSEAU = ZoneInfo("Europe/Paris")


def prioritaire(article):
    return article["source"] == SOURCE_PRIORITAIRE


def est_pertinent(texte):
    return bool(RE_MOTS.search(texte)) and not RE_EXCLUS.search(texte)


def detecter_champs(texte):
    """Champs cités explicitement dans un texte (sigles en majuscules)."""
    motifs = {"MCO": r"MCO|GHM", "SMR": r"SMR|SSR|CSAR|soins médicaux et de réadaptation",
              "HAD": r"HAD(?![a-z])|[Hh]ospitalisation à domicile",
              "Psychiatrie": r"\bPSY\b|[Pp]sychiatri"}
    return [c for c in CHAMPS if re.search(motifs[c], texte)]
