"""Painel executivo de logística (Flask)."""

from __future__ import annotations

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request, stream_with_context

from . import agente, data


def create_app() -> Flask:
    load_dotenv()
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/painel")
    def api_painel():
        try:
            payload = data.painel(
                periodo=request.args.get("periodo", "12m"),
                regiao=request.args.get("regiao", "todas"),
                segmento=request.args.get("segmento", "todos"),
            )
        except Exception as exc:  # noqa: BLE001 — devolve erro legível ao front
            app.logger.exception("Falha ao montar o painel")
            return jsonify({"erro": str(exc)}), 500
        return jsonify(payload)

    @app.post("/api/agente")
    def api_agente():
        corpo = request.get_json(silent=True) or {}
        mensagem = (corpo.get("mensagem") or "").strip()
        if not mensagem:
            return jsonify({"erro": "Mensagem vazia."}), 400
        if len(mensagem) > 4000:
            return jsonify({"erro": "Mensagem longa demais (máx. 4.000 caracteres)."}), 400
        gen = agente.conversar(corpo.get("conversa_id"), mensagem, corpo.get("filtros") or {})
        return Response(stream_with_context(gen), mimetype="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    return app
