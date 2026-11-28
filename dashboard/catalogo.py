"""Catálogo de perguntas prováveis e as fichas (números) que respondem cada uma.

Cada pergunta tem um id estável, um texto canônico, variações de redação e uma
função que monta a FICHA a partir do scorecard do recorte (`p`) e de um contexto
(`ctx`: as linhas do recorte e os scorecards dos outros países no mesmo mês e visão).
A ficha só contém números já formatados em pt-BR: a IA redige o texto copiando esses
números, e `respostas.py` recusa o texto se aparecer um número que não esteja na ficha.

Quando o recorte não permite responder, a ficha traz `sem_dados` com a explicação, e a
resposta sai direto dessa frase, sem IA.

As fichas são calculadas pelo job de snapshot para todos os recortes.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable

import pandas as pd

from .data import POR_ID as KPI_POR_ID
from .data import (MIN_ENTREGAS_TRANSP, _dec, _int, _pct, _pp, formatar, formatar_delta, kpi_de,
                   moeda)


@dataclass
class Contexto:
    cur: pd.DataFrame                  # linhas do recorte (país × janela de meses)
    paises: dict[str, dict]            # slug → scorecard do mesmo mês e visão (inclui o próprio país)


class SemDados(Exception):
    """O recorte não permite responder; a mensagem vira a resposta."""


STATUS_TXT = {"verde": "na meta", "amarelo": "atenção (perto da meta)", "vermelho": "fora da meta",
              "sem_meta": "sem meta"}
# KPIs que podem ser comparados entre países (sem moeda; volumes absolutos não entram)
COMPARAVEIS = ["otd", "otif", "atraso_medio", "primeira_tentativa", "frete_receita", "cancelamento", "nota",
               "satisfeitos", "avaria", "devolucao", "lead_h", "despacho_24h", "aderencia_sla"]


def _v(p: dict, k: dict, x: float | None = None) -> str:
    return formatar(k["fmt"], k["valor"] if x is None else x, p["pais"]["moeda"])


def _meta(p: dict, k: dict) -> str:
    if k["meta"] is None:
        return k["meta_regra"] or "sem meta"
    m = _v(p, k, k["meta"])
    return f"{m} ({k['meta_regra']})" if k["meta_regra"] else m


def _linha(p: dict, k: dict, *, grupo: str | None = None) -> dict:
    out = {"indicador": k["label"]}
    if grupo:
        out["grupo"] = grupo
    out.update({"valor": _v(p, k), "meta": _meta(p, k), "status": STATUS_TXT[k["status"]],
                "variação vs ano anterior": formatar_delta(k)})
    return out


def _kpis(p: dict):
    for g in p["grupos"]:
        for k in g["kpis"]:
            yield g, k


def _base(p: dict) -> dict:
    r = p["recorte"]
    return {"País": p["pais"]["nome"], "Recorte": f"{r['label']} ({r['visao_label'].lower()})",
            "Comparação": r["comparacao"] or "sem base do ano anterior",
            "Moeda": p["pais"]["moeda"]["codigo"]}


def _transportadoras(cur: pd.DataFrame) -> list[dict]:
    fin = cur[cur["finalizada"]]
    out = []
    for nome, g in fin.groupby("transportadora"):
        if len(g) < MIN_ENTREGAS_TRANSP:
            continue
        otd, sla = g["no_prazo_ok"].mean(), g["sla_contratado_pct"].iloc[0] / 100
        out.append({"nome": nome, "modal": g["modal"].iloc[0], "otd": otd, "sla": sla, "gap": otd - sla,
                    "entregas": len(g), "participacao": len(g) / len(fin)})
    return sorted(out, key=lambda t: t["gap"])


def _motivos(cur: pd.DataFrame) -> list[dict]:
    atr = cur[cur["atrasada"] & cur["motivo_atraso"].notna()]
    vc = atr["motivo_atraso"].value_counts()
    return [{"motivo": k, "qtd": int(v), "pct": v / len(atr)} for k, v in vc.items()] if len(atr) else []


# --------------------------------------------------------------------------- #
# Fichas
# --------------------------------------------------------------------------- #

def f_vermelho(p: dict, ctx: Contexto) -> dict:
    vermelhos = [_linha(p, k, grupo=g["nome"]) for g, k in _kpis(p) if k["status"] == "vermelho"]
    amarelos = [{"indicador": k["label"], "valor": _v(p, k), "meta": _meta(p, k)}
                for g, k in _kpis(p) if k["status"] == "amarelo"]
    ficha = {"fatos": {**_base(p), "KPIs fora da meta": f"{len(vermelhos)} de 20",
                       "KPIs em atenção": f"{len(amarelos)} de 20"},
             "fora_da_meta": vermelhos, "em_atencao": amarelos}
    if not vermelhos:
        ficha["observacao"] = "Nenhum KPI está fora da meta neste recorte."
    return ficha


def f_metas(p: dict, ctx: Contexto) -> dict:
    r = p["resumo"]
    grupos = []
    for g in p["grupos"]:
        cont = {s: sum(k["status"] == s for k in g["kpis"]) for s in ("verde", "amarelo", "vermelho")}
        grupos.append({"grupo": g["nome"], "na meta": _int(cont["verde"]), "em atenção": _int(cont["amarelo"]),
                       "fora da meta": _int(cont["vermelho"])})
    return {"fatos": {**_base(p), "Na meta": f"{r['verde']} de 20", "Em atenção": f"{r['amarelo']} de 20",
                      "Fora da meta": f"{r['vermelho']} de 20"},
            "por_grupo": grupos,
            "fora_ou_perto_da_meta": [_linha(p, k, grupo=g["nome"]) for g, k in _kpis(p)
                                      if k["status"] in ("vermelho", "amarelo")]}


def _ranking(ctx: Contexto, kid: str) -> list[tuple[str, dict, dict]]:
    """[(slug, payload, kpi)] do melhor para o pior no KPI."""
    itens = [(s, q, kpi_de(q, kid)) for s, q in ctx.paises.items() if kpi_de(q, kid)["valor"] is not None]
    up = KPI_POR_ID[kid].bom_quando == "up"
    return sorted(itens, key=lambda t: t[2]["valor"], reverse=up)


def f_comparar_paises(p: dict, ctx: Contexto) -> dict:
    if len(ctx.paises) < 2:
        raise SemDados("Não há outros países com dados neste recorte para comparar.")
    eu = p["pais"]["id"]
    n = len(ctx.paises)
    linhas = []
    for kid in COMPARAVEIS:
        rk = _ranking(ctx, kid)
        pos = next((i for i, (s, _, _) in enumerate(rk, start=1) if s == eu), None)
        if pos is None:
            continue
        s_m, q_m, k_m = rk[0]
        linhas.append({"indicador": k_m["label"], f"{p['pais']['nome']}": _v(p, kpi_de(p, kid)),
                       "posição": f"{pos}º de {len(rk)}", "melhor país": q_m["pais"]["nome"],
                       "valor do melhor": _v(q_m, k_m)})
    metas = [{"país": q["pais"]["nome"], "na meta": f"{q['resumo']['verde']} de 20",
              "fora da meta": f"{q['resumo']['vermelho']} de 20"} for q in ctx.paises.values()]
    return {"fatos": {**_base(p), "Países comparados": _int(n),
                      "Critério": "só indicadores sem moeda; valores em moeda local não se comparam entre países"},
            "indicadores": linhas, "metas_por_pais": metas}


def f_ranking_servico(p: dict, ctx: Contexto) -> dict:
    if len(ctx.paises) < 2:
        raise SemDados("Não há outros países com dados neste recorte para comparar.")
    rk = _ranking(ctx, "otd")
    tabela = []
    for s, q, k in rk:
        tabela.append({"país": q["pais"]["nome"], "OTD": _v(q, k), "meta de OTD": _meta(q, k),
                       "OTIF": _v(q, kpi_de(q, "otif")), "atraso médio": _v(q, kpi_de(q, "atraso_medio")),
                       "entrega na 1ª tentativa": _v(q, kpi_de(q, "primeira_tentativa"))})
    melhor, pior = rk[0], rk[-1]
    return {"fatos": {"Recorte": _base(p)["Recorte"], "Melhor nível de serviço (OTD)": melhor[1]["pais"]["nome"],
                      "OTD do melhor": _v(melhor[1], melhor[2]), "Pior nível de serviço (OTD)": pior[1]["pais"]["nome"],
                      "OTD do pior": _v(pior[1], pior[2])},
            "paises": tabela}


def f_vs_ano_anterior(p: dict, ctx: Contexto) -> dict:
    if not p["recorte"]["comparacao"]:
        raise SemDados("Não há base do ano anterior para este recorte. Escolha um mês mais recente.")
    return {"fatos": _base(p),
            "indicadores": [{"grupo": g["nome"], "indicador": k["label"], "valor": _v(p, k),
                             "ano anterior": _v(p, k, k["ano_anterior"]) if k["ano_anterior"] is not None else "sem dados",
                             "variação": formatar_delta(k), "melhor quando": "sobe" if k["bom_quando"] == "up" else "cai"}
                            for g, k in _kpis(p)]}


def _mudanca(k: dict) -> float | None:
    """Mudança relativa vs ano anterior, positiva quando melhora (só para ordenar)."""
    v, a = k["valor"], k["ano_anterior"]
    if v is None or a is None or abs(a) < 1e-9:
        return None
    rel = (v - a) / abs(a)
    return rel if k["bom_quando"] == "up" else -rel


def f_pioraram(p: dict, ctx: Contexto) -> dict:
    if not p["recorte"]["comparacao"]:
        raise SemDados("Não há base do ano anterior para este recorte. Escolha um mês mais recente.")
    itens = [(g, k, _mudanca(k)) for g, k in _kpis(p)]
    itens = [t for t in itens if t[2] is not None]
    piores = sorted([t for t in itens if t[2] < 0], key=lambda t: t[2])[:5]
    melhores = sorted([t for t in itens if t[2] > 0], key=lambda t: t[2], reverse=True)[:3]
    linha = lambda g, k: {"grupo": g["nome"], "indicador": k["label"], "valor": _v(p, k),  # noqa: E731
                          "ano anterior": _v(p, k, k["ano_anterior"]), "variação": formatar_delta(k),
                          "status": STATUS_TXT[k["status"]]}
    return {"fatos": {**_base(p), "KPIs que pioraram": f"{sum(t[2] < 0 for t in itens)} de {len(itens)}",
                      "Critério": "ordenados pela piora relativa ao valor do ano anterior"},
            "mais_pioraram": [linha(g, k) for g, k, _ in piores],
            "mais_melhoraram": [linha(g, k) for g, k, _ in melhores]}


def f_otd_meta(p: dict, ctx: Contexto) -> dict:
    k = kpi_de(p, "otd")
    if k["valor"] is None:
        raise SemDados("Não há entregas finalizadas neste recorte para calcular o OTD.")
    tr = _transportadoras(ctx.cur)
    ficha = {
        "fatos": {**_base(p), "OTD": _v(p, k), "Meta de OTD": _meta(p, k), "Status": STATUS_TXT[k["status"]],
                  "Variação vs ano anterior": formatar_delta(k),
                  **{kpi_de(p, x)["label"]: _v(p, kpi_de(p, x)) for x in ("otif", "atraso_medio", "primeira_tentativa")},
                  "Transportadoras abaixo do SLA": f"{sum(t['gap'] < 0 for t in tr)} de {len(tr)}"},
        "piores_transportadoras": [{"nome": t["nome"], "OTD": _pct(t["otd"]), "SLA contratado": _pct(t["sla"], 0),
                                    "diferença": _pp(t["gap"]), "participação no volume": _pct(t["participacao"], 0)}
                                   for t in tr[:3]],
        "principais_motivos_de_atraso": [{"motivo": m["motivo"], "% dos atrasos": _pct(m["pct"], 0)}
                                         for m in _motivos(ctx.cur)[:3]],
    }
    fin = ctx.cur[ctx.cur["finalizada"]]
    regs = [(r, g["no_prazo_ok"].mean()) for r, g in fin.groupby("regiao") if len(g) >= 30]
    if len(regs) >= 2:
        r, v = min(regs, key=lambda t: t[1])
        ficha["pior_regiao"] = {"região": r, "OTD": _pct(v)}
    if k["status"] == "verde":
        ficha["observacao"] = "O OTD deste recorte está na meta ou acima dela."
    return ficha


def f_transportadoras_sla(p: dict, ctx: Contexto) -> dict:
    tr = _transportadoras(ctx.cur)
    if len(tr) < 2:
        raise SemDados("Há poucas entregas neste recorte para comparar transportadoras. "
                       "Escolha a visão 'Acumulado no ano'.")
    abaixo = [t for t in tr if t["gap"] < 0]
    linha = lambda t: {"nome": t["nome"], "modal": t["modal"], "OTD": _pct(t["otd"]),  # noqa: E731
                       "SLA contratado": _pct(t["sla"], 0), "diferença": _pp(t["gap"]), "entregas": _int(t["entregas"])}
    return {"fatos": {**_base(p), "Abaixo do SLA": f"{len(abaixo)} de {len(tr)} transportadoras",
                      "Volume com transportadoras abaixo do SLA": _pct(sum(t["participacao"] for t in abaixo), 0),
                      "Aderência ao SLA do país": _v(p, kpi_de(p, "aderencia_sla"))},
            "abaixo_do_sla": [linha(t) for t in abaixo],
            "dentro_do_sla": [linha(t) for t in tr if t["gap"] >= 0]}


def f_custo(p: dict, ctx: Contexto) -> dict:
    g = next(g for g in p["grupos"] if g["id"] == "custo")
    ent = ctx.cur[ctx.cur["tem_entrega"]]
    if ent.empty:
        raise SemDados("Não há entregas despachadas neste recorte.")
    tot = ent["custo_frete"].sum()
    modais = [{"modal": m, "% das entregas": _pct(len(x) / len(ent), 0), "% do frete": _pct(x["custo_frete"].sum() / tot, 0),
               "custo médio por entrega": moeda(x["custo_frete"].mean(), p["pais"]["moeda"])}
              for m, x in ent.groupby("modal")]
    return {"fatos": _base(p), "indicadores_de_custo": [_linha(p, k) for k in g["kpis"]],
            "frete_por_modal": sorted(modais, key=lambda r: r["modal"])}


def f_cliente(p: dict, ctx: Contexto) -> dict:
    g = next(g for g in p["grupos"] if g["id"] == "cliente")
    ent = ctx.cur[(ctx.cur["status_entrega"] == "Entregue") & ctx.cur["nota_cliente"].notna()]
    faixas = [("No prazo", 0, 0), ("1 dia", 1, 1), ("2 dias", 2, 2), ("3+ dias", 3, 999)]
    npa = []
    for label, lo, hi in faixas:
        x = ent[(ent["dias_atraso"] >= lo) & (ent["dias_atraso"] <= hi)]
        if len(x) >= 10:
            npa.append({"atraso": label, "nota média": _dec(x["nota_cliente"].mean(), 2), "avaliações": _int(len(x))})
    return {"fatos": {**_base(p), "Escala da nota": "1 a 5"},
            "indicadores_do_cliente": [_linha(p, k) for k in g["kpis"]],
            "nota_por_dias_de_atraso": npa}


def f_expedicao(p: dict, ctx: Contexto) -> dict:
    ent = ctx.cur[ctx.cur["tem_entrega"]]
    cds = [(cd, x) for cd, x in ent.groupby("cd") if len(x) >= 30]
    if len(cds) < 2:
        raise SemDados("Há poucos pedidos neste recorte para comparar os CDs. Escolha a visão 'Acumulado no ano'.")
    linhas = sorted(({"cd": cd, "tempo médio pedido→despacho": f"{_dec(x['lead_h'].mean())} h",
                      "despacho em até 24 h": _pct((x["lead_h"] <= 24).mean()), "pedidos despachados": _int(len(x)),
                      "_h": x["lead_h"].mean()} for cd, x in cds), key=lambda r: r["_h"], reverse=True)
    for r in linhas:
        r.pop("_h")
    k = kpi_de(p, "lead_h")
    return {"fatos": {**_base(p), "Tempo de expedição do país": _v(p, k), "Meta": _meta(p, k),
                      "Despacho em até 24 h do país": _v(p, kpi_de(p, "despacho_24h")),
                      "CD mais lento": linhas[0]["cd"], "CD mais rápido": linhas[-1]["cd"]},
            "cds": linhas}


def f_receita(p: dict, ctx: Contexto) -> dict:
    k = kpi_de(p, "receita")
    if k["valor"] is None:
        raise SemDados("Não há pedidos neste recorte.")
    spark = [s for s in k["spark"] if s["v"] is not None]
    ficha = {"fatos": {**_base(p), **{kpi_de(p, x)["label"]: _v(p, kpi_de(p, x)) for x in ("receita", "pedidos", "ticket")},
                       "Meta de receita": _meta(p, k), "Status da receita": STATUS_TXT[k["status"]],
                       "Variação da receita vs ano anterior": formatar_delta(k),
                       "Variação de pedidos vs ano anterior": formatar_delta(kpi_de(p, "pedidos")),
                       "Variação do ticket médio vs ano anterior": formatar_delta(kpi_de(p, "ticket"))},
             "receita_mensal": [{"mês": s["mes"], "receita": formatar("moeda_compacto", s["v"], p["pais"]["moeda"])}
                                for s in spark]}
    if spark:
        melhor, pior = max(spark, key=lambda s: s["v"]), min(spark, key=lambda s: s["v"])
        ficha["fatos"]["Melhor mês da série"] = melhor["mes"]
        ficha["fatos"]["Pior mês da série"] = pior["mes"]
    return ficha


# --------------------------------------------------------------------------- #
# Catálogo
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Pergunta:
    id: str
    texto: str
    ficha: Callable[[dict, Contexto], dict]
    variacoes: tuple[str, ...] = field(default=())
    destaque: bool = False


PERGUNTAS: list[Pergunta] = [
    Pergunta("vermelho", "Quais KPIs estão fora da meta?", f_vermelho, (
        "Quais KPIs estão no vermelho?", "O que está fora da meta?", "Quais indicadores estão no vermelho?",
        "Quais indicadores estão fora da meta?"), destaque=True),
    Pergunta("metas", "Como estamos contra as metas?", f_metas, (
        "Como estamos em relação às metas?", "Resumo das metas", "Quantos KPIs estão na meta?")),
    Pergunta("comparar_paises", "Como este país se compara aos demais?", f_comparar_paises, (
        "Como o país se compara aos outros?", "Comparação entre países", "Como estamos contra os outros países?"),
        destaque=True),
    Pergunta("ranking_servico", "Qual país tem o melhor e o pior nível de serviço?", f_ranking_servico, (
        "Qual país entrega melhor?", "Qual país tem o pior OTD?", "Ranking de países por nível de serviço")),
    Pergunta("vs_ano_anterior", "Como estamos contra o ano anterior?", f_vs_ano_anterior, (
        "Como estamos em relação ao ano anterior?", "Comparação com o ano passado",
        "Como estamos comparado ao ano passado?")),
    Pergunta("pioraram", "Quais KPIs mais pioraram contra o ano anterior?", f_pioraram, (
        "O que piorou em relação ao ano passado?", "Quais indicadores pioraram?", "O que mais piorou?"),
        destaque=True),
    Pergunta("otd_meta", "Por que o OTD está abaixo da meta?", f_otd_meta, (
        "Por que o OTD está baixo?", "Por que estamos abaixo da meta de OTD?",
        "Por que as entregas no prazo estão abaixo da meta?")),
    Pergunta("transportadoras_sla", "Quais transportadoras estão abaixo do SLA contratado?", f_transportadoras_sla, (
        "Quais transportadoras estão abaixo do SLA?", "Quem não cumpre o SLA?",
        "Quais transportadoras não cumprem o SLA contratado?"), destaque=True),
    Pergunta("custo", "Como está o custo logístico?", f_custo, (
        "Por que o custo logístico está alto?", "Como estão os custos?", "Como está o custo de frete?")),
    Pergunta("cliente", "Como está a satisfação do cliente?", f_cliente, (
        "Como está a nota do cliente?", "Os clientes estão satisfeitos?", "Como estão avaria e devolução?")),
    Pergunta("expedicao", "Qual CD é o gargalo de expedição?", f_expedicao, (
        "Qual o CD mais lento?", "Qual centro de distribuição é o gargalo?", "Qual CD demora mais para despachar?")),
    Pergunta("receita", "Como evoluiu a receita?", f_receita, (
        "Como está a receita?", "Qual a evolução da receita?", "Como a receita evoluiu?")),
]
POR_ID = {q.id: q for q in PERGUNTAS}


def fichas(p: dict, ctx: Contexto) -> dict[str, dict]:
    """Ficha de cada pergunta para um recorte (chamado pelo job de snapshot)."""
    out = {}
    for q in PERGUNTAS:
        try:
            out[q.id] = q.ficha(p, ctx)
        except SemDados as e:
            out[q.id] = {"sem_dados": str(e)}
    return out


# --------------------------------------------------------------------------- #
# Reconhecimento (níveis 1 e 2 da F3.3)
# --------------------------------------------------------------------------- #

def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_INDICE = {normalizar(t): q.id for q in PERGUNTAS for t in (q.texto, *q.variacoes)}


def reconhecer(texto: str) -> str | None:
    """Id da pergunta se o texto, normalizado, é igual a uma pergunta conhecida."""
    return _INDICE.get(normalizar(texto))
