# Veille PMSI

Site de veille réglementaire sur le PMSI. GitHub Actions lit les sources chaque jour, un LLM gratuit rédige une synthèse de chaque nouveau texte, puis une synthèse par semaine (les textes de la semaine restent consultables, classés par source) et GitHub Pages publie le site.

## Sources

| Source | Accès | Tri |
|---|---|---|
| ATIH | Actualités et rubriques « Mise en ligne du… » des guides | Tout est conservé |
| Journal officiel | Archives quotidiennes en open data de la DILA, sans clé | Mots-clés |
| Ministère / BO Santé | Flux RSS | Mots-clés |
| Assurance Maladie | Actualités d'ameli.fr, espace établissement | Mots-clés |
| HAS | Flux RSS « établissements et indicateurs » et « Bulletin officiel » | Mots-clés |
| FHF, FHP | Actualités et flux RSS | Mots-clés |

Le tri se règle dans `veille/config.py`. La FEHAP n'est pas suivie : son site refuse les robots d'IA.

## Mise en service

1. Créez un dépôt **public** sur GitHub et envoyez-y ce dossier (branche `main`).
2. Dans **Settings > Pages**, choisissez **GitHub Actions** comme source.
3. Créez un compte gratuit sur [console.groq.com](https://console.groq.com), sans carte bancaire, puis une clé dans **API Keys**.
4. Dans **Settings > Secrets and variables > Actions**, ajoutez le secret `GROQ_API_KEY`.
5. Dans **Actions > Collecte et publication**, cliquez sur **Run workflow**. Si une première exécution a échoué avant l'étape 2, c'est normal.

Sans clé Groq, rien à faire : les synthèses sont rédigées chaque nuit par un modèle local. En attendant, les articles portent la mention « Synthèse en attente ».

### E-mail du lundi (facultatif)

Ajoutez ces secrets, fournis par votre service d'envoi (Brevo ou Gmail avec un mot de passe d'application, par exemple) :

| Secret | Contenu |
|---|---|
| `SMTP_HOST`, `SMTP_PORT` | Serveur et port (587 par défaut) |
| `SMTP_USER`, `SMTP_PASSWORD` | Identifiants d'envoi |
| `MAIL_FROM` | Adresse d'expédition |
| `MAIL_TO` | Destinataires, séparés par des virgules |

Testez avec **Actions > Récapitulatif hebdomadaire > Run workflow**.

## À savoir

- Si une source ne répond plus depuis plus de 24 heures, le workflow ouvre une issue GitHub « Veille PMSI : source(s) en panne » (GitHub vous prévient par e-mail) et la ferme quand tout répond de nouveau. Le seuil se règle avec `PANNE_HEURES` dans `veille/config.py`.
- Le site retient, dans votre navigateur seulement, les textes déjà lus et ceux parus depuis votre dernière visite. Rien n'est envoyé : un autre navigateur ou appareil repart de zéro.
- Le site suit le mode clair ou sombre de votre appareil. Le choix « Affichage » du bandeau (Auto, Clair, Sombre) permet d'en imposer un, retenu dans ce navigateur (`site/theme.js`).

- Le dépôt et le site sont publics. Le site demande aux moteurs de recherche de ne pas l'indexer, mais toute personne qui a le lien peut le lire. N'y mettez aucune donnée interne ou patient.
- Sans clé Groq, les synthèses sont rédigées chaque nuit (workflow « Synthèses de nuit ») par Qwen 3.5 9B, qui tourne directement sur la machine GitHub : gratuit, sans compte, environ 9 minutes par texte, relecture comprise. Une synthèse paraît donc le lendemain matin.
- Les chiffres (années, montants, codes) absents du texte source sont retirés des synthèses, comme les dates.
- Seuls des textes déjà publics sont transmis au LLM.
- L'offre gratuite de Groq permet environ 30 synthèses par jour (200 000 jetons). Un arriéré se résorbe donc en quelques jours.
- Guides méthodologiques de l'ATIH : le site reproduit mot pour mot les passages surlignés en jaune (ajoutés) et barrés (supprimés) du PDF, page par page (`veille/guides.py`). Le modèle n'intervient pas : ses reformulations contenaient trop de contresens. Les corrections de coquilles, les fichiers Excel et les autres documents joints ne sont pas analysés.
- L'ATIH est la source prioritaire (`SOURCE_PRIORITAIRE` dans `veille/config.py`, `PRIORITAIRE` dans `site/app.js`) : ses textes passent en premier la nuit, dans la synthèse de la semaine, l'e-mail et le flux RSS, et chaque semaine les montre dans un encadré « À retenir de l'ATIH ». Leur niveau d'impact n'est pas modifié. Un texte ATIH d'impact faible (correction de coquille) ne passe pas en tête de la synthèse.
- Les textes longs sont tronqués à 15 000 caractères avant la synthèse.
- Les dates absentes du texte source sont supprimées des synthèses.
- Chaque synthèse est relue par le même modèle avec une autre consigne : pour chaque phrase, il doit citer le passage du texte source qui la prouve. Le programme vérifie que ce passage existe et retire ce qui n'est pas confirmé (`veille/controles.py`). Cela réduit les erreurs sans les exclure : le texte source fait foi.
- Les nombres de codes ou de spécialités que le texte n'écrit pas sont retirés : le modèle compte mal les longues listes.
- Une phrase qui énumère les champs concernés en oubliant un champ nommé dans le titre officiel est retirée.
- Un avis de la HAS sur un acte est toujours étiqueté « Avis, pas encore applicable », sans impact fort ni action.
- Dans la synthèse de la semaine, les actions sont recopiées de celles des textes, jamais rédigées par le modèle.
- Les actions se limitent à ce qu'un DIM peut faire lui-même. Les textes des fédérations (FHF, FHP) et ceux qui fixent une enveloppe nationale ou régionale n'en ont aucune ; pour les autres, les actions qui relèvent de l'État, d'une ARS, de l'informatique ou des soignants sont retirées. Un arrêté sur la liste en sus garde toujours une action de mise à jour des codes LPP ou UCD (`actions_dim` et `action_en_sus` dans `veille/controles.py`). Une semaine peut donc ne pas avoir de rubrique « À faire ».
- « Le treizième jour suivant la publication » au Journal officiel est converti en date dans les échéances.
- Une date antérieure à la publication du texte n'est pas une échéance. Quand un texte annonce une période (« du 1er février au 31 mars 2027 »), son début est ajouté à côté de sa fin.
- Après un changement de consigne ou de contrôle, augmentez `VERSION_SYNTHESE` dans `veille/config.py` : les synthèses sont refaites la nuit, les plus récentes d'abord.
- Pour changer de modèle, créez la variable de dépôt `LLM_MODEL` (par défaut `openai/gpt-oss-120b`). Pour changer de fournisseur, modifiez `API_URL` dans `veille/config.py`.

## En local

```
pip install -r requirements.txt pytest
python -m veille collecter
python -m veille courriel --apercu
python -m pytest
python -m http.server -d site
```
