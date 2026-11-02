"""Catálogo de perguntas prováveis e as fichas (números) que respondem cada uma.

Cada pergunta tem um id estável, um texto canônico, variações de redação e uma
função que monta a FICHA a partir do payload do painel (`p`) e das linhas do
recorte (`cur`). A ficha só contém números já formatados em pt-BR: a IA redige o
texto copiando esses números, e `respostas.py` recusa o texto se aparecer um
número que não esteja na ficha.

Quando o recorte não permite responder (ex.: filtro de uma região só e a pergunta
compara regiões), a ficha traz `sem_dados` com a explicação, e a resposta sai
direto dessa frase, sem IA.

As fichas são calculadas pelo job de snapshot para todos os recortes.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable

import pandas as pd

from .data import (META_OTD, _brl, _dec, _int, _motivos, _num, _pct, _pp)

# --------------------------------------------------------------------------- #
# Formatação
# --------------------------------------------------------------------------- #


def _var(x: float) -> str:
    """Variação relativa: +15,0% / −2,1%."""
    return f"{x * 100:+.1f}%".replace(".", ",").replace("-", "−")


def _brl_compacto(x: float) -> str:
    for lim, suf in ((1e9, "bi"), (1e6, "mi"), (1e3, "mil")):
        if abs(x) >= lim:
            return f"R$ {_dec(x / lim)} {suf}"
    return _brl(x)


def _h(x: float) -> str:
    return f"{_dec(x)} h"


FORMATOS = {"pct": _pct, "brl": _brl, "brl_compacto": _brl_compacto, "int": _int, "nota": lambda x: _dec(x, 2)}


def _kpi(p: dict, kid: str) -> dict:
    return p["hero"] if kid == "otd" else next(k for k in p["kpis"] if k["id"] == kid)


def _valor(k: dict) -> str:
    return FORMATOS[k["fmt"]](k["valor"]) if k["valor"] is not None else "sem dados"


def _delta(k: dict) -> str:
    if k["delta"] is None:
        return "sem base comparável"
    return _pp(k["delta"]) if k["delta_tipo"] == "pp" else _var(k["delta"])


class SemDados(Exception):
    """O recorte não permite responder; a mensagem vira a resposta."""


# --------------------------------------------------------------------------- #
# Cálculos auxiliares que o payload do painel não traz
# --------------------------------------------------------------------------- #

def _pico(cur: pd.DataFrame) -> dict | None:
    fin = cur[cur["finalizada"]]
    pico, resto = fin[fin["pico"]], fin[~fin["pico"]]
    if len(pico) < 100 or len(resto) < 100:
        return None
    ent = cur[cur["tem_entrega"]]
    c_p, c_r = ent[ent["pico"]]["custo_frete"].mean(), ent[~ent["pico"]]["custo_frete"].mean()
    return {"otd_pico": pico["no_prazo_ok"].mean(), "otd_resto": resto["no_prazo_ok"].mean(),
            "custo_pico": c_p, "custo_resto": c_r, "share": len(pico) / len(fin), "entregas_pico": len(pico)}


def _transportadoras_ok(p: dict, minimo: int = 2) -> list[dict]:
    tr = [t for t in p["transportadoras"] if t["otd"] is not None]
    if len(tr) < minimo:
        raise SemDados("Há poucas entregas neste recorte para comparar transportadoras. "
                       "Amplie o período ou remova filtros.")
    return tr


# --------------------------------------------------------------------------- #
# Fichas
# --------------------------------------------------------------------------- #

def f_otd_meta(p: dict, cur: pd.DataFrame) -> dict:
    h = p["hero"]
    if h["valor"] is None:
        raise SemDados("Não há entregas finalizadas neste recorte para calcular o OTD.")
    tr = [t for t in p["transportadoras"] if t["otd"] is not None]
    ficha = {
        "fatos": {
            "OTD do recorte": _pct(h["valor"]), "Meta corporativa": _pct(META_OTD, 0),
            "Distância da meta": _pp(h["valor"] - META_OTD), "Variação vs ano anterior": _delta(h),
            "Transportadoras abaixo do SLA": f"{sum(t['gap'] < 0 for t in tr)} de {len(tr)}",
        },
        "piores_transportadoras": [
            {"nome": t["nome"], "OTD": _pct(t["otd"]), "SLA contratado": _pct(t["sla"], 0),
             "diferença": _pp(t["gap"]), "participação no volume": _pct(t["participacao"], 0)} for t in tr[:3]],
        "principais_motivos_de_atraso": [
            {"motivo": m["motivo"], "% dos atrasos": _pct(m["pct"], 0)} for m in p["motivos"][:3]],
    }
    pk = _pico(cur)
    if pk:
        ficha["alta_temporada"] = {"OTD de 20/nov a 22/dez": _pct(pk["otd_pico"]),
                                   "OTD no restante": _pct(pk["otd_resto"])}
    if len(p["regioes"]) >= 2:
        r = p["regioes"][-1]
        ficha["pior_regiao"] = {"região": r["regiao"], "OTD": _pct(r["otd"])}
    if h["valor"] >= META_OTD:
        ficha["observacao"] = "O OTD deste recorte está na meta ou acima dela."
    return ficha


def f_transportadora_atrasa(p: dict, cur: pd.DataFrame) -> dict:
    tr = sorted(_transportadoras_ok(p), key=lambda t: t["otd"])
    pior = tr[0]
    return {
        "fatos": {"Transportadora com menor OTD": pior["nome"], "OTD dela": _pct(pior["otd"]),
                  "Entregas fora do prazo": _pct(1 - pior["otd"]), "SLA contratado": _pct(pior["sla"], 0),
                  "Participação no volume": _pct(pior["participacao"], 0),
                  "OTD médio do recorte": _pct(p["hero"]["valor"])},
        "ranking_menor_otd": [
            {"nome": t["nome"], "modal": t["modal"], "OTD": _pct(t["otd"]), "SLA": _pct(t["sla"], 0),
             "entregas": _int(t["entregas"])} for t in tr[:5]],
    }


def f_abaixo_sla(p: dict, cur: pd.DataFrame) -> dict:
    tr = _transportadoras_ok(p)
    abaixo = [t for t in tr if t["gap"] < 0]
    vol = sum(t["entregas"] for t in abaixo) / max(1, sum(t["entregas"] for t in tr))
    return {
        "fatos": {"Abaixo do SLA": f"{len(abaixo)} de {len(tr)} transportadoras",
                  "Volume com transportadoras abaixo do SLA": _pct(vol, 0)},
        "abaixo_do_sla": [
            {"nome": t["nome"], "OTD": _pct(t["otd"]), "SLA contratado": _pct(t["sla"], 0),
             "diferença": _pp(t["gap"]), "entregas": _int(t["entregas"])} for t in abaixo],
        "dentro_do_sla": [t["nome"] for t in tr if t["gap"] >= 0],
    }


def f_pico(p: dict, cur: pd.DataFrame) -> dict:
    pk = _pico(cur)
    if not pk:
        raise SemDados("Este recorte não inclui a alta temporada (20/nov a 22/dez) com volume suficiente. "
                       "Escolha 'Últimos 12 meses' ou 'Todo o histórico'.")
    return {"fatos": {
        "OTD de 20/nov a 22/dez": _pct(pk["otd_pico"]), "OTD no restante do período": _pct(pk["otd_resto"]),
        "Queda de OTD no pico": _pp(pk["otd_pico"] - pk["otd_resto"]),
        "Custo médio por entrega no pico": _brl(pk["custo_pico"]),
        "Custo médio por entrega fora do pico": _brl(pk["custo_resto"]),
        "Variação do custo no pico": _var(pk["custo_pico"] / pk["custo_resto"] - 1),
        "Participação do pico nas entregas finalizadas": _pct(pk["share"], 0),
        "Entregas finalizadas no pico": _int(pk["entregas_pico"]),
    }}


def f_pior_regiao(p: dict, cur: pd.DataFrame) -> dict:
    regs = p["regioes"]
    if len(regs) < 2:
        raise SemDados("Com um filtro de região ativo não há comparação entre regiões. "
                       "Selecione 'Todas' em Região.")
    pior, melhor = regs[-1], regs[0]
    media = p["hero"]["valor"]
    return {
        "fatos": {"Pior região": pior["regiao"], "OTD da pior região": _pct(pior["otd"]),
                  "OTD médio do recorte": _pct(media), "Diferença para a média": _pp(pior["otd"] - media),
                  "Melhor região": melhor["regiao"], "OTD da melhor região": _pct(melhor["otd"])},
        "regioes": [{"região": r["regiao"], "OTD": _pct(r["otd"]), "entregas": _int(r["entregas"]),
                     "custo médio por entrega": _brl(r["custo_entrega"]),
                     "nota média": _dec(r["nota"], 2) if r["nota"] is not None else "sem dados"} for r in regs],
    }


def f_nota_atraso(p: dict, cur: pd.DataFrame) -> dict:
    npa = p["nota_por_atraso"]
    if len(npa) < 2 or npa[0]["faixa"] != "No prazo":
        raise SemDados("Não há avaliações suficientes neste recorte para comparar a nota por atraso.")
    base = npa[0]["nota"]
    return {
        "fatos": {"Nota de entregas no prazo": _dec(base, 2), "Nota média do recorte": _valor(_kpi(p, "nota")),
                  "Escala": "1 a 5"},
        "nota_por_dias_de_atraso": [
            {"faixa": r["faixa"], "nota": _dec(r["nota"], 2), "queda vs no prazo": _dec(base - r["nota"], 2),
             "respostas": _int(r["respostas"])} for r in npa],
    }


CONTROLAVEIS = {"Falha operacional da transportadora", "Falta de veículo / capacidade", "Atraso na expedição do CD"}


def f_motivos(p: dict, cur: pd.DataFrame) -> dict:
    mot = p["motivos"]
    if not mot:
        raise SemDados("Não há entregas atrasadas com motivo registrado neste recorte.")
    pct_c = sum(m["pct"] for m in mot if m["motivo"] in CONTROLAVEIS)
    return {
        "fatos": {"Atrasos com motivo registrado": _int(sum(m["qtd"] for m in mot)),
                  "Atrasos com causa controlável": _pct(pct_c, 0),
                  "Causas controláveis": "falha da transportadora, falta de veículo e atraso de expedição no CD"},
        "motivos": [{"motivo": m["motivo"], "ocorrências": _int(m["qtd"]), "% dos atrasos": _pct(m["pct"], 0)}
                    for m in mot],
    }


def f_cd_gargalo(p: dict, cur: pd.DataFrame) -> dict:
    cds = [c for c in p["cds"] if c["pedidos"] >= 50 and c["lead_h"] is not None]
    if len(cds) < 2:
        raise SemDados("Há poucos pedidos neste recorte para comparar os CDs.")
    lento, rapido = cds[0], cds[-1]
    return {
        "fatos": {"CD mais lento": lento["cd"], "Tempo médio pedido→despacho no mais lento": _h(lento["lead_h"]),
                  "CD mais rápido": rapido["cd"], "Tempo médio no mais rápido": _h(rapido["lead_h"]),
                  "Diferença": _h(lento["lead_h"] - rapido["lead_h"])},
        "cds": [{"cd": c["cd"], "tempo médio": _h(c["lead_h"]), "pedidos": _int(c["pedidos"]),
                 "OTD": _pct(c["otd"]) if c["otd"] is not None else "sem dados"} for c in cds],
    }


def f_frete_segmento(p: dict, cur: pd.DataFrame) -> dict:
    segs = [s for s in p["segmentos"] if s["frete_receita"] is not None and s["pedidos"] >= 30]
    if len(segs) < 2:
        raise SemDados("Com um filtro de segmento ativo não há comparação entre segmentos. "
                       "Selecione 'Todos' em Segmento.")
    segs = sorted(segs, key=lambda s: s["frete_receita"], reverse=True)
    return {
        "fatos": {"Segmento com maior peso do frete": segs[0]["segmento"],
                  "Frete sobre receita nele": _pct(segs[0]["frete_receita"]),
                  "Frete sobre receita da operação": _valor(_kpi(p, "frete_receita"))},
        "segmentos": [{"segmento": s["segmento"], "frete sobre receita": _pct(s["frete_receita"]),
                       "ticket médio": _brl(s["ticket"]), "receita": _brl_compacto(s["receita"]),
                       "pedidos": _int(s["pedidos"])} for s in segs],
    }


def f_clientes_atraso(p: dict, cur: pd.DataFrame) -> dict:
    fin = cur[cur["finalizada"]]
    if fin.empty:
        raise SemDados("Não há entregas finalizadas neste recorte.")
    g = (fin.groupby(["cliente", "segmento", "regiao"])
            .agg(entregas=("pedido_id", "size"), atrasadas=("atrasada", "sum"),
                 dias=("dias_atraso", lambda s: s[s > 0].mean()), nota=("nota_cliente", "mean"))
            .reset_index())
    g = g[g["entregas"] >= 15]
    if g.empty or g["atrasadas"].sum() == 0:
        raise SemDados("Nenhum cliente tem volume suficiente de entregas atrasadas neste recorte.")
    top = g.sort_values(["atrasadas", "entregas"], ascending=[False, True]).head(5)
    tot = int(fin["atrasada"].sum())
    return {
        "fatos": {"Entregas atrasadas no recorte": _int(tot),
                  "Participação dos 5 clientes nos atrasos": _pct(top["atrasadas"].sum() / tot if tot else 0, 0),
                  "Critério": "clientes com 15 ou mais entregas finalizadas, ordenados por número de atrasos"},
        "clientes": [
            {"cliente": r.cliente, "segmento": r.segmento, "região": r.regiao,
             "entregas atrasadas": _int(r.atrasadas), "entregas finalizadas": _int(r.entregas),
             "% atrasadas": _pct(r.atrasadas / r.entregas),
             "atraso médio": f"{_dec(r.dias)} dias" if _num(r.dias) is not None else "sem dados",
             "nota média": _dec(r.nota, 2) if _num(r.nota) is not None else "sem dados"}
            for r in top.itertuples()],
    }


def f_receita(p: dict, cur: pd.DataFrame) -> dict:
    k = _kpi(p, "receita")
    if k["valor"] is None:
        raise SemDados("Não há pedidos neste recorte.")
    meses = [m for m in p["serie_mensal"] if m["receita"] is not None]
    jan = [m for m in meses if m["na_janela"]] or meses
    melhor, pior = max(jan, key=lambda m: m["receita"]), min(jan, key=lambda m: m["receita"])
    return {
        "fatos": {"Receita do recorte": _valor(k), "Variação vs ano anterior": _delta(k),
                  "Comparação": p["periodo"]["comparacao"] or "sem base comparável",
                  "Pedidos": _valor(_kpi(p, "pedidos")), "Variação de pedidos": _delta(_kpi(p, "pedidos")),
                  "Ticket médio": _brl(_kpi(p, "receita")["valor"] / _kpi(p, "pedidos")["valor"]),
                  "Melhor mês": f"{melhor['mes']} ({_brl_compacto(melhor['receita'])})",
                  "Pior mês": f"{pior['mes']} ({_brl_compacto(pior['receita'])})"},
        "receita_mensal": [{"mês": m["mes"], "receita": _brl_compacto(m["receita"])} for m in meses],
    }


def f_avaria(p: dict, cur: pd.DataFrame) -> dict:
    k = _kpi(p, "avaria")
    tr = sorted(_transportadoras_ok(p), key=lambda t: t["avaria"] or 0, reverse=True)
    devol = next((m for m in _motivos(cur) if m["motivo"] == "Avaria na carga"), None)
    return {
        "fatos": {"Taxa de avaria": _valor(k), "Variação vs ano anterior": _delta(k),
                  "Transportadora com mais avaria": tr[0]["nome"], "Avaria da que mais causa": _pct(tr[0]["avaria"]),
                  "Transportadora com menos avaria": tr[-1]["nome"], "Avaria da que menos causa": _pct(tr[-1]["avaria"]),
                  **({"Atrasos/devoluções com motivo 'Avaria na carga'": _int(devol["qtd"])} if devol else {})},
        "avaria_por_transportadora": [{"nome": t["nome"], "avaria": _pct(t["avaria"]),
                                       "entregas": _int(t["entregas"])} for t in tr],
    }


def f_mover_volume(p: dict, cur: pd.DataFrame) -> dict:
    tr = _transportadoras_ok(p)
    pior = min(tr, key=lambda t: t["gap"])
    melhor = max(tr, key=lambda t: t["otd"])
    if pior["nome"] == melhor["nome"]:
        raise SemDados("Neste recorte a transportadora de pior desempenho também é a de melhor OTD.")
    fin = cur[cur["finalizada"]]
    fin_pior = int((fin["transportadora"] == pior["nome"]).sum())
    ganho = melhor["otd"] - pior["otd"]
    dif_custo = (melhor["custo_medio"] or 0) - (pior["custo_medio"] or 0)
    no_prazo, total = fin["no_prazo_ok"].sum(), len(fin)

    def cenario(frac: float) -> dict:
        evitados = fin_pior * frac * ganho
        return {"atrasos evitados": _int(evitados),
                "custo adicional de frete": _brl(pior["entregas"] * frac * dif_custo),
                "OTD geral estimado": _pct((no_prazo + evitados) / total)}

    return {
        "fatos": {"Origem (maior distância do SLA)": pior["nome"], "OTD da origem": _pct(pior["otd"]),
                  "Custo médio da origem": _brl(pior["custo_medio"]), "Entregas da origem": _int(pior["entregas"]),
                  "Destino (maior OTD)": melhor["nome"], "OTD do destino": _pct(melhor["otd"]),
                  "Custo médio do destino": _brl(melhor["custo_medio"]),
                  "Ganho de OTD por entrega movida": _pp(ganho), "OTD geral atual": _pct(p["hero"]["valor"])},
        "cenario_mover_50%": cenario(0.5),
        "cenario_mover_100%": cenario(1.0),
        "premissas": ("Simulação simples: a transportadora de destino mantém o OTD e o custo médio atuais com o "
                      "volume extra. O custo médio real muda com rota, peso e modal, e a capacidade não foi verificada."),
    }


def f_vs_ano_anterior(p: dict, cur: pd.DataFrame) -> dict:
    ks = [p["hero"], *p["kpis"]]
    if all(k["delta"] is None for k in ks):
        raise SemDados("Não há base do ano anterior para este recorte.")
    return {
        "fatos": {"Comparação": p["periodo"]["comparacao"]},
        "indicadores": [{"indicador": k["label"], "valor": _valor(k), "variação": _delta(k),
                         "melhor quando": "sobe" if k["bom_quando"] == "up" else "cai"} for k in ks],
    }


def f_custo_beneficio(p: dict, cur: pd.DataFrame) -> dict:
    tr = [t for t in _transportadoras_ok(p) if t["otd"] and t["custo_medio"]]
    tr = sorted(tr, key=lambda t: t["custo_medio"] / t["otd"])
    linha = lambda t: {"nome": t["nome"], "modal": t["modal"], "OTD": _pct(t["otd"]),  # noqa: E731
                       "custo médio": _brl(t["custo_medio"]),
                       "custo por entrega no prazo": _brl(t["custo_medio"] / t["otd"]),
                       "avaria": _pct(t["avaria"]), "nota": _dec(t["nota"], 2) if t["nota"] else "sem dados"}
    return {
        "fatos": {"Critério": "custo por entrega no prazo = custo médio por entrega ÷ OTD (menor é melhor)",
                  "Melhor custo-benefício": tr[0]["nome"], "Pior custo-benefício": tr[-1]["nome"]},
        "ranking": [linha(t) for t in tr],
    }


# --------------------------------------------------------------------------- #
# Catálogo
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Pergunta:
    id: str
    texto: str
    ficha: Callable[[dict, pd.DataFrame], dict]
    variacoes: tuple[str, ...] = field(default=())
    destaque: bool = False


PERGUNTAS: list[Pergunta] = [
    Pergunta("otd_meta", "Por que o OTD está abaixo da meta?", f_otd_meta, (
        "Por que o OTD está abaixo da meta de 95%?", "Por que estamos abaixo da meta de OTD?",
        "Por que o OTD está baixo?", "Por que as entregas no prazo estão abaixo da meta?"), destaque=True),
    Pergunta("transportadora_atrasa", "Qual transportadora mais atrasa?", f_transportadora_atrasa, (
        "Qual a transportadora que mais atrasa?", "Qual transportadora tem o pior OTD?",
        "Qual a pior transportadora?", "Quem mais atrasa?")),
    Pergunta("abaixo_sla", "Quais transportadoras estão abaixo do SLA contratado?", f_abaixo_sla, (
        "Quais transportadoras estão abaixo do SLA?", "Quem não cumpre o SLA?",
        "Quais transportadoras não cumprem o SLA contratado?"), destaque=True),
    Pergunta("pico", "Quanto o pico de Black Friday e Natal afeta prazo e custo?", f_pico, (
        "Quanto a Black Friday afeta o prazo e o custo?", "Como a alta temporada afeta a operação?",
        "Qual o impacto da Black Friday e do Natal?")),
    Pergunta("pior_regiao", "Qual região tem o pior nível de serviço?", f_pior_regiao, (
        "Qual a pior região?", "Qual região tem o pior OTD?", "Qual região mais atrasa?")),
    Pergunta("nota_atraso", "Quanto o atraso derruba a nota do cliente?", f_nota_atraso, (
        "Como o atraso afeta a nota do cliente?", "Quanto cada dia de atraso reduz a nota?",
        "O atraso afeta a satisfação do cliente?")),
    Pergunta("motivos", "Quais são os principais motivos de atraso?", f_motivos, (
        "Quais os principais motivos de atraso?", "Por que as entregas atrasam?", "Quais as causas dos atrasos?")),
    Pergunta("cd_gargalo", "Qual CD é o gargalo de expedição?", f_cd_gargalo, (
        "Qual o CD mais lento?", "Qual centro de distribuição é o gargalo?", "Qual CD demora mais para despachar?")),
    Pergunta("frete_segmento", "Em qual segmento o frete pesa mais na receita?", f_frete_segmento, (
        "Qual segmento tem o maior frete sobre receita?", "Onde o frete pesa mais?")),
    Pergunta("clientes_atraso", "Quais clientes mais sofrem com atraso?", f_clientes_atraso, (
        "Quais clientes têm mais atrasos?", "Quais clientes mais sofrem com atrasos?",
        "Quais clientes são mais afetados por atraso?"), destaque=True),
    Pergunta("receita", "Como evoluiu a receita?", f_receita, (
        "Como está a receita?", "Qual a evolução da receita?", "Como a receita evoluiu?")),
    Pergunta("avaria", "Qual a taxa de avaria e quem causa mais?", f_avaria, (
        "Qual a taxa de avaria?", "Qual transportadora causa mais avaria?", "Quem causa mais avarias?")),
    Pergunta("mover_volume", "Quanto custaria mover volume da pior para a melhor transportadora?", f_mover_volume, (
        "Quanto custa mover volume da pior para a melhor transportadora?",
        "E se movermos o volume da pior transportadora para a melhor?"), destaque=True),
    Pergunta("vs_ano_anterior", "Como estamos contra o ano anterior?", f_vs_ano_anterior, (
        "Como estamos em relação ao ano anterior?", "Comparação com o ano passado",
        "Como estamos comparado ao ano passado?")),
    Pergunta("custo_beneficio", "Qual transportadora tem o melhor custo-benefício?", f_custo_beneficio, (
        "Qual a transportadora com melhor custo-benefício?", "Qual transportadora vale mais a pena?")),
]
POR_ID = {q.id: q for q in PERGUNTAS}


def fichas(p: dict, cur: pd.DataFrame) -> dict[str, dict]:
    """Ficha de cada pergunta para um recorte (chamado pelo job de snapshot)."""
    out = {}
    for q in PERGUNTAS:
        try:
            out[q.id] = q.ficha(p, cur)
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
