"""Grava os URLs das capas que não estão no caminho clássico do CDN da Steam.

A maioria dos jogos tem a capa em `steam/apps/{appid}/header.jpg`. Os jogos mais recentes
usam um caminho com hash; para esses pedimos `header_image` à loja e guardamos em
`data/processed/imagens.csv` (appid,url). Corre uma vez:

    python3 streamlit_app/images.py
"""
from __future__ import annotations

import csv
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
GAMES = ROOT / "config" / "games.csv"
OUT = ROOT / "data" / "processed" / "imagens.csv"
CDN = "https://cdn.akamai.steamstatic.com/steam/apps/{}/header.jpg"
STORE = "https://store.steampowered.com/api/appdetails"


def classic_ok(appid: int) -> bool:
    return requests.head(CDN.format(appid), timeout=10).status_code == 200


def store_header(appid: int) -> str | None:
    response = requests.get(STORE, params={"appids": appid, "filters": "basic"}, timeout=15)
    entry = response.json().get(str(appid), {})
    return entry.get("data", {}).get("header_image") if entry.get("success") else None


def main() -> None:
    with GAMES.open(encoding="utf-8") as f:
        appids = [int(row["appid"]) for row in csv.DictReader(f)]
    with ThreadPoolExecutor(16) as pool:
        missing = [a for a, ok in zip(appids, pool.map(classic_ok, appids)) if not ok]
    rows = []
    for appid in missing:
        url = store_header(appid)
        if url:
            rows.append((appid, url))
        time.sleep(1.5)  # a loja limita pedidos
    with OUT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["appid", "url"])
        writer.writerows(rows)
    print(f"{len(appids) - len(missing)} no CDN clássico, {len(rows)}/{len(missing)} resolvidos pela loja -> {OUT}")


if __name__ == "__main__":
    main()
