"""Painel executivo de logística (Flask)."""

from __future__ import annotations

import hmac
import os

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request, stream_with_context

from . import agente, catalogo, snapshot

# Navegador revalida a cada minuto (304 barato); CDN guarda 5 min e serve a cópia
# antiga enquanto revalida. Após trocar a versão, o painel muda em até ~5 min.
CACHE_PAINEL = "public, max-age=60, s-maxage=300, stale-while-revalidate=3600"


def create_app() -> Flask:
    load_dotenv()
    load_dotenv(".env.local")     # BLOB_READ_WRITE_TOKEN de `vercel env pull` (dev)
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    @app.get("/")
    def index():
        destaques = [{"id": q.id, "texto": q.texto} for q in catalogo.PERGUNTAS if q.destaque]
        return render_template("index.html", sugestoes=destaques)

    @app.get("/api/painel")
    def api_painel():
        periodo = request.args.get("periodo", "12m")
        regiao = request.args.get("regiao", "todas")
        segmento = request.args.get("segmento", "todos")
        try:
            versao, corpo = snapshot.LEITOR.painel_json(periodo, regiao, segmento)
        except KeyError:
            return jsonify({"erro": "Recorte inválido (período, região ou segmento)."}), 400
        except Exception as exc:  # noqa: BLE001 — devolve erro legível ao front
            app.logger.exception("Falha ao ler o painel do snapshot")
            return jsonify({"erro": str(exc)}), 503

        etag = f'"{versao}"'            # a URL já identifica o recorte; a versão basta
        cabecalhos = {"ETag": etag, "Cache-Control": CACHE_PAINEL}
        if etag in request.headers.get("If-None-Match", ""):
            return Response(status=304, headers=cabecalhos)
        return Response(corpo, mimetype="application/json", headers=cabecalhos)

    @app.post("/api/agente")
    def api_agente():
        corpo = request.get_json(silent=True) or {}
        mensagem = (corpo.get("mensagem") or "").strip()
        if not mensagem:
            return jsonify({"erro": "Mensagem vazia."}), 400
        if len(mensagem) > 4000:
            return jsonify({"erro": "Mensagem longa demais (máx. 4.000 caracteres)."}), 400
        gen = agente.conversar(corpo.get("conversa_id"), mensagem, corpo.get("filtros") or {},
                               pergunta_id=corpo.get("pergunta_id"),
                               forcar_agente=bool(corpo.get("forcar_agente")))
        return Response(stream_with_context(gen), mimetype="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/cron/snapshot")
    def api_cron_snapshot():
        # Vercel Cron envia "Authorization: Bearer $CRON_SECRET"
        segredo = os.environ.get("CRON_SECRET", "")
        recebido = request.headers.get("Authorization", "")
        if not segredo or not hmac.compare_digest(recebido, f"Bearer {segredo}"):
            return jsonify({"erro": "Não autorizado."}), 401
        from . import gerador          # pandas pesado só carrega quando o job roda
        resumo = gerador.gerar(se_mudou=True)
        return jsonify(resumo), 200, {"Cache-Control": "no-store"}

    @app.get("/healthz")
    def healthz():
        try:
            m = snapshot.LEITOR.manifesto()
            return {"ok": True, "versao_dados": m["versao"], "dados_ate": m["dados_ate"]}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "erro": str(exc)}, 503

    return app
