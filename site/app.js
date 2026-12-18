"use strict";
const PAR_PAGE = 40;
const CHAMPS = ["MCO", "SMR", "HAD", "Psychiatrie"];
const IMPACT = { forte: "Impact fort", moyenne: "Impact moyen", faible: "Impact faible" };
const $ = (s) => document.querySelector(s);
const form = $("#filtres");
let articles = [], limite = PAR_PAGE;

// Tout texte passe par textContent : le contenu des sources n'est jamais interprété comme du HTML.
function el(nom, attributs = {}, ...enfants) {
  const n = document.createElement(nom);
  for (const [k, v] of Object.entries(attributs)) if (v) n.setAttribute(k, v);
  n.append(...enfants.filter(Boolean));
  return n;
}
const simplifier = (t) => t.normalize("NFD").replace(/\p{M}/gu, "").replace(/[’]/g, "'").toLowerCase();
const isoLocal = (d) => new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const ilYA = (jours) => { const d = new Date(); d.setDate(d.getDate() - jours); return isoLocal(d); };
const enDate = (iso) => new Date(iso + "T12:00:00");
const jour = (iso) => enDate(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
const visible = (a) => a.synthese?.pertinent !== false;
const lien = (url, texte) => el("a", { href: /^https:\/\//.test(url) ? url : "#", target: "_blank", rel: "noopener noreferrer" }, texte);
const titre = (a) => a.synthese?.titre_court || a.titre;

function lireFiltres() {
  const f = new FormData(form);
  return { q: f.get("q").trim(), champs: f.getAll("champ"), source: f.get("source"), theme: f.get("theme"),
           impact: f.get("impact"), periode: f.get("periode"), ecartes: f.has("ecartes") };
}

function filtrer(f) {
  const mots = simplifier(f.q).split(/\s+/).filter(Boolean);
  const debut = f.periode ? ilYA(Number(f.periode)) : "";
  return articles.filter((a) =>
    (f.ecartes || visible(a)) && a.date >= debut
    && (!f.source || a.source === f.source)
    && (!f.theme || a.synthese?.theme === f.theme)
    && (!f.impact || a.synthese?.importance === f.impact)
    && (!f.champs.length || f.champs.some((c) => a.champs.includes(c)))
    && mots.every((m) => a.index.includes(m)));
}

function liste(intitule, elements) {
  return elements.length ? [el("h4", {}, intitule), el("ul", {}, ...elements.map((x) => el("li", {}, x)))] : [];
}

function carte(a) {
  const s = a.synthese;
  const infos = el("p", { class: "infos" });
  const morceaux = [s && el("span", { class: s.importance }, IMPACT[s.importance]),
    s && !visible(a) && "Jugé hors sujet", s?.theme, a.champs.join(", ")].filter(Boolean);
  infos.append(...morceaux.map((m) => typeof m === "string" ? el("span", {}, m) : m));
  const contenu = el("div", { class: "contenu" }, el("h3", {}, lien(a.url, titre(a))), morceaux.length && infos);
  if (s) {
    contenu.append(el("p", {}, s.resume), el("details", {}, el("summary", {}, "Points clés et actions"),
      ...liste("Points clés", s.points_cles), ...liste("À faire", s.actions),
      ...liste("Dates", s.dates.map((d) => `${jour(d.date)} : ${d.objet}`)),
      ...(s.justification ? [el("h4", {}, "Pourquoi ce niveau d'impact"), el("p", {}, s.justification)] : []),
      ...(titre(a) !== a.titre ? [el("h4", {}, "Titre officiel"), el("p", {}, a.titre)] : [])));
  } else {
    if (a.extrait) contenu.append(el("p", {}, a.extrait));
    contenu.append(el("p", { class: "infos" }, el("span", { class: "attente" }, "Synthèse en attente")));
  }
  return el("article", { "data-impact": s ? s.importance : "attente" }, el("p", { class: "meta" }, el("strong", {}, a.source), " ",
    el("time", { datetime: a.date }, jour(a.date))), contenu);
}

function afficher() {
  const f = lireFiltres(), trouves = filtrer(f);
  const actifs = f.q || f.champs.length || f.source || f.theme || f.impact || f.periode || f.ecartes;
  $("#bilan").textContent = trouves.length ? `${trouves.length} article${trouves.length > 1 ? "s" : ""}`
    : "Aucun article ne correspond à ces filtres.";
  $("#effacer").hidden = !actifs;
  const zone = $("#articles");
  zone.replaceChildren();
  let mois = "";
  for (const a of trouves.slice(0, limite)) {
    if (a.date.slice(0, 7) !== mois) {
      mois = a.date.slice(0, 7);
      const nom = enDate(a.date).toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
      zone.append(el("h2", {}, nom[0].toUpperCase() + nom.slice(1)));
    }
    zone.append(carte(a));
  }
  $("#plus").hidden = trouves.length <= limite;

  const p = new URLSearchParams([...new FormData(form)].filter(([, v]) => v));
  history.replaceState(null, "", p.size ? "?" + p : location.pathname);
}

function afficherDates(maximum) {
  const aujourdhui = isoLocal(new Date());
  const dates = articles.filter(visible).flatMap((a) => (a.synthese?.dates ?? []).map((d) => ({ ...d, a })))
    .filter((d) => d.date >= aujourdhui).sort((x, y) => x.date.localeCompare(y.date));
  $("#toutes").hidden = dates.length <= maximum;
  $("#dates").replaceChildren(...(dates.length
    ? dates.slice(0, maximum).map((d) => el("li", {}, el("time", { datetime: d.date }, jour(d.date)), d.objet + " ", lien(d.a.url, `Source : ${d.a.source}`)))
    : [el("li", { class: "vide" }, articles.some((a) => a.synthese) ? "Aucune échéance repérée dans les textes suivis."
      : "Les échéances apparaîtront avec les premières synthèses.")]));
}

function preparer(donnees) {
  articles = donnees.articles;
  for (const a of articles) {
    const s = a.synthese;
    a.index = simplifier([a.titre, a.extrait, a.source, s?.titre_court, s?.resume, s?.theme,
      ...(s?.points_cles ?? []), ...(s?.actions ?? [])].filter(Boolean).join(" "));
  }
  const options = (nom, valeurs) => form.elements[nom].append(
    ...[...new Set(valeurs.filter(Boolean))].sort((a, b) => a.localeCompare(b, "fr")).map((v) => el("option", { value: v }, v)));
  options("source", articles.map((a) => a.source));
  options("theme", articles.map((a) => a.synthese?.theme));
  // Sans synthèse, ces deux filtres n'auraient aucun effet.
  for (const nom of ["theme", "impact"]) form.elements[nom].disabled = !articles.some((a) => a.synthese);

  const p = new URLSearchParams(location.search);
  for (const nom of ["q", "source", "theme", "impact", "periode"]) {
    const c = form.elements[nom];
    if (p.has(nom) && !c.disabled) c.value = p.get(nom);
    if (c.tagName === "SELECT" && c.selectedIndex < 0) c.value = "";
  }
  form.elements.ecartes.checked = p.has("ecartes");
  for (const c of form.querySelectorAll("[name=champ]")) c.checked = p.getAll("champ").includes(c.value);

  $("#maj").textContent = "Mise à jour le " + new Date(donnees.maj).toLocaleString("fr-FR", { dateStyle: "long", timeStyle: "short" });
  const pannes = Object.entries(donnees.sources).filter(([, s]) => !s.ok).map(([n]) => n);
  $("#alerte").hidden = !pannes.length;
  $("#alerte").textContent = `Dernière collecte incomplète. Source à consulter directement : ${pannes.join(", ")}.`;
  afficherDates(4);
  afficher();
}

$("#champs").append(...CHAMPS.map((c) =>
  el("label", {}, el("input", { type: "checkbox", name: "champ", value: c }), el("span", {}, c))));
form.addEventListener("input", () => { limite = PAR_PAGE; afficher(); });
form.addEventListener("submit", (e) => e.preventDefault());
$("#plus").addEventListener("click", () => {
  const premier = limite;
  limite += PAR_PAGE;
  afficher();
  document.querySelectorAll("article h3 a")[premier]?.focus();
});
$("#toutes").addEventListener("click", () => {
  afficherDates(Infinity);
  document.querySelectorAll("#dates a")[4]?.focus();
});
$("#effacer").addEventListener("click", () => { form.reset(); limite = PAR_PAGE; afficher(); form.elements.q.focus(); });

fetch("data/articles.json", { cache: "no-cache" })
  .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
  .then(preparer)
  .catch(() => { $("#bilan").textContent = "Les articles n'ont pas pu être chargés. Rechargez la page dans un instant."; });
