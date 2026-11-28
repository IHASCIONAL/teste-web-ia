"""Snapshot versionado da base: onde fica, como se grava e como o app lê.

Layout no armazenamento (Vercel Blob privado em produção, pasta `.snapshot/` em dev):

    versoes/<versao>/painel.json.gz   scorecard de todos os recortes (país × mês × visão)
    versoes/<versao>/fichas.json.gz   fichas do catálogo de perguntas, por recorte e idioma
    versoes/<versao>/respostas/...    textos prontos do catálogo (gerados sob demanda)
    versoes/<versao>/base.duckdb      cópia das 5 tabelas para o SQL do agente
    versao_atual.json                 ponteiro: versão vigente + manifesto

Os arquivos de uma versão nunca mudam depois de gravados. O ponteiro é gravado por
último, então quem lê nunca vê uma versão pela metade. Trocar o ponteiro invalida
todo cache que tenha a versão na chave (painel, CDN via ETag, base do agente).

Escolha do armazenamento: `SNAPSHOT_ARMAZEM=local|blob`. Sem a variável, usa Blob
se houver credencial (`BLOB_READ_WRITE_TOKEN` local, ou `BLOB_STORE_ID` + OIDC na
Vercel) e pasta local caso contrário.
"""

from __future__ import annotations

import gzip
import json
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Protocol

log = logging.getLogger(__name__)

PONTEIRO = "versao_atual.json"
ARQ_PAINEL = "painel.json.gz"
ARQ_FICHAS = "fichas.json.gz"
ARQ_BASE = "base.duckdb"
CACHE_IMUTAVEL_S = 365 * 24 * 3600
CACHE_PONTEIRO_S = 60          # mínimo aceito pelo Blob; o ponteiro precisa propagar rápido


def caminho(versao: str, nome: str) -> str:
    return f"versoes/{versao}/{nome}"


def chave_recorte(pais: str, mes: str, visao: str) -> str:
    return f"{pais}|{mes}|{visao}"


# --------------------------------------------------------------------------- #
# Armazenamento
# --------------------------------------------------------------------------- #

class Armazem(Protocol):
    nome: str

    def ler(self, caminho: str) -> bytes | None: ...
    def gravar(self, caminho: str, dados: bytes, *, imutavel: bool, tipo: str) -> None: ...


class ArmazemLocal:
    nome = "local"

    def __init__(self, raiz: str | os.PathLike | None = None) -> None:
        self.raiz = Path(raiz or os.environ.get("SNAPSHOT_DIR", ".snapshot"))

    def ler(self, caminho: str) -> bytes | None:
        p = self.raiz / caminho
        return p.read_bytes() if p.exists() else None

    def gravar(self, caminho: str, dados: bytes, *, imutavel: bool, tipo: str) -> None:
        p = self.raiz / caminho
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(dados)
        os.replace(tmp, p)                     # troca atômica, como no Blob


class ArmazemBlob:
    """Vercel Blob em loja privada. Credenciais resolvidas pelo SDK (OIDC ou token)."""

    nome = "blob"

    def __init__(self) -> None:
        from vercel.blob import sync as blob   # import tardio: dev local não precisa do SDK
        self._blob = blob

    def ler(self, caminho: str) -> bytes | None:
        try:
            return self._blob.get_blob(caminho, access="private").body
        except self._blob.BlobNotFoundError:
            return None

    def gravar(self, caminho: str, dados: bytes, *, imutavel: bool, tipo: str) -> None:
        self._blob.put_blob(
            caminho, dados, access="private", content_type=tipo,
            allow_overwrite=True,              # reexecução após falha parcial regrava igual
            cache_control_max_age=CACHE_IMUTAVEL_S if imutavel else CACHE_PONTEIRO_S,
        )


def armazem_padrao() -> Armazem:
    escolha = os.environ.get("SNAPSHOT_ARMAZEM", "").strip().lower()
    if not escolha:
        tem_blob = os.environ.get("BLOB_READ_WRITE_TOKEN") or os.environ.get("BLOB_STORE_ID")
        escolha = "blob" if tem_blob else "local"
    if escolha == "blob":
        return ArmazemBlob()
    if escolha == "local":
        return ArmazemLocal()
    raise ValueError(f"SNAPSHOT_ARMAZEM inválido: {escolha!r} (use local ou blob)")


# --------------------------------------------------------------------------- #
# Leitura no app
# --------------------------------------------------------------------------- #

class SnapshotIndisponivel(RuntimeError):
    pass


class Leitor:
    """Lê o snapshot vigente com cache em memória por versão.

    - O ponteiro é relido no máximo a cada `SNAPSHOT_VERSAO_TTL_S` (padrão 300 s), e só
      quando chega uma requisição: instância ociosa não gera operação no Blob.
    - Se a releitura falhar, segue servindo a versão que já tem (melhor que erro).
    - Requisições simultâneas pela mesma versão esperam um único download.
    """

    def __init__(self, armazem: Armazem | None = None) -> None:
        self._armazem = armazem
        self._ttl = float(os.environ.get("SNAPSHOT_VERSAO_TTL_S", 300))
        self._ponteiro: dict | None = None
        self._checado_em = 0.0
        self._lock_ponteiro = threading.Lock()
        self._lock_pacote = threading.Lock()
        self._pacotes: dict[str, tuple[str, dict]] = {}       # nome → (versão, recortes)
        self._lock_arquivo = threading.Lock()
        self._dir_local = Path(tempfile.gettempdir()) / "painel_snapshot"

    @property
    def armazem(self) -> Armazem:
        if self._armazem is None:
            self._armazem = armazem_padrao()
        return self._armazem

    def manifesto(self) -> dict:
        with self._lock_ponteiro:
            vencido = time.monotonic() - self._checado_em > self._ttl
            if self._ponteiro is None or vencido:
                try:
                    bruto = self.armazem.ler(PONTEIRO)
                except Exception:  # noqa: BLE001 — falha de rede: segue com o que tem
                    if self._ponteiro is None:
                        raise
                    log.exception("Falha ao reler o ponteiro; mantendo versão %s", self._ponteiro["versao"])
                    bruto = None
                if bruto is not None:
                    self._ponteiro = json.loads(bruto)
                elif self._ponteiro is None:
                    raise SnapshotIndisponivel(
                        "Nenhum snapshot publicado. Rode `uv run jobs/gerar_snapshot.py`.")
                self._checado_em = time.monotonic()
            return self._ponteiro

    def versao(self) -> str:
        return self.manifesto()["versao"]

    def _pacote(self, nome: str, transformar=lambda v: v) -> tuple[str, dict]:
        versao = self.versao()
        atual = self._pacotes.get(nome)
        if atual and atual[0] == versao:
            return atual
        with self._lock_pacote:                # coalescência: um download por versão
            atual = self._pacotes.get(nome)
            if atual and atual[0] == versao:
                return atual
            bruto = self.armazem.ler(caminho(versao, nome))
            if bruto is None:
                raise SnapshotIndisponivel(f"Versão {versao} sem {nome}.")
            dados = json.loads(gzip.decompress(bruto))
            atual = (versao, {k: transformar(v) for k, v in dados["recortes"].items()})
            self._pacotes[nome] = atual
            return atual

    def recorte(self, pais: str | None = None, mes: str | None = None, visao: str | None = None
                ) -> tuple[str, str, str]:
        """Completa um recorte parcial com o padrão da versão vigente (mês mais recente etc.)."""
        padrao = self.manifesto()["padrao"]
        return pais or padrao["pais"], mes or padrao["mes"], visao or padrao["visao"]

    def painel_json(self, pais: str, mes: str, visao: str) -> tuple[str, bytes]:
        """(versão, corpo JSON). KeyError se o recorte não existe."""
        # guardado já serializado: a resposta HTTP sai sem novo json.dumps
        versao, recortes = self._pacote(ARQ_PAINEL, lambda v: json.dumps(v, ensure_ascii=False).encode())
        return versao, recortes[chave_recorte(pais, mes, visao)]

    def painel(self, pais: str, mes: str, visao: str) -> dict:
        return json.loads(self.painel_json(pais, mes, visao)[1])

    def ficha(self, pid: str, pais: str, mes: str, visao: str, lang: str = "pt") -> dict:
        """Ficha de uma pergunta do catálogo no idioma. KeyError se pergunta ou recorte não existem."""
        return self._pacote(ARQ_FICHAS)[1][chave_recorte(pais, mes, visao)][lang][pid]

    def arquivo_local(self, nome: str) -> tuple[str, Path]:
        """Baixa um arquivo da versão vigente para o disco temporário (uma vez por versão)."""
        versao = self.versao()
        destino = self._dir_local / versao / nome
        if destino.exists():
            return versao, destino
        with self._lock_arquivo:
            if not destino.exists():
                bruto = self.armazem.ler(caminho(versao, nome))
                if bruto is None:
                    raise SnapshotIndisponivel(f"Versão {versao} sem {nome}.")
                destino.parent.mkdir(parents=True, exist_ok=True)
                tmp = destino.with_name(nome + ".tmp")
                tmp.write_bytes(bruto)
                os.replace(tmp, destino)
                self._limpar_antigas(versao)
        return versao, destino

    def _limpar_antigas(self, manter: str) -> None:
        # /tmp da função é limitado: só a versão vigente fica em disco
        for d in self._dir_local.iterdir():
            if d.is_dir() and d.name != manter:
                for f in d.iterdir():
                    f.unlink(missing_ok=True)
                d.rmdir()


LEITOR = Leitor()
