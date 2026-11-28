"""Ferramentas do agente: cada uma é uma função + um esquema JSON, juntos num `Tool`.

Padrão de cada ferramenta (nesta ordem, no mesmo lugar):
  1. a função, com nome e parâmetros descritivos, que VALIDA a entrada e levanta
     `ValueError` com mensagem clara quando algo está errado. O Claude vê a mensagem
     (tool_result com is_error) e costuma tentar de novo com os parâmetros corrigidos;
  2. o `Tool`: nome, descrição e esquema JSON que o Claude lê para saber quando e como chamar.

Uma ferramenta pode devolver, além dos dados, um visual para o chat: a chave `_visual`
({"titulo", "html", "documento"}) no resultado. `executar()` tira o visual do que vai
ao modelo (que recebe só os números) e o entrega ao agente, que o envia ao navegador.

`ALL_TOOLS` é o registro: o agente envia `definicoes()` na chamada à API e executa as
chamadas do modelo com `executar(nome, argumentos)`. Nenhuma ferramenta acessa o Supabase:
os números vêm do snapshot (scorecard pré-calculado e cópia DuckDB da base).

Para criar uma ferramenta nova: escreva a função, monte o `Tool` e inclua-o em `ALL_TOOLS`.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable

import duckdb

from . import bridge, data, snapshot

log = logging.getLogger(__name__)

MAX_LINHAS = 200             # linhas devolvidas ao modelo por consulta
TIMEOUT_SQL_S = 15


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict                         # JSON Schema do input
    func: Callable[..., dict]
    resumir: Callable[[dict], dict]          # resumo curto do resultado, para o chat e o log
    contexto: tuple[str, ...] = ()           # dados da requisição passados à função (não vêm do modelo), ex.: idioma

    def definicao(self) -> dict:
        """Formato que a API do Claude espera em `tools`."""
        # eager_input_streaming: o input chega ao vivo; o servidor não valida o esquema,
        # por isso `executar()` valida contra `parameters` antes de chamar a função.
        return {"name": self.name, "description": self.description,
                "input_schema": self.parameters, "eager_input_streaming": True}


def _json_default(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat(sep=" ") if isinstance(v, datetime) else v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return str(v)


# --------------------------------------------------------------------------- #
# executar_sql — consulta de leitura na cópia DuckDB da base
# --------------------------------------------------------------------------- #

class BaseAnalitica:
    """Conexão DuckDB com a base da versão vigente; reabre quando a versão muda."""

    def __init__(self) -> None:
        self._con: duckdb.DuckDBPyConnection | None = None
        self._versao: str | None = None
        self._lock = threading.Lock()

    def conexao(self) -> duckdb.DuckDBPyConnection:
        with self._lock:
            if self._con is None or snapshot.LEITOR.versao() != self._versao:
                versao, arquivo = snapshot.LEITOR.arquivo_local(snapshot.ARQ_BASE)
                con = duckdb.connect(str(arquivo), read_only=True)
                con.execute("set enable_external_access = false")   # nada de read_csv('/etc/...'), http, attach
                con.execute("set lock_configuration = true")        # e o modelo não pode religar
                # a conexão anterior não é fechada: cursores em uso terminam nela
                self._con, self._versao = con, versao
            return self._con


BASE = BaseAnalitica()


def executar_sql(sql: str, objetivo: str) -> dict:
    """Roda UMA consulta de leitura (SELECT/WITH) na cópia DuckDB da base e devolve até 200 linhas."""
    if not objetivo.strip():
        raise ValueError("objetivo não pode ser vazio: diga em uma frase o que a consulta responde.")
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise ValueError("sql não pode ser vazio.")
    comando = sql.split(None, 1)[0].lower()
    if comando not in ("select", "with", "describe", "show", "summarize"):
        raise ValueError(f"Apenas consultas de leitura são permitidas (SELECT/WITH); recebi '{comando.upper()}'.")
    if ";" in sql:
        raise ValueError("Envie uma única consulta por vez, sem ';' no meio do SQL.")

    cur = BASE.conexao().cursor()
    timer = threading.Timer(TIMEOUT_SQL_S, cur.interrupt)
    timer.start()
    try:
        cur.execute(sql)
        colunas = [d[0] for d in cur.description] if cur.description else []
        linhas = cur.fetchmany(MAX_LINHAS + 1)
    except duckdb.InterruptException:
        raise ValueError(f"A consulta passou de {TIMEOUT_SQL_S} s e foi cancelada. Agregue mais ou filtre.") from None
    except duckdb.Error as e:
        raise ValueError(f"Erro do DuckDB: {str(e).splitlines()[0][:500]}") from None
    finally:
        timer.cancel()
        cur.close()
    truncado = len(linhas) > MAX_LINHAS
    return {
        "colunas": colunas,
        "linhas": [list(r) for r in linhas[:MAX_LINHAS]],
        "total_linhas_retornadas": min(len(linhas), MAX_LINHAS),
        "truncado": truncado,
        **({"aviso": f"Resultado cortado em {MAX_LINHAS} linhas: agregue no SQL."} if truncado else {}),
    }


executar_sql_tool = Tool(
    name="executar_sql",
    description=(
        "Executa UMA consulta SELECT (dialeto DuckDB) nas tabelas centros_distribuicao, transportadoras, "
        "clientes, pedidos e entregas, e devolve colunas + até 200 linhas. Somente leitura. "
        "Use para cortes que o scorecard não traz (por transportadora, CD, região, cliente, motivo, modal...). "
        "Prefira consultas agregadas e filtre por país."
    ),
    parameters={
        "type": "object",
        "properties": {
            "sql": {"type": "string", "description": "Consulta SELECT/WITH única, sem ponto e vírgula."},
            "objetivo": {"type": "string",
                         "description": "Em uma frase curta, o que esta consulta responde (exibido ao usuário)."},
        },
        "required": ["sql", "objetivo"],
        "additionalProperties": False,
    },
    func=executar_sql,
    resumir=lambda r: {"linhas": r["total_linhas_retornadas"], "colunas": r["colunas"][:8]},
)


# --------------------------------------------------------------------------- #
# resumo_painel — o scorecard de um país (o que o executivo vê na tela)
# --------------------------------------------------------------------------- #

_MES = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def resumo_painel(pais: str, visao: str, mes: str | None = None, objetivo: str | None = None) -> dict:
    """Scorecard de um país num recorte: 20 KPIs com valor, meta, status, ano anterior e variação."""
    if pais not in data.PAISES:
        raise ValueError(f"pais inválido: '{pais}'. Use um de: {', '.join(data.PAISES)}.")
    if visao not in data.VISOES:
        raise ValueError(f"visao inválida: '{visao}'. Use 'mes' (só o mês) ou 'ytd' (acumulado no ano).")
    if mes is not None and not _MES.match(mes):
        raise ValueError(f"mes inválido: '{mes}'. Use o formato AAAA-MM, por exemplo 2026-10.")
    pais, mes, visao = snapshot.LEITOR.recorte(pais, mes, visao)
    try:
        p = snapshot.LEITOR.painel(pais, mes, visao)
    except KeyError:
        meses = snapshot.LEITOR.manifesto().get("meses", [])
        faixa = f" Meses fechados disponíveis: de {meses[0]} a {meses[-1]}." if meses else ""
        raise ValueError(f"Não há scorecard para {mes}.{faixa}") from None
    enxuto = lambda k: {kk: vv for kk, vv in k.items() if kk not in ("spark", "ajuda")}  # noqa: E731
    return {
        "pais": p["pais"],
        "recorte": p["recorte"],
        "periodo": p["periodo"],
        "resumo_status": p["resumo"],
        "grupos": [{"grupo": g["nome"], "kpis": [enxuto(k) for k in g["kpis"]]} for g in p["grupos"]],
        "meses_disponiveis": [m["id"] for m in p["meses"]],
    }


def _resumir_painel(r: dict) -> dict:
    rc = r["recorte"]
    return {"recorte": f"{r['pais']['nome']} · {rc['label']} · {rc['visao_label'].lower()}"}


resumo_painel_tool = Tool(
    name="resumo_painel",
    description=(
        "Devolve o scorecard de um país num recorte: os 20 KPIs em 5 grupos, cada um com valor, meta, status "
        "(verde/amarelo/vermelho), valor do ano anterior e variação. Valores em frações (0.873 = 87,3%) e na "
        "moeda local. Chame uma vez por país para comparar países."
    ),
    parameters={
        "type": "object",
        "properties": {
            "pais": {"type": "string", "enum": list(data.PAISES)},
            "visao": {"type": "string", "enum": list(data.VISOES),
                      "description": "mes = só o mês; ytd = acumulado de janeiro até o mês"},
            "mes": {"type": "string",
                    "description": "Mês no formato AAAA-MM. Omita para o mês fechado mais recente."},
            "objetivo": {"type": "string",
                         "description": "Em uma frase curta, por que você está lendo este scorecard (exibido ao usuário)."},
        },
        "required": ["pais", "visao"],
        "additionalProperties": False,
    },
    func=resumo_painel,
    resumir=_resumir_painel,
)


# --------------bri------------------------------------------------------------- #
# gerar_bridge — gráfico em cascata que explica a variação de um KPI
# --------------------------------------------------------------------------- #

_fato_lock = threading.Lock()
_fato: dict[str, Any] = {"versao": None, "base": None}


def base_fato():
    """Tabela-fato preparada (mesma do scorecard), lida da cópia DuckDB uma vez por versão."""
    con = BASE.conexao()
    versao = snapshot.LEITOR.versao()
    with _fato_lock:
        if _fato["versao"] != versao:
            cur = con.cursor()
            try:
                fato = cur.execute(data.FACT_SQL.replace("public.", "")).df()
            finally:
                cur.close()
            _fato.update(versao=versao, base=data.preparar(fato))
        return _fato["base"]


def gerar_bridge(kpi: str, pais: str, visao: str, quebra: str, objetivo: str,
                 mes: str | None = None, comparacao: str = "ano_anterior", idioma: str = "pt") -> dict:
    """Decompõe a variação de um KPI (vs ano ou mês anterior) e desenha o bridge para o usuário."""
    if not objetivo.strip():
        raise ValueError("objetivo não pode ser vazio: diga em uma frase o que o bridge explica.")
    if kpi not in bridge.DEFINICOES:
        raise ValueError(f"kpi '{kpi}' não tem bridge. Use um de: {', '.join(bridge.KPIS_BRIDGE)}.")
    if pais not in data.PAISES:
        raise ValueError(f"pais inválido: '{pais}'. Use um de: {', '.join(data.PAISES)}.")
    if mes is not None and not _MES.match(mes):
        raise ValueError(f"mes inválido: '{mes}'. Use o formato AAAA-MM, por exemplo 2026-10.")
    pais, mes, visao = snapshot.LEITOR.recorte(pais, mes, visao)
    b = bridge.calcular(base_fato(), kpi, pais, mes, visao, quebra, comparacao, idioma)
    return {**bridge.para_modelo(b),
            "_visual": {"tipo": "bridge", "titulo": f"{b['kpi_label']} · {b['pais']}",
                        "html": bridge.html(b), "documento": bridge.documento(b)}}


gerar_bridge_tool = Tool(
    name="gerar_bridge",
    description=(
        "Explica a variação de um KPI entre dois períodos com um bridge (gráfico em cascata) que é MOSTRADO ao "
        "usuário no chat. Decompõe a diferença em fatores que somam exatamente a variação: por dimensão "
        "(segmento, região, canal, prioridade, CD, transportadora, modal) ou, só para a receita, em volume × ticket "
        "('fatores'). Use quando a pergunta for por que um KPI subiu/caiu ou o impacto de fatores na variação. "
        "Devolve os números já formatados."
    ),
    parameters={
        "type": "object",
        "properties": {
            "kpi": {"type": "string", "enum": bridge.KPIS_BRIDGE},
            "pais": {"type": "string", "enum": list(data.PAISES)},
            "visao": {"type": "string", "enum": list(data.VISOES),
                      "description": "mes = só o mês; ytd = acumulado de janeiro até o mês"},
            "quebra": {"type": "string", "enum": list(bridge.QUEBRAS),
                       "description": "Como decompor a variação. 'fatores' = volume × ticket (só receita)."},
            "objetivo": {"type": "string",
                         "description": "Em uma frase curta, o que este bridge explica (exibido ao usuário)."},
            "mes": {"type": "string",
                    "description": "Mês no formato AAAA-MM. Omita para o mês fechado mais recente."},
            "comparacao": {"type": "string", "enum": list(bridge.COMPARACOES),
                           "description": "Período de partida do bridge. Padrão: ano_anterior. mes_anterior só na visão mes."},
        },
        "required": ["kpi", "pais", "visao", "quebra", "objetivo"],
        "additionalProperties": False,
    },
    func=gerar_bridge,
    resumir=lambda r: {"bridge": f"{r['kpi']} · {r['pais']} · {r['comparado_com']} → {r['periodo']}",
                       "passos": len(r["passos"])},
    contexto=("idioma",),                    # rótulos e números do gráfico no idioma da tela
)


# --------------------------------------------------------------------------- #
# Registro e execução
# --------------------------------------------------------------------------- #

ALL_TOOLS: dict[str, Tool] = {t.name: t for t in [executar_sql_tool, resumo_painel_tool, gerar_bridge_tool]}


def definicoes() -> list[dict]:
    """Lista `tools` da chamada à API (ordem estável: o prefixo fica em cache)."""
    return [t.definicao() for t in ALL_TOOLS.values()]


def _conferir(tool: Tool, argumentos: Any) -> None:
    """Confere o input contra o esquema (obrigatórios, campos extras, tipo texto, enum)."""
    if not isinstance(argumentos, dict):
        raise ValueError("O input da ferramenta precisa ser um objeto JSON.")
    props = tool.parameters["properties"]
    extras = sorted(set(argumentos) - set(props))
    if extras:
        raise ValueError(f"Campos não aceitos em {tool.name}: {', '.join(extras)}. Aceitos: {', '.join(props)}.")
    for campo in tool.parameters.get("required", []):
        if argumentos.get(campo) in (None, ""):
            raise ValueError(f"{campo} é obrigatório em {tool.name}.")
    for campo, valor in argumentos.items():
        esquema = props[campo]
        if valor is None:
            continue
        if esquema.get("type") == "string" and not isinstance(valor, str):
            raise ValueError(f"{campo} deve ser texto.")
        if "enum" in esquema and valor not in esquema["enum"]:
            raise ValueError(f"{campo} inválido: '{valor}'. Use um de: {', '.join(esquema['enum'])}.")


def executar(nome: str, argumentos: Any, contexto: dict | None = None) -> tuple[str, bool, dict]:
    """Roda uma chamada do modelo. Devolve (conteúdo do tool_result, is_error, resumo para o chat).

    `contexto` traz dados da requisição (ex.: idioma); só as chaves que o Tool declara chegam à função.
    """
    t0 = time.monotonic()
    tool = ALL_TOOLS.get(nome)
    try:
        if tool is None:
            raise ValueError(f"Ferramenta desconhecida: '{nome}'. Disponíveis: {', '.join(ALL_TOOLS)}.")
        _conferir(tool, argumentos)
        extras = {k: v for k, v in (contexto or {}).items() if k in tool.contexto}
        resultado = tool.func(**argumentos, **extras)
    except ValueError as e:
        msg = str(e)
        log.info("ferramenta %s ✗ %.0f ms · %s", nome, (time.monotonic() - t0) * 1000, msg)
        return msg, True, {"erro": msg}
    except Exception:  # noqa: BLE001 — falha interna: o modelo recebe um aviso genérico, o log o detalhe
        log.exception("ferramenta %s falhou", nome)
        msg = "Falha interna ao executar a ferramenta. Tente outra abordagem."
        return msg, True, {"erro": msg}
    visual = resultado.pop("_visual", None)          # o modelo recebe só os números
    resumo = tool.resumir(resultado)
    log.info("ferramenta %s ✓ %.0f ms · %s%s", nome, (time.monotonic() - t0) * 1000,
             json.dumps(resumo, ensure_ascii=False), f" · visual {visual['tipo']}" if visual else "")
    if visual:
        resumo = {**resumo, "visual": visual}
    return json.dumps(resultado, ensure_ascii=False, default=_json_default), False, resumo
