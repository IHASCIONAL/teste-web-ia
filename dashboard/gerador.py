"""Gera e publica um snapshot versionado (ver `snapshot.py` para o layout).

Fluxo:
  1. abre UMA transação (repeatable read) no Supabase: assinatura, tabelas e fato
     saem do mesmo instante do banco;
  2. com `se_mudou=True`, compara a assinatura com a do ponteiro e para se nada mudou;
  3. monta `base.duckdb` (agente) e calcula o painel de todos os recortes;
  4. grava os arquivos da versão e, por último, o ponteiro.
"""

from __future__ import annotations

import gzip
import json
import logging
import tempfile
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import psycopg

from . import catalogo, data, i18n, respostas, snapshot

log = logging.getLogger(__name__)

TABELAS = ["centros_distribuicao", "transportadoras", "clientes", "pedidos", "entregas"]

ASSINATURA_SQL = """
select
    (select count(*) from public.pedidos)                as pedidos,
    (select max(data_pedido) from public.pedidos)        as ultimo_pedido,
    (select count(*) from public.entregas)               as entregas,
    (select count(*) from public.clientes)               as clientes,
    (select count(*) from public.transportadoras)        as transportadoras,
    (select count(*) from public.centros_distribuicao)   as centros_distribuicao,
    (select coalesce(sum(valor_mercadoria), 0) from public.pedidos)   as soma_valor,
    (select coalesce(sum(custo_frete), 0) from public.entregas)       as soma_frete
"""


def _json_padrao(v):
    if isinstance(v, (np.integer, np.floating, np.bool_)):
        return v.item()
    if isinstance(v, (datetime, date, pd.Timestamp)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    raise TypeError(f"Tipo não serializável no snapshot: {type(v).__name__}")


def _assinatura(conn: psycopg.Connection) -> dict:
    with conn.cursor() as cur:
        cur.execute(ASSINATURA_SQL)
        linha = cur.fetchone()
        cols = [c.name for c in cur.description]
    # Decimal/datetime → texto: comparação exata e serializável no ponteiro
    return {k: (v.isoformat() if isinstance(v, (datetime, date)) else str(v)) for k, v in zip(cols, linha)}


def _ler_tabelas(conn: psycopg.Connection) -> dict[str, pd.DataFrame]:
    tabelas = {}
    with conn.cursor() as cur:
        for t in TABELAS:
            cur.execute(f"select * from public.{t}")
            cols = [c.name for c in cur.description]
            df = pd.DataFrame(cur.fetchall(), columns=cols)
            for c in df.columns:  # numeric do Postgres chega como Decimal
                if df[c].map(lambda v: isinstance(v, Decimal)).any():
                    df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
            tabelas[t] = df
    return tabelas


def _montar_duckdb(tabelas: dict[str, pd.DataFrame], destino: Path) -> None:
    con = duckdb.connect(str(destino))
    try:
        for t, df in tabelas.items():
            con.register("_tmp", df)
            con.execute(f"create table {t} as select * from _tmp")
            con.unregister("_tmp")
        con.execute("checkpoint")
    finally:
        con.close()


def gerar(armazem: snapshot.Armazem | None = None, *, se_mudou: bool = False, textos: bool = True) -> dict:
    """Publica uma nova versão. Devolve um resumo (inclui `publicado: bool`)."""
    armazem = armazem or snapshot.armazem_padrao()
    t0 = time.monotonic()

    anterior = armazem.ler(snapshot.PONTEIRO)
    anterior = json.loads(anterior) if anterior else None

    with data.conectar() as conn:
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        conn.read_only = True
        assinatura = _assinatura(conn)
        if se_mudou and anterior and anterior.get("assinatura") == assinatura:
            log.info("Banco sem mudanças desde a versão %s; nada a fazer.", anterior["versao"])
            return {"publicado": False, "versao": anterior["versao"], "motivo": "sem mudanças",
                    "segundos": round(time.monotonic() - t0, 1)}
        tabelas = _ler_tabelas(conn)
        fato = data.carregar_fato(conn)
    t_banco = time.monotonic() - t0
    return publicar(armazem, tabelas, fato, assinatura, anterior=anterior, textos=textos, t0=t0, t_banco=t_banco)


def publicar(armazem: snapshot.Armazem, tabelas: dict[str, pd.DataFrame], fato: pd.DataFrame, assinatura: dict,
             *, anterior: dict | None = None, textos: bool = True, t0: float | None = None,
             t_banco: float = 0.0) -> dict:
    """Calcula e grava uma versão a partir das tabelas já lidas (o banco não é tocado aqui)."""
    t0 = time.monotonic() if t0 is None else t0
    gerado_em = pd.Timestamp.now(tz="UTC").floor("s")
    versao = gerado_em.strftime("%Y%m%dT%H%M%SZ")
    base = data.preparar(fato)

    calculados, info = data.scorecards(base, data.custos_fixos(tabelas["centros_distribuicao"]), gerado_em)
    recortes, fichas = {}, {}
    for (pais, mes, visao), p in calculados.items():
        p["versao_dados"] = versao
        recortes[snapshot.chave_recorte(pais, mes, visao)] = p
    for (pais, mes, visao), p in calculados.items():
        cur = data.fatia(base, pais, mes, visao)
        outros = {q: calculados[(q, mes, visao)] for q in info["paises"] if (q, mes, visao) in calculados}
        # uma ficha por idioma: números e rótulos já no formato de cada um
        fichas[snapshot.chave_recorte(pais, mes, visao)] = {
            lang: catalogo.fichas(p, catalogo.Contexto(cur=cur, paises=outros, lang=lang)) for lang in i18n.IDIOMAS}
    t_calculo = time.monotonic() - t0 - t_banco

    def comprimir(conteudo: dict) -> bytes:
        return gzip.compress(json.dumps({"versao": versao, "recortes": conteudo}, ensure_ascii=False,
                                        default=_json_padrao, allow_nan=False).encode(), mtime=0)

    pacote, pacote_fichas = comprimir(recortes), comprimir(fichas)

    with tempfile.TemporaryDirectory(prefix="snapshot_") as tmp:
        arq = Path(tmp) / snapshot.ARQ_BASE
        _montar_duckdb(tabelas, arq)
        base_duckdb = arq.read_bytes()

    manifesto = {
        "versao": versao,
        "gerado_em": gerado_em.isoformat(),
        "dados_ate": base["data_pedido"].max().date().isoformat(),
        "assinatura": assinatura,
        "padrao": info["padrao"],             # recorte que a página abre sem parâmetros
        "meses": info["meses"],
        "paises": info["paises"],
        "recortes": len(recortes),
        "arquivos": {snapshot.ARQ_PAINEL: len(pacote), snapshot.ARQ_FICHAS: len(pacote_fichas),
                     snapshot.ARQ_BASE: len(base_duckdb)},
    }

    armazem.gravar(snapshot.caminho(versao, snapshot.ARQ_PAINEL), pacote,
                   imutavel=True, tipo="application/gzip")
    armazem.gravar(snapshot.caminho(versao, snapshot.ARQ_FICHAS), pacote_fichas,
                   imutavel=True, tipo="application/gzip")
    armazem.gravar(snapshot.caminho(versao, snapshot.ARQ_BASE), base_duckdb,
                   imutavel=True, tipo="application/octet-stream")
    # textos das perguntas no recorte padrão: prontos antes de a versão ficar visível
    padrao = info["padrao"]
    chave_padrao = snapshot.chave_recorte(padrao["pais"], padrao["mes"], padrao["visao"])
    pre = (respostas.pre_gerar(armazem, versao, recortes[chave_padrao], fichas[chave_padrao])
           if textos else {"gerados": 0, "motivo": "desligado"})
    t_textos = time.monotonic() - t0 - t_banco - t_calculo
    # por último: só agora a versão nova fica visível
    armazem.gravar(snapshot.PONTEIRO, json.dumps(manifesto, ensure_ascii=False, indent=2).encode(),
                   imutavel=False, tipo="application/json")

    return {"publicado": True, "versao": versao, "armazem": armazem.nome,
            "anterior": anterior["versao"] if anterior else None,
            "recortes": len(recortes), "bytes": manifesto["arquivos"],
            "textos": pre,
            "segundos": {"banco": round(t_banco, 1), "calculo": round(t_calculo, 1), "textos": round(t_textos, 1),
                         "total": round(time.monotonic() - t0, 1)}}
