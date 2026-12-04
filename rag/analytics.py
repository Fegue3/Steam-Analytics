"""Operações fechadas sobre os dados já tratados; nunca altera o DataFrame recebido."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from rag.corpus import ROOT, latest_valid

BASIS = {"tratados": "jogadores_tratado", "observados": "jogadores"}


@dataclass(frozen=True)
class Scope:
    appids: tuple[int, ...] = ()
    category: str | None = None
    start: str | None = None
    end: str | None = None
    basis: str = "tratados"
    hour: int | None = None


@dataclass
class Calculation:
    operation: str
    summary: str
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    details: dict = field(default_factory=dict)

    def evidence_lines(self) -> list[str]:
        """Serialização legível de factos calculados; nunca é uma resposta alternativa."""
        def number(value, digits=0):
            if pd.isna(value):
                return "desconhecido"
            return f"{float(value):.{digits}f}".replace(".", ",")

        if self.operation == "groups":
            lines = ["A estatística comparada é a MEDIANA das médias de jogadores por jogo, não a média das medianas nem o total de horas."]
            for category, group in self.tables["Categoria e tipo"].groupby("categoria", observed=True):
                values = group.set_index("tipo")
                parts = [f"{kind}: mediana {number(row.mediana_das_medias)} jogadores; {int(row.jogos)} jogos"
                         for kind, row in values.iterrows()]
                line = str(category) + ": " + "; ".join(parts) + "."
                if {"Gratuito", "Pago"} <= set(values.index):
                    a, b = values.loc["Gratuito", "mediana_das_medias"], values.loc["Pago", "mediana_das_medias"]
                    if pd.notna(a) and pd.notna(b):
                        line += " A mediana dos gratuitos é " + ("maior" if a > b else "menor" if a < b else "igual") + " à dos pagos."
                    else:
                        line += " Faltam valores válidos para comparar as medianas."
                else:
                    line += " Não há comparação gratuito/pago nesta categoria por faltar um dos grupos."
                lines.append(line)
            return lines
        if self.operation == "reviews":
            labels = {"percentagem_positiva": "PERCENTAGEM de avaliações positivas",
                      "total_avaliacoes": "NÚMERO TOTAL de avaliações", "novas_avaliacoes": "NÚMERO de novas avaliações no intervalo"}
            lines = []
            for _, row in self.tables["Correlações"].iterrows():
                lines.append(f"Correlação de {labels[row['variável']]} com MÉDIA DE JOGADORES: "
                             f"Spearman {number(row.Spearman, 3)}; Pearson {number(row.Pearson, 3)}; {int(row.jogos)} jogos.")
                if pd.notna(row.Spearman) and abs(row.Spearman) < 0.1:
                    lines.append("Este coeficiente de Spearman está próximo de zero: associação monotónica muito fraca nesta amostra.")
            return lines
        if self.operation == "temporal":
            d = self.details
            lines = [self.summary]
            if "pico_hora_utc" in d:
                lines.append(f"Pico às {d['pico_hora_utc']}h UTC; vale às {d['vale_hora_utc']}h UTC.")
            if "razao_mediana_fim_semana_uteis" in d:
                lines.append("Mediana das razões por jogo (média ao fim de semana / média nos dias úteis): "
                             + number(d["razao_mediana_fim_semana_uteis"], 3) + ".")
            return lines
        if self.operation in {"ranking", "compare"}:
            table = next(iter(self.tables.values()))
            return [
                (f"Posição {int(row['posição'])}: " if "posição" in row else "")
                + f"{row.jogo}: MÉDIA {number(row.media)} jogadores simultâneos; PICO {number(row.pico)}; "
                + f"{int(row.horas_validas)} horas válidas de {int(row.horas_esperadas)} esperadas; "
                + f"{int(row.interpolados)} valores interpolados."
                for _, row in table.head(20).iterrows()]
        if self.operation == "quality":
            row = self.tables["Qualidade"].iloc[0]
            return [self.summary, f"Grelha: {int(row.linhas)} linhas; observados em falta: {int(row.observados_em_falta)}; "
                    f"valores preenchidos por interpolação: {int(row.valores_interpolados)}; tratados ainda em falta: {int(row.tratados_em_falta)}. "
                    "A interpolação preenche valores nas linhas existentes, sem criar novas linhas."]
        if self.operation == "owners":
            return [f"{row.jogo}: intervalo SteamSpy {number(row.proprietarios_min_estimados)} a "
                    f"{number(row.proprietarios_max_estimados)} proprietários estimados; "
                    f"ponto médio {number(row.ponto_medio_estimado)}; ficha {row.data_utc}."
                    for _, row in self.tables["Proprietários estimados"].head(20).iterrows()]
        if self.operation == "snapshot":
            lines = [f"{row['referência']}: {row.hora_utc}; {int(row.observados)} de {int(row.jogos_esperados)} jogos observados."
                     for _, row in self.tables["Cobertura das horas"].iterrows()]
            for _, row in self.tables["Na última hora existente"].iterrows():
                lines.append(f"{row.jogo}: jogadores {number(row[self.details['coluna']])}; "
                             f"estado jogadores {row.estado_jogadores}; preço {number(row.preco_usd, 2)} USD; "
                             f"desconto {number(row.desconto_pct)}%; total de avaliações {number(row.avaliacoes_total)}; "
                             f"percentagem positiva {number(row.avaliacoes_positivas_pct)}%; estado loja {row.estado_loja}.")
            return lines
        if self.operation == "discounts":
            return [f"Grupo {row.grupo}: {int(row.jogos)} jogos; razão mediana entre semanas {number(row.razao_mediana, 3)}; "
                    f"variação mediana {number(row.variacao_mediana_pct, 1)}%."
                    for _, row in self.tables["Comparação entre semanas"].iterrows()]
        return [name + ": " + table.head(20).to_csv(index=False, float_format="%.3f") for name, table in self.tables.items()]


def select(frame: pd.DataFrame, scope: Scope) -> pd.DataFrame:
    if scope.basis not in BASIS:
        raise ValueError("A base deve ser 'tratados' ou 'observados'.")
    first, last = frame.hora_utc.min(), frame.hora_utc.max()
    start = pd.Timestamp(scope.start, tz="UTC") if scope.start else first.normalize()
    end = pd.Timestamp(scope.end, tz="UTC") if scope.end else last.normalize()
    if start > end:
        raise ValueError("O início do intervalo é posterior ao fim.")
    if start < first.normalize() or end > last.normalize():
        raise ValueError(f"O snapshot cobre apenas {first:%d/%m/%Y} a {last:%d/%m/%Y}, em UTC.")
    mask = frame.hora_utc.ge(start) & frame.hora_utc.lt(end + pd.Timedelta(days=1))
    if scope.appids:
        unknown = set(scope.appids) - set(frame.appid.unique())
        if unknown:
            raise ValueError(f"AppIDs fora da amostra: {sorted(unknown)}.")
        mask &= frame.appid.isin(scope.appids)
    if scope.category:
        if scope.category not in frame.categoria.astype(str).unique():
            raise ValueError("A categoria indicada não pertence à amostra.")
        mask &= frame.categoria.eq(scope.category)
    if scope.hour is not None:
        if scope.hour not in range(24):
            raise ValueError("A hora UTC deve estar entre 0 e 23.")
        mask &= frame.hora_utc.dt.hour.eq(scope.hour)
    rows = frame.loc[mask]
    if rows.empty:
        raise ValueError("Não existem linhas para a combinação de jogos, categoria e período.")
    return rows


def coverage(rows: pd.DataFrame, scope: Scope) -> dict:
    column = BASIS[scope.basis]
    return {
        "periodo_utc": f"{rows.hora_utc.min():%Y-%m-%d %H:%M} a {rows.hora_utc.max():%Y-%m-%d %H:%M}",
        "coluna": column, "base": scope.basis, "jogos": int(rows.appid.nunique()),
        "linhas_esperadas": len(rows), "valores_utilizados": int(rows[column].count()),
        "observados_em_falta": int(rows.jogadores.isna().sum()),
        "interpolados_utilizados": int(rows.jogadores_interpolado.sum()) if scope.basis == "tratados" else 0,
        "sem_valor_na_base": int(rows[column].isna().sum()),
        "estados_jogadores": {str(k): int(v) for k, v in rows.estado_jogadores.value_counts().items()},
        "unidade": "jogadores em simultâneo; não utilizadores únicos nem vendas",
    }


def per_game(rows: pd.DataFrame, scope: Scope) -> pd.DataFrame:
    column = BASIS[scope.basis]
    result = rows.groupby("appid", sort=True).agg(
        jogo=("jogo", "first"), categoria=("categoria", "first"),
        media=(column, "mean"), pico=(column, "max"),
        horas_validas=(column, "count"), horas_esperadas=("hora_utc", "size"),
        interpolados=("jogadores_interpolado", "sum"))
    if scope.basis == "observados":
        result["interpolados"] = 0
    return result.reset_index()


def _rank(rows, scope, top):
    table = per_game(rows, scope).dropna(subset=["media"])
    table = table.sort_values(["media", "appid"], ascending=[False, True]).head(top).reset_index(drop=True)
    table.insert(0, "posição", range(1, len(table) + 1))
    return Calculation("ranking", "Ranking pela média de jogadores no intervalo selecionado. "
                       "Todos os jogos elegíveis são considerados antes de selecionar o top; "
                       "empates são ordenados por AppID.", {"Ranking": table})


def _temporal(rows, scope):
    column = BASIS[scope.basis]
    local = rows[["appid", "hora_utc", "hora_dia_utc", "dia_semana", "fim_de_semana", column]].copy()
    values = local[column].astype(float)
    means = values.groupby(local.appid).transform("mean").replace(0, float("nan"))
    local["atividade_relativa"] = values / means
    # Primeiro uma observação por jogo/grupo: jogos com falhas não perdem peso.
    hourly = (local.groupby(["appid", "hora_dia_utc", "fim_de_semana"], observed=True)
              .atividade_relativa.mean().groupby(["hora_dia_utc", "fim_de_semana"]).mean().reset_index())
    daily = (local.groupby(["appid", "dia_semana"], observed=True).atividade_relativa.mean()
             .groupby("dia_semana", observed=True).mean().reset_index())
    types = local.groupby(["appid", "fim_de_semana"], observed=True)[column].mean().unstack()
    ratios = (types[True] / types[False].replace(0, float("nan"))).dropna() if {True, False} <= set(types) else pd.Series(dtype=float)
    summary = "Atividade relativa à média de cada jogo neste intervalo, com peso igual por jogo."
    if not ratios.empty:
        summary += (f" {int(ratios.gt(1).sum())} de {len(ratios)} jogos com dados nos dois tipos "
                    "de dia têm maior média ao fim de semana.")
    if scope.hour is not None or not {True, False} <= set(local.fim_de_semana.dropna()):
        summary += " O filtro não permite comparar um ciclo completo de dias úteis e fim de semana."
    profile = (local.groupby(["appid", "hora_dia_utc"], observed=True).atividade_relativa.mean()
               .groupby("hora_dia_utc").mean().dropna())
    facts = {}
    if not profile.empty:
        facts.update(pico_hora_utc=int(profile.idxmax()), vale_hora_utc=int(profile.idxmin()))
    if not ratios.empty:
        facts.update(jogos_com_mais_atividade_fim_semana=int(ratios.gt(1).sum()),
                     jogos_comparaveis=len(ratios), razao_mediana_fim_semana_uteis=float(ratios.median()))
    return Calculation("temporal", summary, {"Por hora e tipo de dia": hourly, "Por dia da semana": daily},
                       {"normalizacao": "valor / média do próprio jogo no intervalo; não a média do snapshot", **facts})


def _groups(rows, scope):
    games = per_game(rows, scope).set_index("appid")
    types = rows.sort_values("hora_utc").groupby("appid").gratuito.last()
    games["tipo"] = types.map({True: "Gratuito", False: "Pago"}).fillna("Desconhecido")
    table = (games.groupby(["categoria", "tipo"], observed=True).agg(
        jogos=("jogo", "size"), jogos_com_atividade=("media", "count"),
        mediana_das_medias=("media", "median"), media_das_medias=("media", "mean"))
        .reset_index())
    comparisons = []
    for category, group in table.groupby("categoria", observed=True):
        medians = group.set_index("tipo").mediana_das_medias
        if {"Gratuito", "Pago"} <= set(medians.index) and pd.notna(medians["Gratuito"]) and pd.notna(medians["Pago"]):
            free, paid = float(medians["Gratuito"]), float(medians["Pago"])
            comparisons.append({"categoria": str(category), "mediana_gratuitos": round(free, 3),
                                "mediana_pagos": round(paid, 3),
                                "maior_mediana": "Gratuito" if free > paid else "Pago" if paid > free else "Iguais"})
    return Calculation("groups", "Cada jogo contribui uma vez. Comparam-se as medianas das médias "
                       "por jogo; grupos sem gratuitos não recebem uma mediana zero.",
                       {"Categoria e tipo": table},
                       {"tipo": "último gratuito conhecido no intervalo; desconhecidos identificados separadamente",
                        "comparacoes_das_medianas": comparisons})


def _reviews(rows, scope):
    games = per_game(rows, scope).set_index("appid")
    grouped = rows.sort_values("hora_utc").groupby("appid")
    games["percentagem_positiva"] = grouped.avaliacoes_positivas_pct.median()
    games["total_avaliacoes"] = grouped.avaliacoes_total.last().astype(float)
    games["novas_avaliacoes"] = (grouped.avaliacoes_total.last() - grouped.avaliacoes_total.first()).astype(float)
    correlations = []
    for key in ["percentagem_positiva", "total_avaliacoes", "novas_avaliacoes"]:
        pairs = games[["media", key]].dropna()
        valid = len(pairs) > 1 and pairs.media.nunique() > 1 and pairs[key].nunique() > 1
        correlations.append({"variável": key, "jogos": len(pairs),
                             "Pearson": pairs.media.corr(pairs[key]) if valid else float("nan"),
                             "Spearman": pairs.media.rank().corr(pairs[key].rank()) if valid else float("nan")})
    return Calculation("reviews", "Correlação entre jogos, com uma linha por AppID. "
                       "Quantidade de avaliações e percentagem positiva são medidas diferentes. "
                       "Associação não demonstra causalidade.", {"Correlações": pd.DataFrame(correlations)},
                       {"avaliacoes": "percentagem positiva mediana; total último válido; novas = último − primeiro no intervalo"})


def _discounts(rows, scope):
    first, last = rows.hora_utc.min(), rows.hora_utc.max()
    if first > pd.Timestamp("2026-10-28", tz="UTC") or last < pd.Timestamp("2026-11-06T23:00Z") or scope.hour is not None:
        raise ValueError("A comparação de descontos suporta apenas o protocolo da EDA: "
                         "28–30/10 versus 04–06/11/2026, dias completos. Remove o filtro de datas/horas.")
    column = BASIS[scope.basis]

    def window(start, end):
        chosen = rows[rows.hora_utc.ge(pd.Timestamp(start, tz="UTC")) &
                      rows.hora_utc.lt(pd.Timestamp(end, tz="UTC"))]
        return chosen.groupby("appid").agg(jogadores=(column, "mean"), desconto=("em_desconto", "mean"))

    one, two = window("2026-10-28", "2026-10-31"), window("2026-11-04", "2026-11-07")
    paired = one.join(two, lsuffix="_1", rsuffix="_2").dropna()
    paired = paired[paired.jogadores_1.gt(0)]
    paired["grupo"] = "igual"
    paired.loc[paired.desconto_1.lt(0.5) & paired.desconto_2.ge(0.5), "grupo"] = "entrou"
    paired.loc[paired.desconto_1.ge(0.5) & paired.desconto_2.lt(0.5), "grupo"] = "saiu"
    paired["razao"] = paired.jogadores_2 / paired.jogadores_1
    table = paired.groupby("grupo").agg(jogos=("razao", "count"), razao_mediana=("razao", "median")).reset_index()
    table["variacao_mediana_pct"] = (table.razao_mediana - 1) * 100
    return Calculation("discounts", "Comparação dos mesmos dias da semana, por jogo. "
                       "O grupo 'igual' inclui jogos cujo estado de desconto não mudou. "
                       "O período curto e atualizações/eventos simultâneos impedem uma conclusão causal.",
                       {"Comparação entre semanas": table},
                       {"janelas_utc": ["28–30/10/2026", "04–06/11/2026"],
                        "regra_desconto": "desconto em pelo menos 50% das horas com estado conhecido em cada janela",
                        "jogos_excluidos_sem_par_valido": int(rows.appid.nunique() - len(paired))})


def _quality(rows, scope):
    table = pd.DataFrame([{"linhas": len(rows), "observados_em_falta": int(rows.jogadores.isna().sum()),
                           "valores_interpolados": int(rows.jogadores_interpolado.sum()),
                           "tratados_em_falta": int(rows.jogadores_tratado.isna().sum())}])
    return Calculation("quality", "'jogadores' guarda observações válidas após limpeza. "
                       "'jogadores_tratado' acrescenta interpolação linear apenas em lacunas interiores "
                       "de até duas horas; 'jogadores_interpolado' identifica essas estimativas. "
                       "A RAG não volta a preencher valores. Falta de dados não significa zero.", {"Qualidade": table})


def _snapshot(rows, scope):
    counts = rows.groupby("hora_utc").jogadores.count()
    expected = rows.appid.nunique()
    complete = counts[counts.ge(0.95 * expected)]
    last = rows.hora_utc.max()
    reference = complete.index.max() if not complete.empty else None
    records = [{"referência": "Última hora existente", "hora_utc": last,
                "observados": int(counts.loc[last]), "jogos_esperados": expected}]
    if reference is not None:
        records.append({"referência": "Última hora com cobertura observada ≥95%", "hora_utc": reference,
                        "observados": int(counts.loc[reference]), "jogos_esperados": expected})
    at = rows[rows.hora_utc.eq(last)][["appid", "jogo", BASIS[scope.basis], "estado_jogadores", "jogadores_interpolado",
                                     "preco_usd", "desconto_pct", "avaliacoes_total", "avaliacoes_positivas_pct", "estado_loja"]]
    if len(at) > 10:
        at = at.nlargest(10, BASIS[scope.basis])
    tables = {"Cobertura das horas": pd.DataFrame(records), "Na última hora existente": at.reset_index(drop=True)}
    if reference is not None and not scope.appids:
        current = rows[rows.hora_utc.eq(reference)]
        tables["Mais jogadores na hora comparável"] = current.nlargest(5, BASIS[scope.basis])[
            ["appid", "jogo", BASIS[scope.basis]]].reset_index(drop=True)
    return Calculation("snapshot", "'Atual' refere-se exclusivamente ao snapshot datado. "
                       "A última hora existente e a última hora com cobertura suficiente podem diferir. "
                       "Não se arrastam valores anteriores para a última hora.", tables,
                       {"hora_comparavel": str(reference) if reference is not None else "Sem cobertura suficiente"})


def owners(frame: pd.DataFrame, scope: Scope, root: Path = ROOT) -> Calculation:
    rows = select(frame, scope)
    games = rows.groupby("appid").agg(jogo=("jogo", "first"), ponto_medio_estimado=("proprietarios_estimados", "first"))
    spy = latest_valid(pd.read_csv(root / "data/clean/steamspy_diario.csv", encoding="utf-8-sig"), "estado_steamspy")
    table = games.join(spy[["proprietarios_min_estimados", "proprietarios_max_estimados", "data_utc"]]).reset_index()
    return Calculation("owners", "Uma estimativa por jogo, sem somar repetições horárias. "
                       "O ponto médio do intervalo SteamSpy não é uma contagem exata nem vendas. "
                       "Estas fichas são as últimas válidas do snapshot, não estimativas históricas do intervalo filtrado.",
                       {"Proprietários estimados": table},
                       {**coverage(rows, scope), "fonte_intervalos": "data/clean/steamspy_diario.csv"})


def calculate(frame: pd.DataFrame, operation: str, scope: Scope, top: int = 5) -> Calculation:
    rows = select(frame, scope)
    functions = {"compare": lambda r, s: Calculation("compare", "Média e pico recalculados no intervalo pedido.",
                                                     {"Jogos": per_game(r, s)}),
                 "ranking": lambda r, s: _rank(r, s, max(1, min(int(top), 20))),
                 "temporal": _temporal, "groups": _groups, "reviews": _reviews,
                 "discounts": _discounts, "quality": _quality, "snapshot": _snapshot}
    if operation not in functions:
        raise ValueError("Operação analítica não suportada.")
    result = functions[operation](rows, scope)
    result.details = {**coverage(rows, scope), **result.details}
    if operation == "discounts":
        mask = ((rows.hora_utc.ge(pd.Timestamp("2026-10-28", tz="UTC")) & rows.hora_utc.lt(pd.Timestamp("2026-10-31", tz="UTC"))) |
                (rows.hora_utc.ge(pd.Timestamp("2026-11-04", tz="UTC")) & rows.hora_utc.lt(pd.Timestamp("2026-11-07", tz="UTC"))))
        result.details.update(coverage(rows.loc[mask], scope))
    return result
