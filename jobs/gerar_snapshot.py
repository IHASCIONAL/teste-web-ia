"""Gera e publica um snapshot versionado do painel.

    uv run jobs/gerar_snapshot.py               # sempre publica uma versão nova
    uv run jobs/gerar_snapshot.py --se-mudou    # só publica se o banco mudou
    uv run jobs/gerar_snapshot.py --armazem blob
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv  # noqa: E402

from dashboard import gerador, snapshot  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--se-mudou", action="store_true", help="não publica se a assinatura do banco não mudou")
    ap.add_argument("--armazem", choices=["local", "blob"], help="padrão: SNAPSHOT_ARMAZEM ou detecção automática")
    ap.add_argument("--sem-textos", action="store_true", help="não pré-gera os textos do catálogo (sem custo de IA)")
    args = ap.parse_args()

    load_dotenv(RAIZ / ".env")
    load_dotenv(RAIZ / ".env.local")             # credenciais do Blob vindas de `vercel env pull`
    if args.armazem:
        os.environ["SNAPSHOT_ARMAZEM"] = args.armazem
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    resumo = gerador.gerar(snapshot.armazem_padrao(), se_mudou=args.se_mudou, textos=not args.sem_textos)
    print(json.dumps(resumo, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
