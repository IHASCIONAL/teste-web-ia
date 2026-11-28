"""Scorecard de logística: 20 KPIs × 5 países (Flask)."""

from __future__ import annotations

import hmac
import logging
import os

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request, stream_with_context

from . import agente, catalogo, i18n, registro, snapshot

# Navegador revalida a cada minuto (304 barato); CDN guarda 5 min e serve a cópia
# antiga enquanto revalida. Após trocar a versão, o painel muda em até ~5 min.
CACHE_PAINEL = "public, max-age=60, s-maxage=300, stale-while-revalidate=3600"


def create_app() -> Flask:
    load_dotenv()
    load_dotenv(".env.local")     # BLOB_READ_WRITE_TOKEN de `vercel env pull` (dev)
    # INFO do pacote no terminal (e nos logs da Vercel): perguntas, iterações e ferramentas do agente
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s · %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("dashboard").setLevel(logging.INFO)
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    def idioma_da_requisicao(corpo: dict | None = None) -> str:
        """?lang= > corpo (idioma/filtros.idioma) > cookie > idioma do navegador > português."""
        corpo = corpo or {}
        pedido = (request.args.get("lang") or corpo.get("idioma") or (corpo.get("filtros") or {}).get("idioma")
                  or request.cookies.get("idioma"))
        if pedido:
            return i18n.idioma(pedido)
        return request.accept_languages.best_match(list(i18n.IDIOMAS)) or i18n.PADRAO

    @app.get("/")
    def index():
        lang = idioma_da_requisicao()
        destaques = [{"id": q.id, "texto": q.texto(lang)} for q in catalogo.PERGUNTAS if q.destaque]
        resp = Response(render_template("index.html", sugestoes=destaques, lang=lang,
                                        t=lambda chave, **kw: i18n.t(chave, lang, **kw),
                                        i18n_cliente=i18n.pacote_cliente(lang)))
        if request.args.get("lang"):         # escolha explícita fica lembrada no navegador
            resp.set_cookie("idioma", lang, max_age=365 * 24 * 3600, samesite="Lax")
        return resp

    @app.get("/api/painel")
    def api_painel():
        try:
            recorte = snapshot.LEITOR.recorte(request.args.get("pais"), request.args.get("mes"),
                                              request.args.get("visao"))
            versao, corpo = snapshot.LEITOR.painel_json(*recorte)
        except KeyError:
            return jsonify({"erro": i18n.t("srv.recorte_invalido", idioma_da_requisicao())}), 400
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
        lang = idioma_da_requisicao(corpo)
        mensagem = (corpo.get("mensagem") or "").strip()
        if not mensagem:
            return jsonify({"erro": i18n.t("srv.msg_vazia", lang)}), 400
        if len(mensagem) > 4000:
            return jsonify({"erro": i18n.t("srv.msg_longa", lang)}), 400
        gen = agente.conversar(corpo.get("conversa_id"), mensagem, {**(corpo.get("filtros") or {}), "idioma": lang},
                               sessao=registro.uuid_valido(corpo.get("sessao_anonima")),
                               pergunta_id=corpo.get("pergunta_id"),
                               forcar_agente=bool(corpo.get("forcar_agente")))
        return Response(stream_with_context(gen), mimetype="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/avaliacao")
    def api_avaliacao():
        corpo = request.get_json(silent=True) or {}
        lang = idioma_da_requisicao(corpo)
        interacao_id = registro.uuid_valido(corpo.get("interacao_id"))
        sessao = registro.uuid_valido(corpo.get("sessao_anonima"))
        nota = corpo.get("nota")
        comentario = corpo.get("comentario")
        comentario = comentario.strip() if isinstance(comentario, str) else None
        if not interacao_id or not sessao:
            return jsonify({"erro": i18n.t("srv.ids_invalidos", lang)}), 400
        if not isinstance(nota, int) or isinstance(nota, bool) or not 0 <= nota <= 10:
            return jsonify({"erro": i18n.t("srv.nota_invalida", lang)}), 400
        if comentario and len(comentario) > registro.MAX_COMENTARIO:
            return jsonify({"erro": i18n.t("srv.coment_longo", lang, n=registro.MAX_COMENTARIO)}), 400
        try:
            r = registro.avaliar(interacao_id, sessao, nota, comentario or None)
        except Exception:  # noqa: BLE001
            app.logger.exception("Falha ao gravar avaliação")
            return jsonify({"erro": i18n.t("srv.aval_falhou", lang)}), 503
        if r == "limite":
            return jsonify({"erro": i18n.t("srv.aval_limite", lang)}), 429
        if r == "nao_encontrada":
            return jsonify({"erro": i18n.t("srv.resp_nao_encontrada", lang)}), 404
        return jsonify({"ok": True})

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
