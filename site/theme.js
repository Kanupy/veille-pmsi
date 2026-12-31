"use strict";
// Chargé avant l'affichage de la page, pour ne pas montrer un éclair clair en mode sombre.
// Sans choix enregistré (« Auto »), les couleurs suivent le réglage de l'appareil.
(() => {
  const CLE = "veille-pmsi.theme", MODES = ["clair", "sombre"];
  const appliquer = (mode) => {
    // Posé directement sur la page : le choix agit même si le navigateur a gardé une ancienne feuille de style.
    document.documentElement.style.colorScheme = { clair: "light", sombre: "dark" }[mode] ?? "";
  };
  let choix = null;
  try { choix = localStorage.getItem(CLE); } catch { /* stockage refusé */ }
  appliquer(choix);

  document.addEventListener("DOMContentLoaded", () => {
    const groupe = document.querySelector("#theme");
    for (const c of groupe.querySelectorAll("input")) c.checked = c.value === (MODES.includes(choix) ? choix : "auto");
    groupe.hidden = false;
    groupe.addEventListener("change", (e) => {
      appliquer(e.target.value);
      try {
        if (MODES.includes(e.target.value)) localStorage.setItem(CLE, e.target.value);
        else localStorage.removeItem(CLE);
      } catch { /* stockage refusé : le choix vaut pour cette page */ }
    });
  });
})();
