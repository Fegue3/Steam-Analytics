"""Passo 2 do processamento: transformação dos dados limpos no dataset final.

Lê as tabelas limpas em data/clean/ (passo 1, cleaning.py) e gera uma linha por
jogo e por hora UTC. Junta os jogadores e a loja (horário) com a ficha do jogo e
as estimativas SteamSpy (diárias), trata os valores em falta e cria variáveis
novas para a análise. Não faz pedidos às APIs.

Uso (na raiz do repositório):
    python -m src.processing.dataset
    python -m src.processing.dataset --clean data/clean --out data/processed/steam_dataset.csv

Carregar o resultado (notebook, app):
    from src.processing.dataset import load_dataset
    df = load_dataset()
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd

DEFAULT_CLEAN = Path("data/clean")
DEFAULT_OUT = Path("data/processed/steam_dataset.csv")
# Caminho absoluto: load_dataset() funciona a partir de qualquer pasta (notebook, app).
DATASET_PATH = Path(__file__).resolve().parents[2] / DEFAULT_OUT

# Lacunas de jogadores até este número de horas seguidas são interpoladas.
MAX_INTERP_HOURS = 2
# Número de etiquetas mais votadas guardadas por jogo.
TOP_TAGS = 3
DAYS_PT = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
POPULARITY = ["Baixa", "Média-baixa", "Média-alta", "Alta"]
YES = {"Sim": True, "Não": False}

COLUMNS = [
    # Identificação e tempo
    "hora_utc", "data_utc", "appid", "jogo", "categoria",
    "hora_dia_utc", "dia_semana", "fim_de_semana",
    # Jogadores (observado e tratado)
    "jogadores", "estado_jogadores", "jogadores_tratado", "jogadores_interpolado",
    "log_jogadores", "jogadores_media_jogo", "jogadores_rel_media", "jogadores_z",
    "var_jogadores_1h_pct", "popularidade",
    # Loja (horário)
    "estado_loja", "preco_usd", "preco_original_usd", "desconto_pct", "em_desconto",
    "gratuito", "avaliacoes_total", "novas_avaliacoes_1h", "avaliacoes_positivas_pct",
    "avaliacao_loja",
    # Ficha do jogo (fixa no período)
    "editora", "produtora", "lancamento", "idade_anos", "etiquetas_top",
    "n_idiomas", "n_plataformas", "steam_deck",
    # SteamSpy (fixo no período)
    "proprietarios_estimados",
]


def read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, encoding="utf-8-sig")


def read_hourly(clean: Path) -> pd.DataFrame:
    files = sorted((clean / "horario").glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"Sem ficheiros horários em {clean / 'horario'}")
    return pd.concat([read(f) for f in files], ignore_index=True)


def latest_ok(table: pd.DataFrame, state: str) -> pd.DataFrame:
    """Última ficha válida de cada jogo (os valores quase não mudam no período)."""
    ok = table[table[state] == "OK"].sort_values("data_utc")
    return ok.groupby("appid", as_index=False).last()


def top_tags(weighted: str | float, n: int = TOP_TAGS) -> str | float:
    """'Action (1613); FPS (1446); ...' -> 'Action; FPS; ...' (já vem ordenado por votos)."""
    if not isinstance(weighted, str) or not weighted.strip():
        return np.nan
    names = [re.sub(r"\s*\(\d+\)\s*$", "", part).strip() for part in weighted.split(";")]
    return "; ".join(name for name in names[:n] if name)


def game_features(clean: Path, start: pd.Timestamp) -> pd.DataFrame:
    meta = latest_ok(read(clean / "metadados_diarios.csv"), "estado_metadados")
    released = pd.to_datetime(meta["lancamento"], errors="coerce")
    platforms = meta[["windows", "mac", "linux"]].eq("Sim")  # "Sim" -> True; "Não" ou vazio -> False
    features = pd.DataFrame({
        "appid": meta["appid"],
        "editora": meta["editora"],
        "produtora": meta["produtora"],
        "lancamento": released.dt.date,
        "idade_anos": ((start.tz_localize(None) - released).dt.days / 365.25).round(2),
        "etiquetas_top": meta["etiquetas_com_peso"].map(top_tags),
        "n_idiomas": meta["idiomas"],
        "n_plataformas": platforms.sum(axis=1).astype("Int64"),
        "steam_deck": meta["steam_deck"],
    })
    spy = latest_ok(read(clean / "steamspy_diario.csv"), "estado_steamspy")
    spy = spy.assign(proprietarios_estimados=(spy["proprietarios_min_estimados"]
                                              + spy["proprietarios_max_estimados"]) / 2)
    return features.merge(spy[["appid", "proprietarios_estimados"]], on="appid", how="left")


def interpolate_players(df: pd.DataFrame) -> pd.DataFrame:
    """Interpola só lacunas curtas (≤ MAX_INTERP_HOURS) entre duas leituras válidas."""
    filled = df.groupby("appid")["jogadores"].transform(
        lambda s: s.interpolate(method="linear", limit=MAX_INTERP_HOURS, limit_area="inside"))
    # interpolate(limit=...) preenche parte de lacunas longas: anula-se essas lacunas inteiras.
    missing = df["jogadores"].isna()
    run_id = (missing != missing.groupby(df["appid"]).shift()).cumsum()
    run_len = missing.groupby([df["appid"], run_id]).transform("sum")
    filled = filled.where(~missing | (run_len <= MAX_INTERP_HOURS))
    df["jogadores_tratado"] = filled.round()
    df["jogadores_interpolado"] = missing & filled.notna()
    return df


def build_dataset(clean: Path = DEFAULT_CLEAN) -> pd.DataFrame:
    df = read_hourly(clean)
    df["hora_utc"] = pd.to_datetime(df["hora_utc"], utc=True)
    df = df.sort_values(["appid", "hora_utc"], ignore_index=True)
    expected = df["appid"].nunique() * df["hora_utc"].nunique()
    if len(df) != expected or df.duplicated(["appid", "hora_utc"]).any():
        raise ValueError("A grelha jogo × hora não está completa ou tem repetidos")

    # Tempo
    df["data_utc"] = df["hora_utc"].dt.date
    df["hora_dia_utc"] = df["hora_utc"].dt.hour
    weekday = df["hora_utc"].dt.day_of_week
    df["dia_semana"] = weekday.map(dict(enumerate(DAYS_PT)))
    df["fim_de_semana"] = weekday >= 5

    # Jogadores: valores em falta, transformação e normalização por jogo
    df = interpolate_players(df)
    by_game = df.groupby("appid")["jogadores_tratado"]
    # Arredondado: o último decimal de log1p varia entre versões do numpy.
    df["log_jogadores"] = np.log1p(df["jogadores_tratado"]).round(10)
    df["jogadores_media_jogo"] = by_game.transform("mean").round(2)
    df["jogadores_rel_media"] = (df["jogadores_tratado"] / df["jogadores_media_jogo"]).round(4)
    std = by_game.transform("std").replace(0, np.nan)
    df["jogadores_z"] = ((df["jogadores_tratado"] - df["jogadores_media_jogo"]) / std).round(4)
    previous = by_game.shift()
    df["var_jogadores_1h_pct"] = ((df["jogadores_tratado"] - previous)
                                  / previous.replace(0, np.nan) * 100).round(2)
    means = df.groupby("appid")["jogadores_media_jogo"].first()
    tiers = pd.qcut(means, q=len(POPULARITY), labels=POPULARITY)
    df["popularidade"] = df["appid"].map(tiers).astype(str)

    # Loja
    df["gratuito"] = df["gratuito"].map(YES).astype("boolean")
    df["em_desconto"] = (df["desconto_pct"] > 0).astype("boolean").where(df["desconto_pct"].notna())
    df["novas_avaliacoes_1h"] = df.groupby("appid")["avaliacoes_total"].diff()

    # Ficha do jogo e SteamSpy
    start = df["hora_utc"].min()
    df = df.merge(game_features(clean, start), on="appid", how="left", validate="many_to_one")

    df["hora_utc"] = df["hora_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return df[COLUMNS]


def summary(df: pd.DataFrame) -> str:
    lines = [
        f"Linhas: {len(df):,} ({df['appid'].nunique()} jogos × {df['hora_utc'].nunique()} horas)",
        f"Período: {df['hora_utc'].min()} a {df['hora_utc'].max()}",
        f"Jogadores em falta (observado): {df['jogadores'].isna().sum():,}",
        f"Jogadores interpolados: {int(df['jogadores_interpolado'].sum()):,}",
        f"Jogadores em falta (tratado): {df['jogadores_tratado'].isna().sum():,}",
    ]
    return "\n".join(lines)


# Carregamento do dataset final (exigido pelo enunciado).

CATEGORIES = ["Competitivos", "AAA", "Independentes", "Estratégia e simulação",
              "Sobrevivência e cooperação"]
REVIEW_SCORES = ["Overwhelmingly Negative", "Very Negative", "Negative", "Mostly Negative",
                 "Mixed", "Mostly Positive", "Positive", "Very Positive",
                 "Overwhelmingly Positive"]

DTYPES = {
    "appid": "int64",
    "hora_dia_utc": "int8",
    "jogadores": "Int64",
    "jogadores_tratado": "Int64",
    "avaliacoes_total": "Int64",
    "novas_avaliacoes_1h": "Int64",
    "n_idiomas": "Int64",
    "n_plataformas": "Int64",
    "fim_de_semana": "boolean",
    "jogadores_interpolado": "boolean",
    "em_desconto": "boolean",
    "gratuito": "boolean",
    "jogo": "string",
    "editora": "string",
    "produtora": "string",
    "etiquetas_top": "string",
    "estado_jogadores": "category",
    "estado_loja": "category",
    "steam_deck": "category",
}
ORDERED = {
    "categoria": CATEGORIES,
    "dia_semana": DAYS_PT,
    "popularidade": POPULARITY,
    "avaliacao_loja": REVIEW_SCORES,
}


def load_dataset(path: str | Path = DATASET_PATH) -> pd.DataFrame:
    """Lê o CSV final com os tipos certos.

    - `hora_utc`: datetime com fuso UTC; `data_utc` e `lancamento`: datetime (dia).
    - Inteiros com falta usam `Int64` e booleanos com falta usam `boolean` (pd.NA).
    - `categoria`, `dia_semana`, `popularidade` e `avaliacao_loja` são categorias ordenadas.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} não existe. Gerar com: python -m src.processing.dataset")
    df = pd.read_csv(path, dtype=DTYPES, encoding="utf-8")
    df["hora_utc"] = pd.to_datetime(df["hora_utc"], utc=True)
    df["data_utc"] = pd.to_datetime(df["data_utc"])
    df["lancamento"] = pd.to_datetime(df["lancamento"])
    for column, order in ORDERED.items():
        df[column] = pd.Categorical(df[column], categories=order, ordered=True)
    return df


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clean", type=Path, default=DEFAULT_CLEAN)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    df = build_dataset(args.clean)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False, encoding="utf-8", lineterminator="\n")
    print(summary(df))
    print(f"Gravado em {args.out} ({args.out.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
