"""Flux RSS et récapitulatif par e-mail."""
import os
import smtplib
import ssl
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime
from html import escape

from . import config

ORDRE = {"forte": 0, "moyenne": 1, None: 2, "faible": 3}
IMPACT = {"forte": "impact fort", "moyenne": "impact moyen", "faible": "impact faible"}


def importance(a):
    return (a.get("synthese") or {}).get("importance")


def visible(a):
    return (a.get("synthese") or {}).get("pertinent", True)


def titre(a):
    return (a.get("synthese") or {}).get("titre_court") or a["titre"]


def jour_fr(iso):
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def resume(a):
    s = a.get("synthese")
    return s["resume"] if s else a["extrait"] or "Synthèse en attente."


MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


def periode(lundi_iso):
    """« 14 au 20 décembre 2026 », « 30 novembre au 6 décembre 2026 »."""
    d = date.fromisoformat(lundi_iso)
    f = d + timedelta(days=6)
    debut = f"{d.day}" if d.month == f.month else f"{d.day} {MOIS[d.month - 1]}"
    if d.year != f.year:
        debut += f" {d.year}"
    return f"{debut} au {f.day} {MOIS[f.month - 1]} {f.year}"


def flux_rss(semaines, articles, site):
    """Un élément par semaine : la synthèse hebdomadaire et la liste de ses textes."""
    par_id = {a["id"]: a for a in articles}
    rss = ET.Element("rss", version="2.0")
    canal = ET.SubElement(rss, "channel")
    for nom, v in (("title", "Veille PMSI"), ("link", site), ("language", "fr"),
                   ("description", "Synthèse hebdomadaire des textes et actualités PMSI")):
        ET.SubElement(canal, nom).text = v
    for sem in semaines[:26]:
        textes = [par_id[i] for i in sem["textes"] if i in par_id and visible(par_id[i])]
        if not textes:
            continue
        h = sem.get("synthese")
        textes.sort(key=lambda a: not config.prioritaire(a))
        i = ET.SubElement(canal, "item")
        ET.SubElement(i, "title").text = f"Semaine du {periode(sem['lundi'])}" + (f" : {h['titre']}" if h and h["titre"] else "")
        ET.SubElement(i, "link").text = f"{site}#semaine-{sem['lundi']}" if site else textes[0]["url"]
        ET.SubElement(i, "guid", isPermaLink="false").text = f"semaine-{sem['lundi']}"
        fin = date.fromisoformat(sem["lundi"]) + timedelta(days=6)
        ET.SubElement(i, "pubDate").text = format_datetime(datetime(fin.year, fin.month, fin.day, tzinfo=timezone.utc))
        corps = f"<p>{escape(h['resume'])}</p>" if h else "<p>Synthèse de la semaine en préparation.</p>"
        corps += "<ul>" + "".join(f"<li>{escape(a['source'])} : <a href='{escape(a['url'])}'>{escape(titre(a))}</a></li>"
                                  for a in textes) + "</ul>"
        ET.SubElement(i, "description").text = corps
    ET.indent(rss)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def selection_semaine(articles, aujourdhui=None):
    j = aujourdhui or date.today()
    ajout, publication = (j - timedelta(days=7)).isoformat(), (j - timedelta(days=14)).isoformat()
    # « > » et non « >= » : un article ne figure jamais dans deux envois hebdomadaires.
    return sorted((a for a in articles if visible(a) and a["ajoute_le"] > ajout and a["date"] >= publication),
                  key=lambda a: (not config.prioritaire(a), ORDRE[importance(a)], -date.fromisoformat(a["date"]).toordinal()))


def echeances(articles, aujourdhui=None, jours=60):
    j = aujourdhui or date.today()
    debut, fin = j.isoformat(), (j + timedelta(days=jours)).isoformat()
    return sorted(((d["date"], d["objet"], a["url"]) for a in articles if visible(a)
                   for d in (a.get("synthese") or {}).get("dates", []) if debut <= d["date"] <= fin))


def composer(articles, site, aujourdhui=None, semaines=()):
    semaine, dates = selection_semaine(articles, aujourdhui), echeances(articles, aujourdhui)
    if not semaine and not dates:
        return None
    n = len(semaine)
    sujet = f"Veille PMSI : {n} nouveauté{'s' if n > 1 else ''} cette semaine"
    texte, html = [sujet, ""], []
    # Synthèse de la dernière semaine complète, si elle est rédigée.
    j = aujourdhui or date.today()
    precedente = (j - timedelta(days=j.weekday() + 7)).isoformat()
    h = next((s.get("synthese") for s in semaines if s["lundi"] == precedente), None)
    if h:
        texte += [f"SEMAINE DU {periode(precedente).upper()}", h["titre"], h["resume"],
                  *(f"- {p['texte']}" for p in h["points_cles"]), ""]
        html.append(f"<h2 style='font-size:18px;margin:24px 0 8px'>Semaine du {periode(precedente)}</h2>"
                    f"<p style='margin:0 0 6px'><strong>{escape(h['titre'])}</strong></p>"
                    f"<p style='margin:6px 0'>{escape(h['resume'])}</p>")
        if h["points_cles"]:
            html.append("<ul style='padding-left:20px'>" + "".join(
                f"<li style='margin:4px 0'>{escape(p['texte'])}</li>" for p in h["points_cles"]) + "</ul>")
    if dates:
        texte.append("ÉCHÉANCES DES 60 PROCHAINS JOURS")
        html.append("<h2 style='font-size:18px;margin:24px 0 8px'>Échéances des 60 prochains jours</h2>"
                    "<ul style='padding-left:20px'>")
        for d, objet, url in dates:
            texte.append(f"- {jour_fr(d)} : {objet} ({url})")
            html.append(f"<li style='margin:6px 0'><strong>{jour_fr(d)}</strong> : {escape(objet)} "
                        f"(<a href='{escape(url)}'>source</a>)</li>")
        html.append("</ul>")
        texte.append("")
    for a in semaine:
        meta = ", ".join(filter(None, [a["source"], jour_fr(a["date"]), IMPACT.get(importance(a))]))
        actions = (a.get("synthese") or {}).get("actions", [])
        texte += [titre(a), meta, resume(a), *(f"  À faire : {x}" for x in actions), a["url"], ""]
        html.append(f"<h3 style='font-size:16px;margin:24px 0 4px'><a href='{escape(a['url'])}'>"
                    f"{escape(titre(a))}</a></h3><p style='margin:0;color:#555'>{escape(meta)}</p>"
                    f"<p style='margin:6px 0'>{escape(resume(a))}</p>")
        if actions:
            html.append("<p style='margin:6px 0 0'>À faire :</p><ul style='margin:0;padding-left:20px'>"
                        + "".join(f"<li>{escape(x)}</li>" for x in actions) + "</ul>")
    pied = "Synthèses automatiques : vérifiez le texte source avant toute décision."
    texte += [pied, site]
    lien = f" <a href='{escape(site)}'>Ouvrir la veille</a>" if site else ""
    corps = ("<div style='font-family:Arial,sans-serif;max-width:680px;line-height:1.5;color:#1b2426'>"
             f"<h1 style='font-size:22px'>{escape(sujet)}</h1>{''.join(html)}"
             f"<p style='margin-top:32px;color:#555'>{pied}{lien}</p></div>")
    return sujet, "\n".join(texte), corps


def envoyer(sujet, texte, html):
    """Réglages lus dans les secrets GitHub. Les destinataires sont en copie cachée."""
    e = os.environ
    noms = ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM", "MAIL_TO")
    manquants = [n for n in noms if not e.get(n)]
    if manquants:
        print("::warning::E-mail non envoyé, secrets manquants : " + ", ".join(manquants))
        return
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = sujet, e["MAIL_FROM"], e["MAIL_FROM"]
    m.set_content(texte)
    m.add_alternative(html, subtype="html")
    destinataires = [x.strip() for x in e["MAIL_TO"].replace(";", ",").split(",") if x.strip()]
    port, contexte = int(e.get("SMTP_PORT") or 587), ssl.create_default_context()
    if port == 465:
        serveur = smtplib.SMTP_SSL(e["SMTP_HOST"], port, timeout=60, context=contexte)
    else:
        serveur = smtplib.SMTP(e["SMTP_HOST"], port, timeout=60)
    with serveur as s:
        if port != 465:
            s.starttls(context=contexte)
        s.login(e["SMTP_USER"], e["SMTP_PASSWORD"])
        s.send_message(m, to_addrs=destinataires)
    print(f"E-mail envoyé à {len(destinataires)} destinataire(s).")
