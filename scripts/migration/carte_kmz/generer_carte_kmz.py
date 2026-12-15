#!/usr/bin/env python3
"""Carte autonome (un seul fichier HTML) d'un export KMZ ArcGIS : toutes les couches, tous les attributs.

Lit les coordonnées à virgule décimale française de l'export, place les postes au centre de leur
emprise, intègre Leaflet (sans Internet, seul le fond de plan manque).

Usage :
    python scripts/migration/carte_kmz/generer_carte_kmz.py "DAKAR HTA.mxd.kmz" carte_dakar_hta.html
        --leaflet sir-frontend/node_modules/leaflet/dist
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import re
import sys
import zipfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
NUL = {"<Nul>", "", "Null", "<Null>"}


def point(tup: str) -> tuple[float, float] | None:
    p = tup.split(",")
    try:
        if len(p) in (2, 3):
            return round(float(p[0]), 6), round(float(p[1]), 6)
        if len(p) in (4, 5, 6):
            return round(float(f"{p[0]}.{p[1]}"), 6), round(float(f"{p[2]}.{p[3]}"), 6)
    except ValueError:
        return None
    return None


def lire(kmz: Path) -> dict:
    s = zipfile.ZipFile(kmz).read("doc.kml").decode("utf-8", "replace")
    couches: dict = {}
    for fm in re.finditer(r'<Folder id="[^"]+">\s*<name>([^<]*)</name>(.*?)</Folder>', s, re.S):
        nom_couche, corps = fm.group(1), fm.group(2)
        cles: list[str] = []
        objets = []
        typ = "ligne"
        for pm in re.finditer(r"<Placemark[^>]*>(.*?)</Placemark>", corps, re.S):
            b = pm.group(1)
            nom_m = re.search(r"<name>(.*?)</name>", b, re.S)
            nom = html.unescape(nom_m.group(1)) if nom_m else ""
            attrs: dict[str, str] = {}
            d = re.search(r"<description><!\[CDATA\[(.*?)\]\]></description>", b, re.S)
            if d:
                interne = d.group(1).split("border-spacing", 1)[-1]
                for k, v in re.findall(r"<tr[^>]*>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>\s*</tr>", interne, re.S):
                    k, v = html.unescape(k).strip(), html.unescape(v).strip()
                    if v not in NUL:
                        attrs[k] = v
            geoms = []
            for c in re.findall(r"<coordinates>(.*?)</coordinates>", b, re.S):
                pts = [q for q in (point(t) for t in c.split()) if q]
                if pts:
                    geoms.append(pts)
            ok = bool(geoms) and all(12 < y < 17 and -18 < x < -11 for g in geoms for x, y in g)
            if "<Polygon>" in b:
                typ = "point"
                pts = geoms[0][:-1] if geoms and len(geoms[0]) > 1 else (geoms[0] if geoms else [])
                geo = [round(sum(p[0] for p in pts) / len(pts), 6), round(sum(p[1] for p in pts) / len(pts), 6)] if pts else None
            else:
                geo = [[c for p in g for c in p] for g in geoms]
            for k in attrs:
                if k not in cles:
                    cles.append(k)
            objets.append((nom, geo if ok else None, attrs))
        idx = {k: i for i, k in enumerate(cles)}
        couches[nom_couche] = {"type": typ, "cles": cles,
                               "objets": [[n, g, {idx[k]: v for k, v in a.items()}] for n, g, a in objets]}
    return couches


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kmz", type=Path)
    ap.add_argument("sortie", type=Path)
    ap.add_argument("--leaflet", type=Path, required=True, help="dossier leaflet/dist (node_modules)")
    a = ap.parse_args()
    couches = lire(a.kmz)
    css = (a.leaflet / "leaflet.css").read_text(encoding="utf-8")
    for img in ("layers.png", "layers-2x.png", "marker-icon.png"):
        b64 = base64.b64encode((a.leaflet / "images" / img).read_bytes()).decode()
        css = css.replace("images/" + img, "data:image/png;base64," + b64)
    js = (a.leaflet / "leaflet.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    page = (ICI / "modele.html").read_text(encoding="utf-8")
    page = re.sub(r'<link rel="stylesheet" href="[^"]*leaflet[^"]*">', lambda _m: "<style>" + css + "</style>", page)
    page = re.sub(r'<script src="[^"]*leaflet[^"]*"></script>', lambda _m: "<script>" + js + "</script>", page)
    donnees = json.dumps(couches, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    a.sortie.write_text(page.replace("__DONNEES__", donnees), encoding="utf-8")
    for c, v in couches.items():
        print(f"{c} : {len(v['objets'])} objets, {len(v['cles'])} attributs, "
              f"{sum(1 for o in v['objets'] if o[1] is None)} sans géométrie")
    print(f"Carte : {a.sortie}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
