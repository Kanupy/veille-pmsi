"use strict";
const PAR_PAGE = 6; // semaines par page
const CHAMPS = ["MCO", "SMR", "HAD", "Psychiatrie"];
const IMPACT = { forte: "Impact fort", moyenne: "Impact moyen", faible: "Impact faible" };
const $ = (s) => document.querySelector(s);
const form = $("#filtres");
let articles = [], semaines = new Map(), limite = PAR_PAGE;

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
const ORDRE = { forte: 0, moyenne: 1, faible: 2 };
const rang = (a) => a.synthese ? ORDRE[a.synthese.importance] ?? 1 : 3;
const MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
function lundi(iso) {
  const d = enDate(iso);
  d.setDate(d.getDate() - (d.getDay() + 6) % 7);
  return isoLocal(d).slice(0, 10);
}
function periode(l) {
  const d = enDate(l), f = enDate(l);
  f.setDate(f.getDate() + 6);
  let debut = String(d.getDate());
  if (d.getMonth() !== f.getMonth()) debut += " " + MOIS[d.getMonth()];
  if (d.getFullYear() !== f.getFullYear()) debut += " " + d.getFullYear();
  return `${debut} au ${f.getDate()} ${MOIS[f.getMonth()]} ${f.getFullYear()}`;
}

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

// Un texte de la semaine : une ligne qui se déplie sur sa synthèse.
function carteTexte(a) {
  const s = a.synthese;
  const resume = el("summary", {}, el("span", { class: "titre-texte" }, titre(a)),
    el("span", { class: "infos" }, s ? el("span", { class: s.importance }, IMPACT[s.importance]) : el("span", { class: "attente" }, "Synthèse en attente"),
      s && !visible(a) ? el("span", {}, "Jugé hors sujet") : null, el("time", { datetime: a.date }, jour(a.date))));
  const corps = el("div", { class: "contenu" });
  if (s) {
    corps.append(el("p", {}, s.resume), ...liste("Points clés", s.points_cles), ...liste("À faire", s.actions),
      ...liste("Dates", s.dates.map((d) => `${jour(d.date)} : ${d.objet}`)),
      ...(s.justification ? [el("h4", {}, "Pourquoi ce niveau d'impact"), el("p", {}, s.justification)] : []));
  } else if (a.extrait) corps.append(el("p", {}, a.extrait));
  const infos = [s?.theme, a.champs.join(", ")].filter(Boolean);
  if (infos.length) corps.append(el("p", { class: "infos" }, ...infos.map((x) => el("span", {}, x))));
  corps.append(el("p", {}, lien(a.url, titre(a) !== a.titre ? `Texte officiel : ${a.titre}` : "Lire le texte officiel")));
  return el("details", { class: "texte", "data-impact": s ? s.importance : "attente" }, resume, corps);
}

function carteSemaine(l, textes, deplier) {
  const sem = semaines.get(l) ?? {}, h = sem.synthese;
  const forts = textes.filter((a) => a.synthese?.importance === "forte").length;
  const sources = [...new Set(textes.map((a) => a.source))];
  const marque = textes.length ? ["forte", "moyenne", "faible"][Math.min(...textes.map(rang))] ?? "attente" : "attente";
  const section = el("section", { class: "semaine", id: `semaine-${l}`, "data-impact": marque, "aria-labelledby": `t-${l}` },
    el("h2", { id: `t-${l}` }, `Semaine du ${periode(l)}`),
    el("p", { class: "infos" }, el("span", {}, `${textes.length} texte${textes.length > 1 ? "s" : ""}`),
      forts ? el("span", { class: "forte" }, `${forts} à impact fort`) : null, el("span", {}, sources.join(", "))));
  const parId = new Map(textes.map((a) => [a.id, a]));
  if (h) {
    section.append(el("h3", {}, h.titre || `Semaine du ${periode(l)}`), el("p", { class: "resume" }, h.resume));
    if (h.points_cles.length) section.append(el("ul", { class: "points" }, ...h.points_cles.map((p) => {
      const refs = p.textes.map((i) => parId.get(i)).filter(Boolean);
      return el("li", {}, p.texte + (refs.length ? " " : ""), ...refs.flatMap((a, n) => [n ? ", " : "", lien(a.url, a.source)]));
    })));
    if (h.actions.length) section.append(el("div", { class: "a-faire" }, ...liste("À faire cette semaine", h.actions)));
  } else {
    const attente = sem.en_attente ?? textes.filter((a) => !a.synthese).length;
    section.append(el("p", { class: "infos" }, el("span", { class: "attente" }, attente
      ? `Synthèse de la semaine en préparation : ${attente} texte${attente > 1 ? "s" : ""} encore à synthétiser.`
      : "Synthèse de la semaine en préparation.")));
  }
  const groupes = el("div", { class: "groupes" });
  for (const source of sources.sort((x, y) => x.localeCompare(y, "fr"))) {
    const du = textes.filter((a) => a.source === source).sort((x, y) => rang(x) - rang(y) || y.date.localeCompare(x.date));
    groupes.append(el("h4", {}, `${source} (${du.length})`), ...du.map(carteTexte));
  }
  const tous = el("details", { class: "sources" }, el("summary", {}, textes.length > 1 ? `Voir les ${textes.length} textes de la semaine, par source` : "Voir le texte de la semaine"), groupes);
  tous.open = deplier;
  section.append(tous);
  return section;
}

function afficher() {
  const f = lireFiltres(), trouves = filtrer(f);
  const actifs = f.q || f.champs.length || f.source || f.theme || f.impact || f.periode || f.ecartes;
  const parSemaine = new Map();
  for (const a of trouves) {
    const l = lundi(a.date);
    if (!parSemaine.has(l)) parSemaine.set(l, []);
    parSemaine.get(l).push(a);
  }
  const lundis = [...parSemaine.keys()].sort().reverse();
  $("#bilan").textContent = trouves.length
    ? `${lundis.length} semaine${lundis.length > 1 ? "s" : ""}, ${trouves.length} texte${trouves.length > 1 ? "s" : ""}`
    : "Aucun texte ne correspond à ces filtres.";
  $("#effacer").hidden = !actifs;
  // Avec un filtre, les textes trouvés sont montrés tout de suite.
  $("#articles").replaceChildren(...lundis.slice(0, limite).map((l) => carteSemaine(l, parSemaine.get(l), Boolean(actifs))));
  $("#plus").hidden = lundis.length <= limite;

  const p = new URLSearchParams([...new FormData(form)].filter(([, v]) => v));
  history.replaceState(null, "", (p.size ? "?" + p : location.pathname) + location.hash);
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
  semaines = new Map((donnees.semaines ?? []).map((s) => [s.lundi, s]));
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
  if (location.hash) document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView();
}

$("#champs").append(...CHAMPS.map((c) =>
  el("label", {}, el("input", { type: "checkbox", name: "champ", value: c }), el("span", {}, c))));
form.addEventListener("input", () => { limite = PAR_PAGE; afficher(); });
form.addEventListener("submit", (e) => e.preventDefault());
$("#plus").addEventListener("click", () => {
  const premier = limite;
  limite += PAR_PAGE;
  afficher();
  document.querySelectorAll(".semaine > h2")[premier]?.setAttribute("tabindex", "-1");
  document.querySelectorAll(".semaine > h2")[premier]?.focus();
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
