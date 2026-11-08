"""Géométrie des graphiques de l'espace, calculée côté serveur.

Les gabarits de templates/dashboard/charts/ les dessinent en HTML et en SVG, sans bibliothèque :
les pages restent légères (spec §7.5) et lisibles sans JavaScript ; static/js/charts.js ajoute
seulement les infobulles. Chaque graphique a son tableau de données.

Palette (validée avec le validateur de la compétence dataviz, fond blanc) : série 1 vert
#0d7d5f, série 2 ocre #d97706 (CSS : --color-chart-1, --color-chart-2). Le vert de la charte
(#157a62) est un peu trop gris pour une série ; #0d7d5f est le plus proche qui passe.
"""

import math

# Classes Tailwind de chaque couleur de série, écrites en entier pour que Tailwind les trouve.
COLORS = {
    "chart-1": {"stroke": "stroke-chart-1", "fill": "fill-chart-1", "bg": "bg-chart-1"},
    "chart-2": {"stroke": "stroke-chart-2", "fill": "fill-chart-2", "bg": "bg-chart-2"},
}


def _num(value):
    """Nombre pour un attribut SVG ou une valeur CSS : toujours un point décimal, jamais la
    virgule que la localisation des gabarits écrirait en français."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def axis(maximum, ticks=4):
    """Graduations rondes de 0 à au moins `maximum`, au plus `ticks` intervalles."""
    if maximum <= 0:
        return 1, [0, 1]
    raw = maximum / ticks
    magnitude = 10 ** math.floor(math.log10(raw)) if raw >= 1 else 1
    step = max(1, int(next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw)))
    top = math.ceil(maximum / step) * step
    return top, list(range(0, top + 1, step))


def _ticks(top, values):
    return [{"value": value, "bottom": _num(100 * value / top)} for value in values]


def columns(points):
    """Histogramme d'une série : [(étiquette, valeur)]. Hauteurs en pour cent du sommet de
    l'axe ; la dernière colonne et la plus haute portent leur valeur (étiquetage sélectif)."""
    values = [value for _label, value in points]
    top, ticks = axis(max(values, default=0))
    highest = max(range(len(values)), key=values.__getitem__, default=None)
    return {
        "columns": [
            {
                "label": label,
                "value": value,
                "height": _num(100 * value / top),
                "labelled": value > 0 and index in (highest, len(values) - 1),
            }
            for index, (label, value) in enumerate(points)
        ],
        "ticks": _ticks(top, ticks),
        "total": sum(values),
    }


def lines(labels, series, long_labels=None):
    """Courbes sur un axe commun : `series` = [(nom, couleur, [valeurs])], la couleur étant
    une clé de COLORS. `long_labels` nomme les points en entier (infobulle, tableau).

    Coordonnées dans un repère 0–100 (le SVG s'étire, le trait garde 2 px). Les étiquettes
    de fin ne sont gardées que si elles ne se chevauchent pas ; la légende et l'infobulle
    portent le reste.
    """
    top, ticks = axis(max((max(values, default=0) for _n, _c, values in series), default=0))
    last = max(len(labels) - 1, 1)
    drawn = []
    for name, color, values in series:
        points = [
            (100 * index / last, 100 - 100 * value / top) for index, value in enumerate(values)
        ]
        path = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
        drawn.append(
            {
                "name": name,
                "classes": COLORS[color],
                "values": values,
                "points": path,
                "area": f"0,100 {path} 100,100",
                "end_top": points[-1][1] if values else None,
                "end": {"value": values[-1], "top": _num(points[-1][1])} if values else None,
            }
        )
    ends = sorted(serie["end_top"] for serie in drawn if serie["end"])
    collide = any(b - a < 12 for a, b in zip(ends, ends[1:], strict=False))
    return {
        "labels": labels,
        "series": drawn,
        "ticks": _ticks(top, ticks),
        "end_labels": not collide,
        "single": len(drawn) == 1,
        "rows": [
            (label, [values[index] for _n, _c, values in series])
            for index, label in enumerate(long_labels or labels)
        ],
        # Données de l'infobulle (static/js/charts.js), passées par json_script.
        "data": {
            "labels": [str(label) for label in long_labels or labels],
            "top": top,
            "series": [
                {"name": str(name), "values": values, "color": f"var(--color-{color})"}
                for name, color, values in series
            ],
        },
        "empty": not any(any(serie["values"]) for serie in drawn),
        # Positions des étiquettes de l'axe horizontal (une sur deux au-delà de huit).
        "axis": [
            {"label": label, "left": _num(100 * index / last)}
            for index, label in enumerate(labels)
            if len(labels) <= 8 or index % 2 == (len(labels) - 1) % 2
        ],
    }


def ranked(items):
    """Barres horizontales classées : [(étiquette, valeur)], la plus grande d'abord."""
    items = sorted(items, key=lambda item: -item[1])
    top = max((value for _label, value in items), default=0) or 1
    total = sum(value for _label, value in items) or 1
    return [
        {
            "label": label,
            "value": value,
            "width": _num(100 * value / top),
            "share": round(100 * value / total),
        }
        for label, value in items
    ]


def sparkline(values, width=120, height=32, pad=4):
    """Petite courbe d'une tuile : points du tracé et dernier point (accentué)."""
    if not values:
        return None
    top = max(values) or 1
    last = max(len(values) - 1, 1)
    points = [
        (pad + (width - 2 * pad) * index / last, height - pad - (height - 2 * pad) * value / top)
        for index, value in enumerate(values)
    ]
    return {
        "width": width,
        "height": height,
        "points": " ".join(f"{x:.1f},{y:.1f}" for x, y in points),
        "last": {"x": _num(points[-1][0]), "y": _num(points[-1][1])},
    }
