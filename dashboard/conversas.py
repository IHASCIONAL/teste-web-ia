"""Conversas do agente no Supabase (`agente_conversas`), para funcionar em serverless.

Na Vercel cada mensagem pode cair numa instância diferente, então o histórico não
pode viver na memória do processo. Cada turno abre a conversa (1 leitura) e, no fim,
acrescenta as mensagens novas (1 escrita, na mesma conexão do registro da F4).

O histórico é append-only: os blocos de pensamento do Claude precisam voltar à API
exatamente como vieram. Por isso a serialização segue a mesma regra que o SDK usa ao
enviar objetos de resposta (`anthropic._utils._json.openapi_model_dump`).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

import psycopg
import pydantic
from psycopg.types.json import Jsonb

from . import data


def serializar(v):
    """Objetos do SDK → JSON, com a mesma regra do SDK ao montar a requisição."""
    if isinstance(v, pydantic.BaseModel):
        return v.model_dump(exclude_unset=True, mode="json", by_alias=True,
                            exclude=getattr(v, "__api_exclude__", None))
    if isinstance(v, dict):
        return {k: serializar(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [serializar(x) for x in v]
    return v


@dataclass
class Conversa:
    id: str
    sessao: str
    mensagens: list
    notas: list = field(default_factory=list)   # respostas prontas ainda não vistas pelo agente
    _salvas: int = 0                             # quantas mensagens já estão no banco

    def anotar(self, nota: str) -> None:
        self.notas.append(nota)

    def retirar_notas(self) -> list:
        notas, self.notas = self.notas, []
        return notas


def _uuid(v) -> str | None:
    try:
        return str(uuid.UUID(str(v)))
    except (ValueError, TypeError, AttributeError):
        return None


def abrir(conversa_id: str | None, sessao: str) -> Conversa:
    """Carrega a conversa desta sessão ou cria uma nova (id de outra sessão = nova)."""
    cid = _uuid(conversa_id)
    with data.conectar() as conn:
        if cid:
            linha = conn.execute(
                "select mensagens, notas from public.agente_conversas where id = %s and sessao_anonima = %s",
                (cid, sessao),
            ).fetchone()
            if linha:
                return Conversa(cid, sessao, linha[0], linha[1], _salvas=len(linha[0]))
        novo = conn.execute(
            "insert into public.agente_conversas (sessao_anonima) values (%s) returning id", (sessao,)
        ).fetchone()[0]
    return Conversa(str(novo), sessao, [])


def salvar(conv: Conversa, conn: psycopg.Connection) -> None:
    """Acrescenta as mensagens novas do turno e grava as notas pendentes."""
    novas = serializar(conv.mensagens[conv._salvas:])
    conn.execute(
        """
        update public.agente_conversas
           set mensagens = mensagens || %s, notas = %s, atualizado_em = now()
         where id = %s and sessao_anonima = %s
        """,
        (Jsonb(novas), Jsonb(conv.notas), conv.id, conv.sessao),
    )
    conv._salvas = len(conv.mensagens)
