"use strict";
const PAR_PAGE = 6; // semaines par page
const PAR_JOUR = 3; // échéances montrées par jour avant « autres textes »
const PRIORITAIRE = "ATIH"; // source mise en avant dans chaque semaine
const ATIH_VISIBLES = 5; // textes ATIH montrés avant « autres textes »
const CHAMPS = ["MCO", "SMR", "HAD", "Psychiatrie"];
const IMPACT = { forte: "Impact fort", moyenne: "Impact moyen", faible: "Impact faible" };
const $ = (s) => document.querySelector(s);
const form = $("#filtres");
let articles = [], semaines = new Map(), limite = PAR_PAGE;

// Lu / nouveau : mémorisé dans ce navigateur seulement, rien n'est envoyé.
const memoire = {
  lire(cle, stockage = localStorage) { try { return JSON.parse(stockage.getItem("veille-pmsi." + cle)); } catch { return null; } },
  ecrire(cle, valeur, stockage = localStorage) { try { stockage.setItem("veille-pmsi." + cle, JSON.stringify(valeur)); } catch { /* stockage refusé */ } },
};
let lus = new Set(), nouveaux = new Set();
const estLu = (a) => lus.has(a.id);
const estNouveau = (a) => nouveaux.has(a.id) && !estLu(a);

function suivreVisites() {
  lus = new Set(memoire.lire("lus") ?? []);
  // Calculés une fois par session : recharger la page ne fait pas disparaître les nouveautés.
  const session = memoire.lire("nouveaux", sessionStorage);
  if (session) nouveaux = new Set(session);
  else {
    const vus = memoire.lire("vus");
    nouveaux = new Set(vus ? articles.filter((a) => !vus.includes(a.id)).map((a) => a.id) : []);
    memoire.ecrire("nouveaux", [...nouveaux], sessionStorage);
  }
  memoire.ecrire("vus", articles.map((a) => a.id));
  const connus = new Set(articles.map((a) => a.id));  // oublie les textes qui ne sont plus publiés
  lus = new Set([...lus].filter((id) => connus.has(id)));
}

function marquer(textes, lu) {
  for (const a of textes) lu ? lus.add(a.id) : lus.delete(a.id);
  memoire.ecrire("lus", [...lus]);
  for (const a of textes) for (const n of document.querySelectorAll(`[data-id="${a.id}"]`)) etatLecture(n, a);
  for (const section of document.querySelectorAll(".semaine")) etatSemaine(section);
  bilanLecture();
}

function etatLecture(n, a) {
  n.classList.toggle("lu", estLu(a));
  n.querySelector(".nouveau")?.toggleAttribute("hidden", !estNouveau(a));
  const bouton = n.querySelector(".basculer-lu");
  if (bouton) bouton.textContent = estLu(a) ? "Marquer comme non lu" : "Marquer comme lu";
}

function etatSemaine(section) {
  const textes = section.textes ?? [];
  const neufs = textes.filter(estNouveau).length, nonLus = textes.filter((a) => !estLu(a)).length;
  const marque = section.querySelector(".infos .nouveau");
  marque.hidden = !neufs;
  marque.textContent = `${neufs} nouveau${neufs > 1 ? "x" : ""}`;
  section.querySelector(".tout-lu").hidden = !nonLus;
}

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
const jour = (iso) => enDate(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" }).replace(/^1 /, "1er ");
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
           impact: f.get("impact"), periode: f.get("periode"), ecartes: f.has("ecartes"), nonlus: f.has("nonlus") };
}

function filtrer(f) {
  const mots = simplifier(f.q).split(/\s+/).filter(Boolean);
  const debut = f.periode ? ilYA(Number(f.periode)) : "";
  return articles.filter((a) =>
    (f.ecartes || visible(a)) && a.date >= debut && (!f.nonlus || !estLu(a))
    && (!f.source || a.source === f.source)
    && (!f.theme || a.synthese?.theme === f.theme)
    && (!f.impact || a.synthese?.importance === f.impact)
    && (!f.champs.length || f.champs.some((c) => a.champs.includes(c)))
    && mots.every((m) => a.index.includes(m)));
}

function liste(intitule, elements) {
  return elements.length ? [el("h4", {}, intitule), el("ul", {}, ...elements.map((x) => el("li", {}, x)))] : [];
}

// Passages modifiés d'un guide, tels qu'ils figurent dans le PDF : 【ajouté】, 〖supprimé〗, le reste donne le contexte.
function passagesGuide({ document: pdf, passages }) {
  const parPage = new Map();
  for (const p of passages) parPage.set(p.page, [...(parPage.get(p.page) ?? []), p.texte]);
  const morceaux = (t) => t.split(/(【[^】]*】|〖[^〗]*〗)/).filter(Boolean).map((m) =>
    m[0] === "【" ? el("mark", {}, m.slice(1, -1)) : m[0] === "〖" ? el("del", {}, m.slice(1, -1)) : m);
  const n = parPage.size;
  return el("details", { class: "changements" },
    el("summary", {}, `Passages modifiés dans le guide (${n} page${n > 1 ? "s" : ""})`),
    el("p", { class: "infos legende" }, el("span", {}, "Texte exact du PDF : ", el("mark", {}, "ajouté"), ", ", el("del", {}, "supprimé"),
      ". La mise en page des tableaux peut être perdue : ouvrez la page pour le contexte.")),
    ...[...parPage].map(([page, textes]) => el("section", {}, el("h4", {}, lien(`${pdf}#page=${page}`, `Page ${page}`)),
      ...textes.map((t) => el("p", {}, ...morceaux(t))))));
}

// Un texte de la semaine : une ligne qui se déplie sur sa synthèse.
function carteTexte(a) {
  const s = a.synthese;
  const resume = el("summary", {}, el("span", { class: "titre-texte" }, titre(a)),
    el("span", { class: "infos" }, el("span", { class: "nouveau" }, "Nouveau"), el("span", { class: "marque-lu" }, "✓ Lu"), s?.statut === "avis" ? el("span", { class: "avis" }, "Avis, pas encore applicable") : null, s ? el("span", { class: s.importance }, IMPACT[s.importance]) : el("span", { class: "attente" }, "Synthèse en attente"),
      s && !visible(a) ? el("span", {}, "Jugé hors sujet") : null, el("time", { datetime: a.date }, jour(a.date))));
  const corps = el("div", { class: "contenu" });
  if (s) {
    corps.append(el("p", {}, s.resume), ...liste("Points clés", s.points_cles), ...liste("À faire", s.actions),
      ...liste("Dates", s.dates.map((d) => `${jour(d.date)} : ${d.objet}`)),
      ...(s.justification ? [el("h4", {}, "Pourquoi ce niveau d'impact"), el("p", {}, s.justification)] : []));
    if (a.nouveautes?.passages?.length) corps.append(passagesGuide(a.nouveautes));
  } else if (a.extrait) corps.append(el("p", {}, a.extrait));
  const infos = [s?.theme, a.champs.join(", ")].filter(Boolean);
  if (infos.length) corps.append(el("p", { class: "infos" }, ...infos.map((x) => el("span", {}, x))));
  const bouton = el("button", { type: "button", class: "basculer-lu lien" });
  bouton.addEventListener("click", () => marquer([a], !estLu(a)));
  const officiel = lien(a.url, titre(a) !== a.titre ? `Texte officiel : ${a.titre}` : "Lire le texte officiel");
  officiel.addEventListener("click", () => marquer([a], true));
  corps.append(el("p", { class: "actions-texte" }, officiel, bouton));
  const n = el("details", { class: "texte", "data-impact": s ? s.importance : "attente", "data-id": a.id }, resume, corps);
  // Déplier un texte vaut lecture.
  n.addEventListener("toggle", () => { if (n.open && !estLu(a)) marquer([a], true); });
  etatLecture(n, a);
  return n;
}

const parImpact = (textes) => [...textes].sort((x, y) => rang(x) - rang(y) || y.date.localeCompare(x.date));

// Points clés d'une semaine, chacun suivi des liens vers ses textes.
function listePoints(points, parId) {
  return el("ul", { class: "points" }, ...points.map((p) => {
    const refs = p.textes.map((i) => parId.get(i)).filter(Boolean);
    return el("li", {}, p.texte + (refs.length ? " " : ""), ...refs.flatMap((a, n) => [n ? ", " : "", lien(a.url, a.source)]));
  }));
}

// Points clés et textes de l'ATIH, visibles sans rien déplier : le plus souvent, ce sont eux qui changent la pratique du DIM.
function blocAtih(points, textes, parId, deplier) {
  if (!points.length && !textes.length) return null;
  const reste = textes.slice(ATIH_VISIBLES), s = reste.length > 1 ? "s" : "";
  const suite = reste.length ? el("details", { class: "suite" },
    el("summary", {}, `${reste.length} autre${s} texte${s} de l'ATIH`), ...reste.map(carteTexte)) : null;
  if (suite) suite.open = deplier;
  return el("div", { class: "atih" }, el("h4", {}, "À retenir de l'ATIH"),
    points.length ? listePoints(points, parId) : null, ...textes.slice(0, ATIH_VISIBLES).map(carteTexte), suite);
}

function carteSemaine(l, textes, deplier) {
  const sem = semaines.get(l) ?? {}, h = sem.synthese;
  const forts = textes.filter((a) => a.synthese?.importance === "forte").length;
  const atih = parImpact(textes.filter((a) => a.source === PRIORITAIRE)), autres = textes.filter((a) => a.source !== PRIORITAIRE);
  const sources = [...new Set([...atih, ...autres].map((a) => a.source))];
  const marque = textes.length ? ["forte", "moyenne", "faible"][Math.min(...textes.map(rang))] ?? "attente" : "attente";
  const section = el("section", { class: "semaine", id: `semaine-${l}`, "data-impact": marque, "aria-labelledby": `t-${l}` },
    el("h2", { id: `t-${l}` }, `Semaine du ${periode(l)}`),
    el("p", { class: "infos" }, el("span", {}, `${textes.length} texte${textes.length > 1 ? "s" : ""}`),
      el("span", { class: "nouveau" }), forts ? el("span", { class: "forte" }, `${forts} à impact fort`) : null,
      el("span", {}, sources.join(", "))));
  section.textes = textes;
  const parId = new Map(textes.map((a) => [a.id, a]));
  if (h) {
    const idsAtih = new Set(articles.filter((a) => a.source === PRIORITAIRE).map((a) => a.id));
    const deAtih = (p) => p.textes.some((id) => idsAtih.has(id));
    const pointsAutres = h.points_cles.filter((p) => !deAtih(p));
    const bloc = blocAtih(h.points_cles.filter(deAtih), atih, parId, deplier);
    section.append(el("h3", {}, h.titre || `Semaine du ${periode(l)}`), el("p", { class: "resume" }, h.resume));
    if (bloc) section.append(bloc);
    if (pointsAutres.length) {
      if (bloc) section.append(el("h4", { class: "autres" }, "Autres sources"));
      section.append(listePoints(pointsAutres, parId));
    }
    if (h.actions.length) section.append(el("div", { class: "a-faire" }, ...liste("À faire cette semaine", h.actions)));
  } else {
    const attente = sem.en_attente ?? textes.filter((a) => !a.synthese).length;
    section.append(el("p", { class: "infos" }, el("span", { class: "attente" }, attente
      ? `Synthèse de la semaine en préparation : ${attente} texte${attente > 1 ? "s" : ""} encore à synthétiser.`
      : "Synthèse de la semaine en préparation.")));
    const bloc = blocAtih([], atih, parId, deplier);
    if (bloc) section.append(bloc);
  }
  const groupes = el("div", { class: "groupes" });
  for (const source of [...new Set(autres.map((a) => a.source))].sort((x, y) => x.localeCompare(y, "fr"))) {
    const du = parImpact(autres.filter((a) => a.source === source));
    groupes.append(el("h4", {}, `${source} (${du.length})`), ...du.map(carteTexte));
  }
  const s = autres.length > 1 ? "s" : "", precision = atih.length ? (s ? "autres " : "autre ") : "";
  const tous = el("details", { class: "sources" }, el("summary", {}, s
    ? `Voir les ${autres.length} ${precision}textes de la semaine, par source` : `Voir l${precision ? "'autre " : "e "}texte de la semaine`), groupes);
  tous.open = deplier;
  const toutLu = el("button", { type: "button", class: "tout-lu lien" }, "Marquer la semaine comme lue");
  toutLu.addEventListener("click", () => marquer(textes, true));
  if (autres.length) section.append(tous);
  section.append(toutLu);
  etatSemaine(section);
  return section;
}

function afficher() {
  const f = lireFiltres(), trouves = filtrer(f);
  const actifs = f.q || f.champs.length || f.source || f.theme || f.impact || f.periode || f.ecartes || f.nonlus;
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
  bilanLecture();

  const p = new URLSearchParams([...new FormData(form)].filter(([, v]) => v));
  history.replaceState(null, "", (p.size ? "?" + p : location.pathname) + location.hash);
}

function bilanLecture() {
  const neufs = articles.filter((a) => visible(a) && estNouveau(a)).length;
  const nonLus = articles.filter((a) => visible(a) && !estLu(a));
  $("#nouveautes").hidden = !neufs;
  $("#nouveautes").textContent = `${neufs} nouveau${neufs > 1 ? "x" : ""} texte${neufs > 1 ? "s" : ""} depuis votre dernière visite`;
  $("#tout-lu").hidden = !nonLus.length;
}

function afficherDates(maximum) {
  const aujourdhui = isoLocal(new Date());
  const dates = articles.filter(visible).flatMap((a) => (a.synthese?.dates ?? []).map((d) => ({ ...d, a })))
    .filter((d) => d.date >= aujourdhui).sort((x, y) => x.date.localeCompare(y.date) || (y.a.source === PRIORITAIRE) - (x.a.source === PRIORITAIRE));
  // Une entrée par jour : au 1er janvier, une dizaine de textes entrent en vigueur ensemble.
  const parJour = new Map();
  for (const d of dates) parJour.set(d.date, [...(parJour.get(d.date) ?? []), d]);
  const jours = [...parJour], ligne = (d) => el("li", {}, lien(d.a.url, titre(d.a)), el("span", {}, `${d.a.source} : ${d.objet}`));
  $("#toutes").hidden = jours.length <= maximum;
  $("#dates").replaceChildren(...(jours.length
    ? jours.slice(0, maximum).map(([iso, ds]) => el("li", {}, el("time", { datetime: iso }, jour(iso)),
      el("ul", {}, ...ds.slice(0, PAR_JOUR).map(ligne)),
      ds.length > PAR_JOUR ? el("details", {}, el("summary", {}, `${ds.length - PAR_JOUR} autre${ds.length > PAR_JOUR + 1 ? "s" : ""} texte${ds.length > PAR_JOUR + 1 ? "s" : ""} ce jour-là`),
        el("ul", {}, ...ds.slice(PAR_JOUR).map(ligne))) : null))
    : [el("li", { class: "vide" }, articles.some((a) => a.synthese) ? "Aucune échéance repérée dans les textes suivis."
      : "Les échéances apparaîtront avec les premières synthèses.")]));
}

function preparer(donnees) {
  articles = donnees.articles;
  semaines = new Map((donnees.semaines ?? []).map((s) => [s.lundi, s]));
  for (const a of articles) {
    const s = a.synthese;
    a.index = simplifier([a.titre, a.extrait, a.source, s?.titre_court, s?.resume, s?.theme,
      ...(s?.points_cles ?? []), ...(s?.actions ?? []), ...(a.nouveautes?.passages ?? []).map((p) => p.texte.replace(/[【】〖〗]/g, ""))].filter(Boolean).join(" "));
  }
  const options = (nom, valeurs) => form.elements[nom].append(
    ...[...new Set(valeurs.filter(Boolean))].sort((a, b) => a.localeCompare(b, "fr")).map((v) => el("option", { value: v }, v)));
  options("source", articles.map((a) => a.source));
  options("theme", articles.map((a) => a.synthese?.theme));
  // Sans synthèse, ces deux filtres n'auraient aucun effet.
  for (const nom of ["theme", "impact"]) form.elements[nom].disabled = !articles.some((a) => a.synthese);
  suivreVisites();

  const p = new URLSearchParams(location.search);
  for (const nom of ["q", "source", "theme", "impact", "periode"]) {
    const c = form.elements[nom];
    if (p.has(nom) && !c.disabled) c.value = p.get(nom);
    if (c.tagName === "SELECT" && c.selectedIndex < 0) c.value = "";
  }
  form.elements.ecartes.checked = p.has("ecartes");
  form.elements.nonlus.checked = p.has("nonlus");
  for (const c of form.querySelectorAll("[name=champ]")) c.checked = p.getAll("champ").includes(c.value);

  $("#maj").textContent = "Mise à jour le " + new Date(donnees.maj).toLocaleString("fr-FR", { dateStyle: "long", timeStyle: "short" });
  const pannes = Object.entries(donnees.sources).filter(([, s]) => !s.ok).map(([n, s]) => s.derniere_reussite
    ? `${n} (dernière collecte réussie le ${new Date(s.derniere_reussite).toLocaleString("fr-FR", { dateStyle: "long", timeStyle: "short" })})` : n);
  $("#alerte").hidden = !pannes.length;
  $("#alerte").textContent = `Dernière collecte incomplète. ${pannes.length > 1 ? "Sources" : "Source"} à consulter directement : ${pannes.join(", ")}.`;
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
  document.querySelectorAll("#dates > li")[4]?.querySelector("a")?.focus();
});
$("#nouveautes").addEventListener("click", () => {
  form.elements.nonlus.checked = true;
  limite = PAR_PAGE;
  afficher();
  document.querySelector(".semaine .sources")?.setAttribute("open", "");
  document.querySelector(".semaine .suite")?.setAttribute("open", "");
});
$("#tout-lu").addEventListener("click", () => marquer(articles.filter(visible), true));
$("#effacer").addEventListener("click", () => { form.reset(); limite = PAR_PAGE; afficher(); form.elements.q.focus(); });

fetch("data/articles.json", { cache: "no-cache" })
  .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
  .then(preparer)
  .catch(() => { $("#bilan").textContent = "Les articles n'ont pas pu être chargés. Rechargez la page dans un instant."; });
