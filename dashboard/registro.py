"""Histórico de perguntas e avaliações 0–10 (F4), gravado no Supabase.

Tabelas em `supabase/migrations/*_agente_historico.sql`. Só o backend acessa
(RLS sem políticas, sem privilégios para anon/authenticated). Nenhum dado de
identificação: a sessão é um UUID aleatório gerado no navegador.
"""

from __future__ import annotations

import logging
import uuid

import psycopg
from psycopg.types.json import Jsonb

from . import data

log = logging.getLogger(__name__)

MAX_AVALIACOES_HORA = 100     # por sessão: barra robôs sem atrapalhar quem troca a nota
MAX_COMENTARIO = 1000


def uuid_valido(v) -> str | None:
    try:
        return str(uuid.UUID(str(v)))
    except (ValueError, TypeError, AttributeError):
        return None


def registrar(conn: psycopg.Connection, sessao: str, conversa_id: str | None, pergunta: str,
              filtros: dict, info: dict) -> str:
    """Grava uma interação e devolve o id (o navegador usa para avaliar)."""
    filtros = {k: str(filtros[k]) for k in ("pais", "mes", "visao", "idioma") if k in filtros}
    linha = conn.execute(
        """
        insert into public.agente_interacoes
          (sessao_anonima, conversa_id, pergunta, origem, pergunta_catalogo_id, fonte, filtros,
           versao_dados, modelo, duracao_ms, n_consultas, tokens_entrada, tokens_saida, resposta, erro)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        returning id
        """,
        (sessao, conversa_id, pergunta, info["origem"], info.get("pergunta_catalogo_id"), info.get("fonte"),
         Jsonb(filtros), info.get("versao_dados"), info.get("modelo"), info.get("duracao_ms"),
         info.get("n_consultas", 0), info.get("tokens_entrada"), info.get("tokens_saida"),
         info.get("resposta") or None, info.get("erro")),
    ).fetchone()
    return str(linha[0])


def avaliar(interacao_id: str, sessao: str, nota: int, comentario: str | None) -> str:
    """Grava ou troca a nota. Devolve 'ok', 'nao_encontrada' ou 'limite'.

    Só a sessão que fez a pergunta pode avaliá-la.
    """
    with data.conectar() as conn:
        recentes = conn.execute(
            """
            select count(*) from public.agente_avaliacoes a
            join public.agente_interacoes i on i.id = a.interacao_id
            where i.sessao_anonima = %s and a.atualizado_em > now() - interval '1 hour'
            """,
            (sessao,),
        ).fetchone()[0]
        if recentes >= MAX_AVALIACOES_HORA:
            return "limite"
        linha = conn.execute(
            """
            insert into public.agente_avaliacoes (interacao_id, nota, comentario)
            select id, %s, %s from public.agente_interacoes
            where id = %s and sessao_anonima = %s
            on conflict (interacao_id) do update
              set nota = excluded.nota, comentario = excluded.comentario, atualizado_em = now()
            returning interacao_id
            """,
            (nota, comentario, interacao_id, sessao),
        ).fetchone()
    return "ok" if linha else "nao_encontrada"
