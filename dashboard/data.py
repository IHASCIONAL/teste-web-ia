"""Camada de dados do scorecard: carrega a base de logística do Supabase e calcula os
20 KPIs (5 grupos × 4) de um recorte país × mês × visão (mês ou acumulado no ano).

Este módulo só calcula. Quem chama é o job `jobs/gerar_snapshot.py`, que lê o banco
uma vez, monta a tabela-fato (pedido + entrega + dimensões) e pré-calcula o payload
de todos os recortes. O app web lê esses resultados prontos (ver `snapshot.py`).

Regras:
- Só meses fechados entram: o mês corrente, incompleto, fica fora.
- Comparação é ano contra ano (mesmo mês, ou o mesmo acumulado, do ano anterior).
- Valores monetários estão na moeda local do país; nunca se somam países.
- Metas vêm de `metas.py`: valor absoluto ou crescimento sobre o ano anterior.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass

import pandas as pd
import psycopg

from . import i18n
from . import metas as metas_mod

FACT_SQL = """
select
    p.id                        as pedido_id,
    p.data_pedido,
    p.canal,
    p.prioridade,
    p.valor_mercadoria,
    p.peso_kg,
    p.status,
    c.pais,
    c.nome                      as cliente,
    c.segmento,
    c.regiao,
    cd.nome                     as cd,
    t.nome                      as transportadora,
    t.modal,
    t.sla_contratado_pct,
    e.data_despacho,
    e.custo_frete,
    e.tentativas_entrega,
    e.status_entrega,
    e.no_prazo,
    e.dias_atraso,
    e.motivo_atraso,
    e.avaria,
    e.nota_cliente
from public.pedidos p
join public.clientes c              on c.id  = p.cliente_id
join public.centros_distribuicao cd on cd.id = p.cd_id
left join public.entregas e         on e.pedido_id = p.id
left join public.transportadoras t  on t.id  = e.transportadora_id
"""

MESES_PT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

# slug (URL/chave) → nome no banco e moeda. A ordem é a das abas: Brasil primeiro.
PAISES = {
    "brasil":    {"nome": "Brasil",    "moeda": {"codigo": "BRL", "simbolo": "R$",  "casas": 2}},
    "argentina": {"nome": "Argentina", "moeda": {"codigo": "ARS", "simbolo": "ARS", "casas": 0}},
    "chile":     {"nome": "Chile",     "moeda": {"codigo": "CLP", "simbolo": "CLP", "casas": 0}},
    "colombia":  {"nome": "Colômbia",  "moeda": {"codigo": "COP", "simbolo": "COP", "casas": 0}},
    "mexico":    {"nome": "México",    "moeda": {"codigo": "MXN", "simbolo": "MXN", "casas": 2}},
}
SLUG_POR_NOME = {v["nome"]: k for k, v in PAISES.items()}

VISOES = {"mes": "Mês", "ytd": "Acumulado no ano"}

MIN_ENTREGAS_TRANSP = 20     # transportadora só entra no "abaixo do SLA" com volume mínimo no recorte


@dataclass(frozen=True)
class Kpi:
    id: str
    grupo: str
    label: str
    fmt: str            # moeda, moeda_compacto, int, pct, nota, dias, horas, pp
    bom_quando: str     # up | down
    delta_tipo: str     # rel (variação %), pp (pontos percentuais), abs (diferença na unidade do KPI)
    tolerancia: tuple[str, float]   # faixa do amarelo: ("rel", 0.05) = 5% da meta; ("abs", x) na unidade
    ajuda: str


GRUPOS = {
    "comercial": "Comercial",
    "servico": "Nível de serviço",
    "custo": "Custo logístico",
    "cliente": "Cliente e qualidade",
    "operacao": "Operação",
}

KPIS: list[Kpi] = [
    Kpi("receita", "comercial", "Receita", "moeda_compacto", "up", "rel", ("rel", 0.05),
        "Valor dos pedidos não cancelados, na moeda local"),
    Kpi("pedidos", "comercial", "Pedidos", "int", "up", "rel", ("rel", 0.05), "Pedidos não cancelados"),
    Kpi("ticket", "comercial", "Ticket médio", "moeda", "up", "rel", ("rel", 0.05), "Receita ÷ pedidos"),
    Kpi("cancelamento", "comercial", "Taxa de cancelamento", "pct", "down", "pp", ("abs", 0.01),
        "Pedidos cancelados ÷ todos os pedidos"),
    Kpi("otd", "servico", "Entregas no prazo (OTD)", "pct", "up", "pp", ("abs", 0.03),
        "Entregas no prazo ÷ entregas finalizadas (entregues + devolvidas); devolução conta como fora do prazo"),
    Kpi("otif", "servico", "OTIF", "pct", "up", "pp", ("abs", 0.03),
        "Entregas no prazo e sem avaria ÷ entregas finalizadas"),
    Kpi("atraso_medio", "servico", "Atraso médio", "dias", "down", "abs", ("abs", 0.5),
        "Média de dias de atraso das entregas que chegaram depois do prazo"),
    Kpi("primeira_tentativa", "servico", "Entrega na 1ª tentativa", "pct", "up", "pp", ("abs", 0.02),
        "Entregas finalizadas com uma única tentativa ÷ entregas finalizadas"),
    Kpi("frete_receita", "custo", "Frete sobre receita", "pct", "down", "pp", ("abs", 0.005),
        "Custo de frete ÷ receita"),
    Kpi("custo_entrega", "custo", "Custo por entrega", "moeda", "down", "rel", ("rel", 0.05),
        "Frete total ÷ entregas despachadas"),
    Kpi("custo_kg", "custo", "Custo por kg", "moeda", "down", "rel", ("rel", 0.05),
        "Frete total ÷ peso despachado (kg)"),
    Kpi("custo_pedido", "custo", "Custo logístico por pedido", "moeda", "down", "rel", ("rel", 0.05),
        "(Frete + custo fixo mensal dos CDs do país) ÷ pedidos"),
    Kpi("nota", "cliente", "Nota média do cliente", "nota", "up", "abs", ("abs", 0.1),
        "Escala de 1 a 5, pesquisas respondidas"),
    Kpi("satisfeitos", "cliente", "Clientes satisfeitos", "pct", "up", "pp", ("abs", 0.03),
        "Avaliações com nota 4 ou 5 ÷ avaliações respondidas"),
    Kpi("avaria", "cliente", "Taxa de avaria", "pct", "down", "pp", ("abs", 0.005),
        "Entregas com avaria ÷ entregas despachadas"),
    Kpi("devolucao", "cliente", "Taxa de devolução", "pct", "down", "pp", ("abs", 0.005),
        "Entregas devolvidas ÷ entregas finalizadas"),
    Kpi("lead_h", "operacao", "Tempo de expedição", "horas", "down", "abs", ("abs", 3.0),
        "Média de horas entre o pedido e o despacho"),
    Kpi("despacho_24h", "operacao", "Despacho em até 24 h", "pct", "up", "pp", ("abs", 0.05),
        "Entregas despachadas em até 24 h do pedido ÷ entregas despachadas"),
    Kpi("aderencia_sla", "operacao", "Aderência ao SLA contratado", "pp", "up", "pp", ("abs", 0.03),
        "OTD − SLA contratado médio das transportadoras, ponderado pelo volume (pontos percentuais)"),
    Kpi("transp_abaixo_sla", "operacao", "Transportadoras abaixo do SLA", "int", "down", "abs", ("abs", 1.0),
        f"Transportadoras com OTD menor que o SLA contratado (com {MIN_ENTREGAS_TRANSP}+ entregas finalizadas)"),
]
POR_ID = {k.id: k for k in KPIS}


# --------------------------------------------------------------------------- #
# Carga (usada pelo job de snapshot)
# --------------------------------------------------------------------------- #

def conectar() -> psycopg.Connection:
    url = os.environ.get("SUPABASE_DB_URL")
    if not url:
        raise RuntimeError("Defina SUPABASE_DB_URL no .env (veja .env.example).")
    # prepare_threshold=None: o pooler do Supabase em modo transação (porta 6543, usado na
    # Vercel) não aceita prepared statements; no modo sessão (5432) também funciona.
    return psycopg.connect(url, connect_timeout=15, prepare_threshold=None)


def carregar_fato(conn: psycopg.Connection) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(FACT_SQL)
        cols = [c.name for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def preparar(df: pd.DataFrame) -> pd.DataFrame:
    for c in ("valor_mercadoria", "peso_kg", "sla_contratado_pct", "custo_frete"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    for c in ("nota_cliente", "dias_atraso", "tentativas_entrega"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    df["data_pedido"] = pd.to_datetime(df["data_pedido"])
    df["data_despacho"] = pd.to_datetime(df["data_despacho"])

    df["mes_idx"] = df["data_pedido"].dt.year * 12 + df["data_pedido"].dt.month - 1
    df["ativo"] = df["status"] != "Cancelado"
    df["tem_entrega"] = df["status_entrega"].notna()
    # OTD só sobre entregas finalizadas; devolução conta como fora do prazo
    df["finalizada"] = df["status_entrega"].isin(["Entregue", "Devolvido"])
    df["no_prazo_ok"] = df["no_prazo"].astype("boolean").fillna(False).astype(bool) & df["finalizada"]
    df["avaria"] = df["avaria"].astype("boolean").fillna(False).astype(bool)
    df["atrasada"] = df["finalizada"] & ~df["no_prazo_ok"]
    df["devolvida"] = df["status_entrega"] == "Devolvido"
    df["lead_h"] = (df["data_despacho"] - df["data_pedido"]).dt.total_seconds() / 3600
    m, d = df["data_pedido"].dt.month, df["data_pedido"].dt.day
    df["pico"] = ((m == 11) & (d >= 20)) | ((m == 12) & (d <= 22))
    return df


def custos_fixos(cds: pd.DataFrame) -> dict[str, float]:
    """Custo fixo mensal dos CDs, somado por país (slug)."""
    soma = pd.to_numeric(cds["custo_fixo_mensal"], errors="coerce").groupby(cds["pais"]).sum()
    return {SLUG_POR_NOME[p]: float(v) for p, v in soma.items() if p in SLUG_POR_NOME}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def mes_id(idx: int) -> str:
    ano, mes = divmod(idx, 12)
    return f"{ano}-{mes + 1:02d}"


def mes_idx(mid: str) -> int:
    ano, mes = mid.split("-")
    return int(ano) * 12 + int(mes) - 1


def mes_label(idx: int, com_ano: bool = True) -> str:
    ano, mes = divmod(idx, 12)
    return f"{MESES_PT[mes]}/{str(ano)[2:]}" if com_ano else MESES_PT[mes]


def _num(x) -> float | None:
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


def _div(a, b):
    return a / b if b else float("nan")


def _media(s: pd.Series):
    return s.mean() if len(s) else float("nan")


def metricas(d: pd.DataFrame, custo_fixo_mensal: float, n_meses: int) -> dict[str, float | None]:
    """Os 20 KPIs para as linhas `d` (um país, `n_meses` meses)."""
    ativos = d[d["ativo"]]
    ent = d[d["tem_entrega"]]
    fin = d[d["finalizada"]]
    receita = ativos["valor_mercadoria"].sum()
    frete = ent["custo_frete"].sum()
    notas = ent["nota_cliente"].dropna()
    atrasos = fin["dias_atraso"][fin["dias_atraso"] > 0]

    abaixo = 0
    for _, g in fin.groupby("transportadora"):
        if len(g) >= MIN_ENTREGAS_TRANSP and g["no_prazo_ok"].mean() < g["sla_contratado_pct"].iloc[0] / 100:
            abaixo += 1
    otd = _media(fin["no_prazo_ok"])

    return {k: _num(v) for k, v in {
        "receita": receita,
        "pedidos": len(ativos),
        "ticket": _div(receita, len(ativos)),
        "cancelamento": _div((~d["ativo"]).sum(), len(d)),
        "otd": otd,
        "otif": _media(fin["no_prazo_ok"] & ~fin["avaria"]),
        "atraso_medio": _media(atrasos),
        "primeira_tentativa": _media(fin["tentativas_entrega"] == 1),
        "frete_receita": _div(frete, receita),
        "custo_entrega": _div(frete, len(ent)),
        "custo_kg": _div(frete, ent["peso_kg"].sum()),
        "custo_pedido": _div(frete + custo_fixo_mensal * n_meses, len(ativos)),
        "nota": _media(notas),
        "satisfeitos": _media(notas >= 4),
        "avaria": _media(ent["avaria"]),
        "devolucao": _media(fin["devolvida"]),
        "lead_h": _media(ent["lead_h"]),
        "despacho_24h": _media(ent["lead_h"] <= 24),
        "aderencia_sla": otd - _media(fin["sla_contratado_pct"] / 100) if len(fin) else float("nan"),
        "transp_abaixo_sla": abaixo if len(fin) else float("nan"),
    }.items()}


# --------------------------------------------------------------------------- #
# Janela de meses
# --------------------------------------------------------------------------- #

def meses_fechados(base: pd.DataFrame) -> list[int]:
    """Meses com dados, sem o mês corrente incompleto."""
    disponiveis = sorted(base["mes_idx"].unique().tolist())
    ultimo_dia = base["data_pedido"].max()
    if (ultimo_dia + pd.Timedelta(days=1)).month == ultimo_dia.month:
        disponiveis = disponiveis[:-1]
    return disponiveis


def janela(m: int, visao: str) -> list[int]:
    """Meses (mes_idx) que o recorte agrega."""
    return list(range((m // 12) * 12, m + 1)) if visao == "ytd" else [m]


def intervalo(mid: str, visao: str) -> tuple[str, str]:
    """Datas (inclusive) de pedido que o recorte usa, em ISO."""
    meses = janela(mes_idx(mid), visao)
    ini = pd.Timestamp(year=meses[0] // 12, month=meses[0] % 12 + 1, day=1)
    fim = pd.Timestamp(year=meses[-1] // 12, month=meses[-1] % 12 + 1, day=1) + pd.offsets.MonthEnd(0)
    return ini.date().isoformat(), fim.date().isoformat()


def rotulo_janela(meses: list[int]) -> str:
    if len(meses) == 1:
        return mes_label(meses[0])
    mesmo_ano = meses[0] // 12 == meses[-1] // 12
    return f"{mes_label(meses[0], com_ano=not mesmo_ano)}–{mes_label(meses[-1])}"


def fatia(base: pd.DataFrame, pais: str, mid: str, visao: str) -> pd.DataFrame:
    """Linhas do recorte, exatamente as que o scorecard usa."""
    meses = janela(mes_idx(mid), visao)
    return base[(base["pais"] == PAISES[pais]["nome"]) & base["mes_idx"].isin(meses)]


# --------------------------------------------------------------------------- #
# Montagem dos payloads
# --------------------------------------------------------------------------- #

def _status(k: Kpi, valor: float | None, meta: float | None) -> str:
    if valor is None or meta is None:
        return "sem_meta"
    tipo, tol = k.tolerancia
    folga = abs(meta) * tol if tipo == "rel" else tol
    dist = (valor - meta) if k.bom_quando == "up" else (meta - valor)
    if dist >= -1e-12:
        return "verde"
    return "amarelo" if dist >= -folga - 1e-12 else "vermelho"


def _delta(k: Kpi, v: float | None, ant: float | None) -> float | None:
    if v is None or ant is None:
        return None
    if k.delta_tipo == "rel":
        return _num(v / ant - 1) if ant else None
    return _num(v - ant)


def _meta(k: Kpi, pais: str, ant: float | None) -> tuple[float | None, str | None]:
    """(valor da meta, regra em texto quando a meta é relativa ao ano anterior)."""
    regra = metas_mod.META[pais].get(k.id)
    if regra is None:
        return None, None
    tipo, x = regra
    if tipo == "valor":
        return float(x), None
    if ant is None:
        return None, f"crescer {x * 100:.0f}% sobre o ano anterior".replace(".", ",")
    return ant * (1 + x), f"+{x * 100:.0f}% vs ano anterior".replace(".", ",")


def scorecards(base: pd.DataFrame, custos: dict[str, float], gerado_em: pd.Timestamp) -> tuple[dict, dict]:
    """Payload de todos os recortes. Devolve (recortes por chave, informações do manifesto).

    Chave = (pais, mes, visao). `gerado_em` deve ter fuso (UTC).
    """
    meses = meses_fechados(base)
    primeiro = meses[0]
    meses_set = set(meses)
    paises_presentes = [s for s, v in PAISES.items() if (base["pais"] == v["nome"]).any()]

    # métricas por (país, janela): calculadas uma vez e reaproveitadas no ano anterior e no sparkline
    cache: dict[tuple, dict] = {}

    def m_de(pais: str, ms: tuple[int, ...]) -> dict:
        chave = (pais, ms)
        if chave not in cache:
            d = por_pais[pais]
            cache[chave] = metricas(d[d["mes_idx"].isin(ms)], custos.get(pais, 0.0), len(ms))
        return cache[chave]

    por_pais = {p: base[base["pais"] == PAISES[p]["nome"]] for p in paises_presentes}

    atualizado = gerado_em.tz_convert("America/Sao_Paulo").strftime("%d/%m/%Y %H:%M")
    atualizado_iso = gerado_em.tz_convert("America/Sao_Paulo").strftime("%Y-%m-%dT%H:%M")
    dados_ate_iso = base["data_pedido"].max().date().isoformat()
    dados_ate = base["data_pedido"].max().strftime("%d/%m/%Y")
    lista_meses = [{"id": mes_id(m), "label": mes_label(m)} for m in reversed(meses)]
    lista_paises = [{"id": p, "nome": PAISES[p]["nome"]} for p in paises_presentes]

    recortes: dict[tuple, dict] = {}
    for pais in paises_presentes:
        for m in meses:
            spark_meses = [x for x in range(m - 11, m + 1) if x in meses_set]
            for visao in VISOES:
                jan = tuple(janela(m, visao))
                jan_ant = tuple(x - 12 for x in jan)
                comparavel = jan_ant[0] >= primeiro
                atual = m_de(pais, jan)
                ant = m_de(pais, jan_ant) if comparavel else None

                grupos = []
                for gid, gnome in GRUPOS.items():
                    itens = []
                    for k in (k for k in KPIS if k.grupo == gid):
                        v = atual[k.id]
                        va = ant[k.id] if ant else None
                        meta, regra = _meta(k, pais, va)
                        tipo_meta = metas_mod.META[pais].get(k.id, (None, None))
                        itens.append({
                            "id": k.id, "label": k.label, "ajuda": k.ajuda, "fmt": k.fmt,
                            "bom_quando": k.bom_quando, "delta_tipo": k.delta_tipo,
                            "valor": v, "meta": _num(meta), "meta_regra": regra,
                            "meta_crescimento": tipo_meta[1] if tipo_meta[0] == "crescimento" else None,
                            "status": _status(k, v, _num(meta)),
                            "ano_anterior": va, "delta": _delta(k, v, va),
                            "spark": [{"m": mes_id(x), "mes": mes_label(x), "v": m_de(pais, (x,))[k.id]}
                                      for x in spark_meses],
                        })
                    grupos.append({"id": gid, "nome": gnome, "kpis": itens})

                contagem = {s: 0 for s in ("verde", "amarelo", "vermelho", "sem_meta")}
                for g in grupos:
                    for k in g["kpis"]:
                        contagem[k["status"]] += 1

                recortes[(pais, mes_id(m), visao)] = {
                    "pais": {"id": pais, **PAISES[pais]},
                    "paises": lista_paises,
                    "meses": lista_meses,
                    "visoes": [{"id": k, "label": v} for k, v in VISOES.items()],
                    "recorte": {
                        "pais": pais, "mes": mes_id(m), "visao": visao,
                        "label": rotulo_janela(list(jan)),
                        "visao_label": VISOES[visao],
                        "comparacao": f"vs {rotulo_janela(list(jan_ant))}" if comparavel else None,
                        "spark_label": f"{rotulo_janela(spark_meses)}, mês a mês",
                        # neutros (a página monta os rótulos no idioma escolhido)
                        "janela": [mes_id(x) for x in jan],
                        "janela_ant": [mes_id(x) for x in jan_ant] if comparavel else None,
                        "spark_janela": [mes_id(x) for x in spark_meses],
                    },
                    "periodo": {"atualizado_em": atualizado, "dados_ate": dados_ate,
                                "atualizado_iso": atualizado_iso, "dados_ate_iso": dados_ate_iso},
                    "resumo": contagem,
                    "grupos": grupos,
                }

    # cada aba mostra quantos KPIs estão fora da meta no país, no mesmo mês e visão
    for (pais, mid, visao), r in recortes.items():
        r["paises"] = [{**item, "resumo": recortes[(item["id"], mid, visao)]["resumo"]}
                       for item in lista_paises if (item["id"], mid, visao) in recortes]

    padrao = {"pais": paises_presentes[0], "mes": mes_id(meses[-1]), "visao": "mes"}
    info = {
        "padrao": padrao,
        "meses": [mes_id(m) for m in meses],
        "paises": paises_presentes,
    }
    return recortes, info


def kpi_de(p: dict, kid: str) -> dict:
    """KPI de um payload pelo id."""
    return next(k for g in p["grupos"] for k in g["kpis"] if k["id"] == kid)


# --------------------------------------------------------------------------- #
# Formatação pt-BR (usada pelas fichas do catálogo)
# --------------------------------------------------------------------------- #

def _pct(x: float, casas: int = 1, lang: str = i18n.PADRAO) -> str:
    return i18n.num(x * 100, casas, lang) + "%"


def _pp(x: float, lang: str = i18n.PADRAO) -> str:
    v = round(x * 100, 1) + 0.0          # + 0.0: −0,0 vira +0,0
    return ("−" if v < 0 else "+") + i18n.num(abs(v), 1, lang) + " " + i18n.IDIOMAS[lang]["pp"]


def _dec(x: float, casas: int = 1, lang: str = i18n.PADRAO) -> str:
    return i18n.num(x, casas, lang)


def _int(x: float, lang: str = i18n.PADRAO) -> str:
    return i18n.num(round(x), 0, lang)


def moeda(x: float, m: dict, lang: str = i18n.PADRAO) -> str:
    return f"{'−' if x < 0 else ''}{m['simbolo']} {i18n.num(abs(x), m['casas'], lang)}"


def moeda_compacto(x: float, m: dict, lang: str = i18n.PADRAO) -> str:
    if abs(x) < 1e3:
        return moeda(x, m, lang)
    return f"{'−' if x < 0 else ''}{m['simbolo']} {i18n.compacto(abs(x), lang)}"


def formatar(fmt: str, x: float | None, m: dict, lang: str = i18n.PADRAO) -> str:
    """Valor de KPI no formato do scorecard, no idioma."""
    if x is None:
        return i18n.t("ui.sem_dados", lang)
    return {
        "moeda": lambda: moeda(x, m, lang),
        "moeda_compacto": lambda: moeda_compacto(x, m, lang),
        "int": lambda: _int(x, lang),
        "pct": lambda: _pct(x, 1, lang),
        "nota": lambda: _dec(x, 2, lang),
        "dias": lambda: f"{_dec(x, 1, lang)} {i18n.t('ui.dias', lang)}",
        "horas": lambda: f"{_dec(x, 1, lang)} h",
        "pp": lambda: _pp(x, lang),
    }[fmt]()


def formatar_delta(k: dict, lang: str = i18n.PADRAO) -> str:
    """Variação vs ano anterior no tipo do KPI."""
    d = k["delta"]
    if d is None:
        return i18n.t("ui.sem_base", lang)
    if k["delta_tipo"] == "pp":
        return _pp(d, lang)
    casas = 1 if k["delta_tipo"] == "rel" else {"nota": 2, "int": 0}.get(k["fmt"], 1)
    v = round(d * 100 if k["delta_tipo"] == "rel" else d, casas) + 0.0
    corpo = ("−" if v < 0 else "+") + i18n.num(abs(v), casas, lang)
    if k["delta_tipo"] == "rel":
        return corpo + "%"
    unidade = {"dias": f" {i18n.t('ui.dias', lang)}", "horas": " h"}.get(k["fmt"], "")
    return corpo + unidade
