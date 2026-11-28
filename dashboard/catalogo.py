"""Catálogo de perguntas prováveis e as fichas (números) que respondem cada uma.

Cada pergunta tem um id estável, um texto canônico e variações de redação em cada idioma,
e uma função que monta a FICHA a partir do scorecard do recorte (`p`) e de um contexto
(`ctx`: linhas do recorte, scorecards dos outros países no mesmo mês e visão, e o idioma).
A ficha só contém números já formatados no idioma: a IA redige o texto copiando esses
números, e `respostas.py` recusa o texto se aparecer um número que não esteja na ficha.

As chaves da ficha ficam em português (só a IA as lê); tudo que pode virar texto para o
usuário (números, nomes de KPI, status, motivos, mensagens `sem_dados`) sai no idioma.

Quando o recorte não permite responder, a ficha traz `sem_dados` com a explicação, e a
resposta sai direto dessa frase, sem IA.

As fichas são calculadas pelo job de snapshot para todos os recortes e idiomas.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable

import pandas as pd

from . import i18n
from .data import POR_ID as KPI_POR_ID
from .data import (MIN_ENTREGAS_TRANSP, _dec, _int, _pct, _pp, formatar, formatar_delta, kpi_de, mes_idx,
                   moeda)


@dataclass
class Contexto:
    cur: pd.DataFrame                  # linhas do recorte (país × janela de meses)
    paises: dict[str, dict]            # slug → scorecard do mesmo mês e visão (inclui o próprio país)
    lang: str = i18n.PADRAO


class SemDados(Exception):
    """O recorte não permite responder; a mensagem vira a resposta."""


# KPIs que podem ser comparados entre países (sem moeda; volumes absolutos não entram)
COMPARAVEIS = ["otd", "otif", "atraso_medio", "primeira_tentativa", "frete_receita", "cancelamento", "nota",
               "satisfeitos", "avaria", "devolucao", "lead_h", "despacho_24h", "aderencia_sla"]


# --------------------------------------------------------------------------- #
# Rótulos e formatação no idioma
# --------------------------------------------------------------------------- #

def _kl(k: dict, lang: str) -> str:
    return i18n.t(f"kpi.{k['id']}", lang)


def _pais(p: dict, lang: str) -> str:
    return i18n.t(f"pais.{p['pais']['id']}", lang)


def _st(k: dict, lang: str) -> str:
    return i18n.t(f"fx.st.{k['status']}", lang)


def _v(p: dict, k: dict, lang: str, x: float | None = None) -> str:
    return formatar(k["fmt"], k["valor"] if x is None else x, p["pais"]["moeda"], lang)


def _meta(p: dict, k: dict, lang: str) -> str:
    g = k.get("meta_crescimento")
    g_txt = i18n.num(g * 100, 0, lang) if g is not None else None
    if k["meta"] is None:
        return i18n.t("ui.meta_cresc_sem", lang, g=g_txt) if g_txt else i18n.t("fx.st.sem_meta", lang)
    v = _v(p, k, lang, k["meta"])
    return i18n.t("fx.cresc", lang, v=v, g=g_txt) if g_txt else v


def _linha(p: dict, k: dict, lang: str, *, grupo: str | None = None) -> dict:
    out = {"indicador": _kl(k, lang)}
    if grupo:
        out["grupo"] = grupo
    out.update({"valor": _v(p, k, lang), "meta": _meta(p, k, lang), "status": _st(k, lang),
                "variação vs ano anterior": formatar_delta(k, lang)})
    return out


def _kpis(p: dict, lang: str):
    for g in p["grupos"]:
        for k in g["kpis"]:
            yield i18n.t(f"grupo.{g['id']}", lang), k


def recorte_txt(p: dict, lang: str) -> str:
    r = p["recorte"]
    return f"{i18n.rotulo_janela([mes_idx(m) for m in r['janela']], lang)} ({i18n.t('visao.' + r['visao'], lang).lower()})"


def comparacao_txt(p: dict, lang: str) -> str | None:
    ant = p["recorte"].get("janela_ant")
    return f"vs {i18n.rotulo_janela([mes_idx(m) for m in ant], lang)}" if ant else None


def _base(p: dict, lang: str) -> dict:
    return {"País": _pais(p, lang), "Recorte": recorte_txt(p, lang),
            "Comparação": comparacao_txt(p, lang) or i18n.t("fx.sem_base", lang),
            "Moeda": p["pais"]["moeda"]["codigo"], "Idioma da resposta": i18n.IDIOMAS[lang]["resposta"]}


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
    L = ctx.lang
    vermelhos = [_linha(p, k, L, grupo=g) for g, k in _kpis(p, L) if k["status"] == "vermelho"]
    amarelos = [{"indicador": _kl(k, L), "valor": _v(p, k, L), "meta": _meta(p, k, L)}
                for g, k in _kpis(p, L) if k["status"] == "amarelo"]
    ficha = {"fatos": {**_base(p, L), "KPIs fora da meta": i18n.t("fx.de20", L, n=len(vermelhos)),
                       "KPIs em atenção": i18n.t("fx.de20", L, n=len(amarelos))},
             "fora_da_meta": vermelhos, "em_atencao": amarelos}
    if not vermelhos:
        ficha["observacao"] = i18n.t("fx.nenhum_vermelho", L)
    return ficha


def f_metas(p: dict, ctx: Contexto) -> dict:
    L = ctx.lang
    r = p["resumo"]
    grupos = []
    for g in p["grupos"]:
        cont = {s: sum(k["status"] == s for k in g["kpis"]) for s in ("verde", "amarelo", "vermelho")}
        grupos.append({"grupo": i18n.t(f"grupo.{g['id']}", L), "na meta": _int(cont["verde"], L),
                       "em atenção": _int(cont["amarelo"], L), "fora da meta": _int(cont["vermelho"], L)})
    return {"fatos": {**_base(p, L), "Na meta": i18n.t("fx.de20", L, n=r["verde"]),
                      "Em atenção": i18n.t("fx.de20", L, n=r["amarelo"]),
                      "Fora da meta": i18n.t("fx.de20", L, n=r["vermelho"])},
            "por_grupo": grupos,
            "fora_ou_perto_da_meta": [_linha(p, k, L, grupo=g) for g, k in _kpis(p, L)
                                      if k["status"] in ("vermelho", "amarelo")]}


def _ranking(ctx: Contexto, kid: str) -> list[tuple[str, dict, dict]]:
    """[(slug, payload, kpi)] do melhor para o pior no KPI."""
    itens = [(s, q, kpi_de(q, kid)) for s, q in ctx.paises.items() if kpi_de(q, kid)["valor"] is not None]
    up = KPI_POR_ID[kid].bom_quando == "up"
    return sorted(itens, key=lambda t: t[2]["valor"], reverse=up)


def f_comparar_paises(p: dict, ctx: Contexto) -> dict:
    L = ctx.lang
    if len(ctx.paises) < 2:
        raise SemDados(i18n.t("sd.sem_paises", L))
    eu = p["pais"]["id"]
    linhas = []
    for kid in COMPARAVEIS:
        rk = _ranking(ctx, kid)
        pos = next((i for i, (s, _, _) in enumerate(rk, start=1) if s == eu), None)
        if pos is None:
            continue
        _, q_m, k_m = rk[0]
        linhas.append({"indicador": _kl(k_m, L), "valor do país": _v(p, kpi_de(p, kid), L),
                       "posição": i18n.t("fx.posicao", L, a=pos, b=len(rk)), "melhor país": _pais(q_m, L),
                       "valor do melhor": _v(q_m, k_m, L)})
    metas = [{"país": _pais(q, L), "na meta": i18n.t("fx.de20", L, n=q["resumo"]["verde"]),
              "fora da meta": i18n.t("fx.de20", L, n=q["resumo"]["vermelho"])} for q in ctx.paises.values()]
    return {"fatos": {**_base(p, L), "Países comparados": _int(len(ctx.paises), L),
                      "Critério": i18n.t("fx.criterio_paises", L)},
            "indicadores": linhas, "metas_por_pais": metas}


def f_ranking_servico(p: dict, ctx: Contexto) -> dict:
    L = ctx.lang
    if len(ctx.paises) < 2:
        raise SemDados(i18n.t("sd.sem_paises", L))
    rk = _ranking(ctx, "otd")
    tabela = [{"país": _pais(q, L), "OTD": _v(q, k, L), "meta de OTD": _meta(q, k, L),
               "OTIF": _v(q, kpi_de(q, "otif"), L), "atraso médio": _v(q, kpi_de(q, "atraso_medio"), L),
               "entrega na 1ª tentativa": _v(q, kpi_de(q, "primeira_tentativa"), L)} for s, q, k in rk]
    melhor, pior = rk[0], rk[-1]
    return {"fatos": {"Recorte": recorte_txt(p, L), "Idioma da resposta": i18n.IDIOMAS[L]["resposta"],
                      "Melhor nível de serviço (OTD)": _pais(melhor[1], L), "OTD do melhor": _v(melhor[1], melhor[2], L),
                      "Pior nível de serviço (OTD)": _pais(pior[1], L), "OTD do pior": _v(pior[1], pior[2], L)},
            "paises": tabela}


def f_vs_ano_anterior(p: dict, ctx: Contexto) -> dict:
    L = ctx.lang
    if not p["recorte"].get("janela_ant"):
        raise SemDados(i18n.t("sd.sem_base", L))
    return {"fatos": _base(p, L),
            "indicadores": [{"grupo": g, "indicador": _kl(k, L), "valor": _v(p, k, L),
                             "ano anterior": _v(p, k, L, k["ano_anterior"]) if k["ano_anterior"] is not None
                             else i18n.t("ui.sem_dados", L),
                             "variação": formatar_delta(k, L),
                             "melhor quando": i18n.t("fx.sobe" if k["bom_quando"] == "up" else "fx.cai", L)}
                            for g, k in _kpis(p, L)]}


def _mudanca(k: dict) -> float | None:
    """Mudança relativa vs ano anterior, positiva quando melhora (só para ordenar)."""
    v, a = k["valor"], k["ano_anterior"]
    if v is None or a is None or abs(a) < 1e-9:
        return None
    rel = (v - a) / abs(a)
    return rel if k["bom_quando"] == "up" else -rel


def f_pioraram(p: dict, ctx: Contexto) -> dict:
    L = ctx.lang
    if not p["recorte"].get("janela_ant"):
        raise SemDados(i18n.t("sd.sem_base", L))
    itens = [(g, k, _mudanca(k)) for g, k in _kpis(p, L)]
    itens = [t for t in itens if t[2] is not None]
    piores = sorted([t for t in itens if t[2] < 0], key=lambda t: t[2])[:5]
    melhores = sorted([t for t in itens if t[2] > 0], key=lambda t: t[2], reverse=True)[:3]
    linha = lambda g, k: {"grupo": g, "indicador": _kl(k, L), "valor": _v(p, k, L),  # noqa: E731
                          "ano anterior": _v(p, k, L, k["ano_anterior"]), "variação": formatar_delta(k, L),
                          "status": _st(k, L)}
    return {"fatos": {**_base(p, L), "KPIs que pioraram": i18n.t("fx.de", L, a=sum(t[2] < 0 for t in itens), b=len(itens)),
                      "Critério": i18n.t("fx.criterio_piora", L)},
            "mais_pioraram": [linha(g, k) for g, k, _ in piores],
            "mais_melhoraram": [linha(g, k) for g, k, _ in melhores]}


def f_otd_meta(p: dict, ctx: Contexto) -> dict:
    L = ctx.lang
    k = kpi_de(p, "otd")
    if k["valor"] is None:
        raise SemDados(i18n.t("sd.sem_otd", L))
    tr = _transportadoras(ctx.cur)
    ficha = {
        "fatos": {**_base(p, L), "OTD": _v(p, k, L), "Meta de OTD": _meta(p, k, L), "Status": _st(k, L),
                  "Variação vs ano anterior": formatar_delta(k, L),
                  **{_kl(kpi_de(p, x), L): _v(p, kpi_de(p, x), L) for x in ("otif", "atraso_medio", "primeira_tentativa")},
                  "Transportadoras abaixo do SLA": i18n.t("fx.de", L, a=sum(t["gap"] < 0 for t in tr), b=len(tr))},
        "piores_transportadoras": [{"nome": t["nome"], "OTD": _pct(t["otd"], 1, L), "SLA contratado": _pct(t["sla"], 0, L),
                                    "diferença": _pp(t["gap"], L), "participação no volume": _pct(t["participacao"], 0, L)}
                                   for t in tr[:3]],
        "principais_motivos_de_atraso": [{"motivo": i18n.categoria(m["motivo"], L), "% dos atrasos": _pct(m["pct"], 0, L)}
                                         for m in _motivos(ctx.cur)[:3]],
    }
    fin = ctx.cur[ctx.cur["finalizada"]]
    regs = [(r, g["no_prazo_ok"].mean()) for r, g in fin.groupby("regiao") if len(g) >= 30]
    if len(regs) >= 2:
        r, v = min(regs, key=lambda t: t[1])
        ficha["pior_regiao"] = {"região": r, "OTD": _pct(v, 1, L)}
    if k["status"] == "verde":
        ficha["observacao"] = i18n.t("fx.otd_na_meta", L)
    return ficha


def f_transportadoras_sla(p: dict, ctx: Contexto) -> dict:
    L = ctx.lang
    tr = _transportadoras(ctx.cur)
    if len(tr) < 2:
        raise SemDados(i18n.t("sd.poucas_transp", L))
    abaixo = [t for t in tr if t["gap"] < 0]
    linha = lambda t: {"nome": t["nome"], "modal": i18n.categoria(t["modal"], L), "OTD": _pct(t["otd"], 1, L),  # noqa: E731
                       "SLA contratado": _pct(t["sla"], 0, L), "diferença": _pp(t["gap"], L),
                       "entregas": _int(t["entregas"], L)}
    return {"fatos": {**_base(p, L), "Abaixo do SLA": i18n.t("fx.de_transp", L, a=len(abaixo), b=len(tr)),
                      "Volume com transportadoras abaixo do SLA": _pct(sum(t["participacao"] for t in abaixo), 0, L),
                      "Aderência ao SLA do país": _v(p, kpi_de(p, "aderencia_sla"), L)},
            "abaixo_do_sla": [linha(t) for t in abaixo],
            "dentro_do_sla": [linha(t) for t in tr if t["gap"] >= 0]}


def f_custo(p: dict, ctx: Contexto) -> dict:
    L = ctx.lang
    g = next(g for g in p["grupos"] if g["id"] == "custo")
    ent = ctx.cur[ctx.cur["tem_entrega"]]
    if ent.empty:
        raise SemDados(i18n.t("sd.sem_entregas", L))
    tot = ent["custo_frete"].sum()
    modais = [{"modal": i18n.categoria(m, L), "% das entregas": _pct(len(x) / len(ent), 0, L),
               "% do frete": _pct(x["custo_frete"].sum() / tot, 0, L),
               "custo médio por entrega": moeda(x["custo_frete"].mean(), p["pais"]["moeda"], L)}
              for m, x in ent.groupby("modal")]
    return {"fatos": _base(p, L), "indicadores_de_custo": [_linha(p, k, L) for k in g["kpis"]],
            "frete_por_modal": sorted(modais, key=lambda r: r["modal"])}


def f_cliente(p: dict, ctx: Contexto) -> dict:
    L = ctx.lang
    g = next(g for g in p["grupos"] if g["id"] == "cliente")
    ent = ctx.cur[(ctx.cur["status_entrega"] == "Entregue") & ctx.cur["nota_cliente"].notna()]
    faixas = [("fx.no_prazo", 0, 0), ("fx.1dia", 1, 1), ("fx.2dias", 2, 2), ("fx.3dias", 3, 999)]
    npa = []
    for chave, lo, hi in faixas:
        x = ent[(ent["dias_atraso"] >= lo) & (ent["dias_atraso"] <= hi)]
        if len(x) >= 10:
            npa.append({"atraso": i18n.t(chave, L), "nota média": _dec(x["nota_cliente"].mean(), 2, L),
                        "avaliações": _int(len(x), L)})
    return {"fatos": {**_base(p, L), "Escala da nota": i18n.t("fx.escala_nota", L)},
            "indicadores_do_cliente": [_linha(p, k, L) for k in g["kpis"]],
            "nota_por_dias_de_atraso": npa}


def f_expedicao(p: dict, ctx: Contexto) -> dict:
    L = ctx.lang
    ent = ctx.cur[ctx.cur["tem_entrega"]]
    cds = [(cd, x) for cd, x in ent.groupby("cd") if len(x) >= 30]
    if len(cds) < 2:
        raise SemDados(i18n.t("sd.poucos_cds", L))
    linhas = sorted(({"cd": cd, "tempo médio pedido→despacho": f"{_dec(x['lead_h'].mean(), 1, L)} h",
                      "despacho em até 24 h": _pct((x["lead_h"] <= 24).mean(), 1, L),
                      "pedidos despachados": _int(len(x), L), "_h": x["lead_h"].mean()} for cd, x in cds),
                    key=lambda r: r["_h"], reverse=True)
    for r in linhas:
        r.pop("_h")
    k = kpi_de(p, "lead_h")
    return {"fatos": {**_base(p, L), "Tempo de expedição do país": _v(p, k, L), "Meta": _meta(p, k, L),
                      "Despacho em até 24 h do país": _v(p, kpi_de(p, "despacho_24h"), L),
                      "CD mais lento": linhas[0]["cd"], "CD mais rápido": linhas[-1]["cd"]},
            "cds": linhas}


def f_receita(p: dict, ctx: Contexto) -> dict:
    L = ctx.lang
    k = kpi_de(p, "receita")
    if k["valor"] is None:
        raise SemDados(i18n.t("sd.sem_pedidos", L))
    spark = [s for s in k["spark"] if s["v"] is not None]
    rot = lambda s: i18n.mes_label(mes_idx(s["m"]), L)  # noqa: E731
    ficha = {"fatos": {**_base(p, L), **{_kl(kpi_de(p, x), L): _v(p, kpi_de(p, x), L) for x in ("receita", "pedidos", "ticket")},
                       "Meta de receita": _meta(p, k, L), "Status da receita": _st(k, L),
                       "Variação da receita vs ano anterior": formatar_delta(k, L),
                       "Variação de pedidos vs ano anterior": formatar_delta(kpi_de(p, "pedidos"), L),
                       "Variação do ticket médio vs ano anterior": formatar_delta(kpi_de(p, "ticket"), L)},
             "receita_mensal": [{"mês": rot(s), "receita": formatar("moeda_compacto", s["v"], p["pais"]["moeda"], L)}
                                for s in spark]}
    if spark:
        ficha["fatos"]["Melhor mês da série"] = rot(max(spark, key=lambda s: s["v"]))
        ficha["fatos"]["Pior mês da série"] = rot(min(spark, key=lambda s: s["v"]))
    return ficha


# --------------------------------------------------------------------------- #
# Catálogo
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Pergunta:
    id: str
    textos: dict[str, str]                       # idioma → texto canônico
    ficha: Callable[[dict, Contexto], dict]
    variacoes: dict[str, tuple[str, ...]] = field(default_factory=dict)
    destaque: bool = False

    def texto(self, lang: str = i18n.PADRAO) -> str:
        return self.textos.get(lang) or self.textos[i18n.PADRAO]


def _q(id_, pt, en, es, ficha, var_pt=(), var_en=(), var_es=(), destaque=False) -> Pergunta:
    return Pergunta(id_, {"pt": pt, "en": en, "es": es}, ficha, {"pt": var_pt, "en": var_en, "es": var_es}, destaque)


PERGUNTAS: list[Pergunta] = [
    _q("vermelho", "Quais KPIs estão fora da meta?", "Which KPIs are off target?", "¿Qué KPI están fuera de meta?",
       f_vermelho,
       ("Quais KPIs estão no vermelho?", "O que está fora da meta?", "Quais indicadores estão no vermelho?",
        "Quais indicadores estão fora da meta?"),
       ("Which KPIs are red?", "What is off target?", "Which indicators are off target?"),
       ("¿Qué KPI están en rojo?", "¿Qué está fuera de meta?", "¿Qué indicadores están fuera de meta?"), destaque=True),
    _q("metas", "Como estamos contra as metas?", "How are we doing against targets?", "¿Cómo vamos contra las metas?",
       f_metas,
       ("Como estamos em relação às metas?", "Resumo das metas", "Quantos KPIs estão na meta?"),
       ("Target summary", "How many KPIs are on target?"),
       ("Resumen de metas", "¿Cuántos KPI están en meta?")),
    _q("comparar_paises", "Como este país se compara aos demais?", "How does this country compare with the others?",
       "¿Cómo se compara este país con los demás?", f_comparar_paises,
       ("Como o país se compara aos outros?", "Comparação entre países", "Como estamos contra os outros países?"),
       ("Country comparison", "How do we compare with other countries?"),
       ("Comparación entre países", "¿Cómo estamos contra los otros países?"), destaque=True),
    _q("ranking_servico", "Qual país tem o melhor e o pior nível de serviço?",
       "Which country has the best and worst service level?", "¿Qué país tiene el mejor y el peor nivel de servicio?",
       f_ranking_servico,
       ("Qual país entrega melhor?", "Qual país tem o pior OTD?", "Ranking de países por nível de serviço"),
       ("Which country delivers best?", "Which country has the worst OTD?"),
       ("¿Qué país entrega mejor?", "¿Qué país tiene el peor OTD?")),
    _q("vs_ano_anterior", "Como estamos contra o ano anterior?", "How are we doing versus last year?",
       "¿Cómo vamos contra el año anterior?", f_vs_ano_anterior,
       ("Como estamos em relação ao ano anterior?", "Comparação com o ano passado", "Como estamos comparado ao ano passado?"),
       ("How do we compare with last year?", "Year-over-year comparison"),
       ("¿Cómo estamos respecto al año pasado?", "Comparación con el año pasado")),
    _q("pioraram", "Quais KPIs mais pioraram contra o ano anterior?", "Which KPIs worsened the most versus last year?",
       "¿Qué KPI empeoraron más contra el año anterior?", f_pioraram,
       ("O que piorou em relação ao ano passado?", "Quais indicadores pioraram?", "O que mais piorou?"),
       ("What got worse versus last year?", "Which indicators got worse?"),
       ("¿Qué empeoró respecto al año pasado?", "¿Qué indicadores empeoraron?"), destaque=True),
    _q("otd_meta", "Por que o OTD está abaixo da meta?", "Why is OTD below target?", "¿Por qué el OTD está por debajo de la meta?",
       f_otd_meta,
       ("Por que o OTD está baixo?", "Por que estamos abaixo da meta de OTD?",
        "Por que as entregas no prazo estão abaixo da meta?"),
       ("Why is OTD low?", "Why is on-time delivery below target?"),
       ("¿Por qué el OTD está bajo?", "¿Por qué las entregas a tiempo están por debajo de la meta?")),
    _q("transportadoras_sla", "Quais transportadoras estão abaixo do SLA contratado?",
       "Which carriers are below their contracted SLA?", "¿Qué transportistas están por debajo del SLA contratado?",
       f_transportadoras_sla,
       ("Quais transportadoras estão abaixo do SLA?", "Quem não cumpre o SLA?",
        "Quais transportadoras não cumprem o SLA contratado?"),
       ("Which carriers are below SLA?", "Who is missing the SLA?"),
       ("¿Qué transportistas están bajo el SLA?", "¿Quién no cumple el SLA?"), destaque=True),
    _q("custo", "Como está o custo logístico?", "How is logistics cost doing?", "¿Cómo está el costo logístico?", f_custo,
       ("Por que o custo logístico está alto?", "Como estão os custos?", "Como está o custo de frete?"),
       ("Why is logistics cost high?", "How are costs doing?"),
       ("¿Por qué el costo logístico está alto?", "¿Cómo están los costos?")),
    _q("cliente", "Como está a satisfação do cliente?", "How is customer satisfaction?", "¿Cómo está la satisfacción del cliente?",
       f_cliente,
       ("Como está a nota do cliente?", "Os clientes estão satisfeitos?", "Como estão avaria e devolução?"),
       ("How are customer ratings?", "Are customers satisfied?"),
       ("¿Cómo está la nota del cliente?", "¿Los clientes están satisfechos?")),
    _q("expedicao", "Qual CD é o gargalo de expedição?", "Which DC is the dispatch bottleneck?",
       "¿Qué CD es el cuello de botella del despacho?", f_expedicao,
       ("Qual o CD mais lento?", "Qual centro de distribuição é o gargalo?", "Qual CD demora mais para despachar?"),
       ("Which DC is the slowest?", "Which distribution center is the bottleneck?"),
       ("¿Cuál es el CD más lento?", "¿Qué centro de distribución es el cuello de botella?")),
    _q("receita", "Como evoluiu a receita?", "How has revenue evolved?", "¿Cómo evolucionaron los ingresos?", f_receita,
       ("Como está a receita?", "Qual a evolução da receita?", "Como a receita evoluiu?"),
       ("How is revenue doing?", "Revenue trend"),
       ("¿Cómo están los ingresos?", "Evolución de los ingresos")),
]
POR_ID = {q.id: q for q in PERGUNTAS}


def fichas(p: dict, ctx: Contexto) -> dict[str, dict]:
    """Ficha de cada pergunta para um recorte, no idioma do contexto (chamado pelo job de snapshot)."""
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


_INDICE = {normalizar(t): q.id for q in PERGUNTAS
           for lang in i18n.IDIOMAS for t in (q.texto(lang), *q.variacoes.get(lang, ()))}


def reconhecer(texto: str) -> str | None:
    """Id da pergunta se o texto, normalizado, é igual a uma pergunta conhecida (em qualquer idioma)."""
    return _INDICE.get(normalizar(texto))
