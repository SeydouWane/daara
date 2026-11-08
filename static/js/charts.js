// Infobulles des graphiques de l'espace (apps/dashboard/charts.py), en amélioration
// progressive : sans script, les valeurs restent lisibles (étiquettes, tableau de données).
//  - Colonnes ([data-tip-value]) : au survol ou au focus clavier, la valeur puis l'étiquette.
//  - Courbes ([data-lines]) : un réticule vertical suit le pointeur (ou les flèches du
//    clavier), se cale sur le mois le plus proche et donne la valeur de chaque série.
// Les libellés viennent des données : ils sont insérés avec textContent, jamais en HTML.
(() => {
  const tip = document.createElement("div");
  tip.className = "chart-tip";
  tip.hidden = true;
  tip.setAttribute("aria-hidden", "true"); // le texte existe déjà pour les lecteurs d'écran
  document.body.append(tip);

  const place = (x, y) => {
    const margin = 12;
    let left = x + margin;
    let top = y - tip.offsetHeight - margin;
    if (left + tip.offsetWidth > window.innerWidth - margin) left = x - tip.offsetWidth - margin;
    if (top < margin) top = y + margin;
    tip.style.left = `${Math.max(margin, left)}px`;
    tip.style.top = `${top}px`;
  };

  // rows : [{value, label, color}] ; title : ligne d'en-tête facultative (le mois).
  const show = (rows, x, y, title) => {
    tip.replaceChildren();
    if (title) {
      const head = document.createElement("div");
      head.textContent = title;
      head.style.marginBottom = "0.25rem";
      tip.append(head);
    }
    for (const row of rows) {
      const line = document.createElement("div");
      line.style.display = "flex";
      line.style.alignItems = "center";
      line.style.gap = "0.5rem";
      if (row.color) {
        const key = document.createElement("span");
        key.style.cssText = `width:1rem;height:2px;border-radius:1px;background:${row.color}`;
        line.append(key);
      }
      const value = document.createElement("strong");
      value.textContent = row.value;
      const label = document.createElement("span");
      label.textContent = row.label;
      line.append(value, label);
      tip.append(line);
    }
    tip.hidden = false;
    place(x, y);
  };
  const hide = () => {
    tip.hidden = true;
  };

  for (const mark of document.querySelectorAll("[data-tip-value]")) {
    const rows = () => [{ value: mark.dataset.tipValue, label: mark.dataset.tipLabel }];
    mark.addEventListener("pointerenter", (event) => show(rows(), event.clientX, event.clientY));
    mark.addEventListener("pointermove", (event) => place(event.clientX, event.clientY));
    mark.addEventListener("pointerleave", hide);
    mark.addEventListener("focus", () => {
      const box = mark.getBoundingClientRect();
      show(rows(), box.left + box.width / 2, box.top);
    });
    mark.addEventListener("blur", hide);
  }

  for (const plot of document.querySelectorAll("[data-lines]")) {
    const source = document.getElementById(plot.dataset.lines);
    if (!source) continue;
    const data = JSON.parse(source.textContent);
    const count = data.labels.length;
    if (count < 2) continue;

    const hair = document.createElement("div");
    hair.style.cssText =
      "position:absolute;top:0;bottom:0;width:1px;background:#a8a29e;pointer-events:none;display:none";
    const dots = data.series.map((serie) => {
      const dot = document.createElement("div");
      dot.style.cssText = `position:absolute;width:10px;height:10px;margin:-5px 0 0 -5px;border-radius:9999px;background:${serie.color};box-shadow:0 0 0 2px white;pointer-events:none;display:none`;
      return dot;
    });
    plot.append(hair, ...dots);
    let current = count - 1;

    const select = (index, x, y) => {
      current = Math.max(0, Math.min(count - 1, index));
      const left = `${(100 * current) / (count - 1)}%`;
      hair.style.left = left;
      hair.style.display = "block";
      data.series.forEach((serie, n) => {
        dots[n].style.left = left;
        dots[n].style.top = `${100 - (100 * serie.values[current]) / data.top}%`;
        dots[n].style.display = "block";
      });
      const rows = data.series.map((serie) => ({
        value: serie.values[current],
        label: serie.name,
        color: serie.color,
      }));
      const box = plot.getBoundingClientRect();
      const anchorX = x ?? box.left + (box.width * current) / (count - 1);
      show(rows, anchorX, y ?? box.top, data.labels[current]);
    };
    const clear = () => {
      hair.style.display = "none";
      for (const dot of dots) dot.style.display = "none";
      hide();
    };

    plot.addEventListener("pointermove", (event) => {
      const box = plot.getBoundingClientRect();
      select(Math.round(((event.clientX - box.left) / box.width) * (count - 1)), event.clientX, event.clientY);
    });
    plot.addEventListener("pointerleave", clear);
    plot.addEventListener("focus", () => select(current));
    plot.addEventListener("blur", clear);
    plot.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        event.preventDefault();
        select(current + (event.key === "ArrowRight" ? 1 : -1));
      } else if (event.key === "Escape") {
        clear();
      }
    });
  }
})();
