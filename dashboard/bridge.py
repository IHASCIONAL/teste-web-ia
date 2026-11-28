"""Bridge (gráfico em cascata) que explica a variação de um KPI entre dois períodos.

Cálculo determinístico, sem IA: os passos somam exatamente a variação total.

- KPI de soma (receita, pedidos): o impacto de cada grupo é a variação da soma do grupo.
- KPI de razão N/D (OTD, avaria, frete sobre receita...): impacto do grupo g =
  N1_g/D1 − N0_g/D0. Somando os grupos, dá r1 − r0. O impacto junta o desempenho do
  grupo e a mudança de peso dele no total (efeito mix), o que é dito ao usuário.
- Quebra "fatores" (só receita): efeito volume = (P1 − P0) × T0 e efeito ticket =
  (T1 − T0) × P1, que somam R1 − R0.

`calcular()` devolve os números; `html()` desenha o SVG + tabela (fragmento para o chat,
com tokens de cor do painel e fallback claro) e `documento()` embrulha numa página
independente. Todo texto vindo de dados passa por `html.escape`.
"""

from __future__ import annotations

import html as _html

import pandas as pd

from . import data, i18n

MAX_GRUPOS = 6               # demais grupos viram "Outros"

QUEBRAS = {
    "fatores": "Volume × ticket médio",
    "segmento": "Segmento", "regiao": "Região", "canal": "Canal", "prioridade": "Prioridade",
    "cd": "Centro de distribuição", "transportadora": "Transportadora", "modal": "Modal",
}
COMPARACOES = {"ano_anterior": "ano anterior", "mes_anterior": "mês anterior"}


def _soma(f):
    return ("soma", f)


def _razao(fn, fd):
    return ("razao", fn, fd)


# KPI → como medir em cada linha da tabela-fato (as mesmas definições do scorecard)
DEFINICOES = {
    "receita": _soma(lambda d: d["valor_mercadoria"].where(d["ativo"], 0.0)),
    "pedidos": _soma(lambda d: d["ativo"].astype(float)),
    "ticket": _razao(lambda d: d["valor_mercadoria"].where(d["ativo"], 0.0), lambda d: d["ativo"].astype(float)),
    "cancelamento": _razao(lambda d: (~d["ativo"]).astype(float), lambda d: pd.Series(1.0, index=d.index)),
    "otd": _razao(lambda d: d["no_prazo_ok"].astype(float), lambda d: d["finalizada"].astype(float)),
    "otif": _razao(lambda d: (d["no_prazo_ok"] & ~d["avaria"]).astype(float), lambda d: d["finalizada"].astype(float)),
    "primeira_tentativa": _razao(lambda d: (d["finalizada"] & (d["tentativas_entrega"] == 1)).astype(float),
                                 lambda d: d["finalizada"].astype(float)),
    "frete_receita": _razao(lambda d: d["custo_frete"].fillna(0.0),
                            lambda d: d["valor_mercadoria"].where(d["ativo"], 0.0)),
    "custo_entrega": _razao(lambda d: d["custo_frete"].fillna(0.0), lambda d: d["tem_entrega"].astype(float)),
    "avaria": _razao(lambda d: (d["tem_entrega"] & d["avaria"]).astype(float), lambda d: d["tem_entrega"].astype(float)),
    "devolucao": _razao(lambda d: d["devolvida"].astype(float), lambda d: d["finalizada"].astype(float)),
}
KPIS_BRIDGE = list(DEFINICOES)


def _valor(defn, d: pd.DataFrame) -> float:
    if defn[0] == "soma":
        return float(defn[1](d).sum())
    den = float(defn[2](d).sum())
    if not den:
        raise ValueError("Não há base suficiente para calcular o KPI em um dos períodos.")
    return float(defn[1](d).sum()) / den


def _por_grupo(defn, d0: pd.DataFrame, d1: pd.DataFrame, coluna: str) -> dict[str, float]:
    chave0 = d0[coluna].fillna("Sem entrega")
    chave1 = d1[coluna].fillna("Sem entrega")
    if defn[0] == "soma":
        s0 = defn[1](d0).groupby(chave0).sum()
        s1 = defn[1](d1).groupby(chave1).sum()
        return s1.sub(s0, fill_value=0.0).to_dict()
    den0, den1 = float(defn[2](d0).sum()), float(defn[2](d1).sum())
    n0 = defn[1](d0).groupby(chave0).sum() / den0
    n1 = defn[1](d1).groupby(chave1).sum() / den1
    return n1.sub(n0, fill_value=0.0).to_dict()


def calcular(base: pd.DataFrame, kpi: str, pais: str, mes: str, visao: str, quebra: str,
             comparacao: str = "ano_anterior", lang: str = i18n.PADRAO) -> dict:
    """Números do bridge. Levanta ValueError com mensagem clara se o pedido não fecha."""
    if quebra == "fatores" and kpi != "receita":
        raise ValueError("A quebra 'fatores' (volume × ticket) só existe para a receita. "
                         f"Para {kpi}, use uma dimensão: {', '.join(q for q in QUEBRAS if q != 'fatores')}.")
    if comparacao == "mes_anterior" and visao != "mes":
        raise ValueError("comparacao 'mes_anterior' só vale para a visão 'mes'. No acumulado, use 'ano_anterior'.")

    meses = data.meses_fechados(base)
    m = data.mes_idx(mes)
    atual = data.janela(m, visao)
    anterior = [x - 12 for x in atual] if comparacao == "ano_anterior" else [m - 1]
    if atual[-1] not in meses or atual[0] < meses[0]:
        raise ValueError(f"Mês {mes} fora dos meses fechados ({data.mes_id(meses[0])} a {data.mes_id(meses[-1])}).")
    if anterior[0] < meses[0]:
        raise ValueError(f"Não há dados do período de comparação ({data.rotulo_janela(anterior)}). "
                         "Escolha um mês mais recente ou compare com o mês anterior.")

    linhas = base[base["pais"] == data.PAISES[pais]["nome"]]
    d1 = linhas[linhas["mes_idx"].isin(atual)]
    d0 = linhas[linhas["mes_idx"].isin(anterior)]
    defn = DEFINICOES[kpi]
    v0, v1 = _valor(defn, d0), _valor(defn, d1)

    if quebra == "fatores":
        p0, p1 = float(d0["ativo"].sum()), float(d1["ativo"].sum())
        t0, t1 = v0 / p0, v1 / p1
        passos = [{"rotulo": i18n.t("bridge.volume", lang), "valor": (p1 - p0) * t0},
                  {"rotulo": i18n.t("bridge.ticket", lang), "valor": (t1 - t0) * p1}]
    else:
        grupos = sorted(((g, v) for g, v in _por_grupo(defn, d0, d1, quebra).items() if abs(v) > 1e-12),
                        key=lambda t: abs(t[1]), reverse=True)
        principais, resto = grupos[:MAX_GRUPOS], grupos[MAX_GRUPOS:]
        passos = sorted(({"rotulo": i18n.categoria(str(g), lang), "valor": float(v)} for g, v in principais),
                        key=lambda p: p["valor"], reverse=True)
        if resto:
            passos.append({"rotulo": i18n.t("bridge.outros", lang, n=len(resto)),
                           "valor": float(sum(v for _, v in resto))})

    k = data.POR_ID[kpi]
    return {
        "lang": lang, "kpi": kpi, "kpi_label": i18n.t(f"kpi.{kpi}", lang), "fmt": k.fmt, "bom_quando": k.bom_quando,
        "pais": i18n.t(f"pais.{pais}", lang), "moeda": data.PAISES[pais]["moeda"],
        "quebra": quebra, "quebra_label": i18n.t(f"bridge.q.{quebra}", lang),
        "atual_label": i18n.rotulo_janela(atual, lang), "base_label": i18n.rotulo_janela(anterior, lang),
        "comparacao": i18n.t(f"bridge.c.{comparacao}", lang),
        "inicio": v0, "fim": v1, "passos": passos,
        "efeito_mix": defn[0] == "razao" and quebra != "fatores",
    }


# --------------------------------------------------------------------------- #
# Formatação
# --------------------------------------------------------------------------- #

def fmt_valor(b: dict, x: float) -> str:
    return data.formatar(b["fmt"], x, b["moeda"], b["lang"])


def fmt_impacto(b: dict, x: float) -> str:
    """Impacto com sinal, na unidade da variação do KPI (p.p. para percentuais)."""
    if b["fmt"] == "pct":
        return data._pp(x, b["lang"])
    corpo = data.formatar(b["fmt"], abs(x), b["moeda"], b["lang"])
    negativo = x < 0 and any(c in "123456789" for c in corpo)     # −0 arredondado vira +0
    return ("−" if negativo else "+") + corpo


def favoravel(b: dict, x: float) -> bool:
    return (x >= 0) == (b["bom_quando"] == "up")


def para_modelo(b: dict) -> dict:
    """O que o modelo recebe: números já formatados, para citar sem recalcular."""
    return {
        "idioma_da_resposta": i18n.IDIOMAS[b["lang"]]["resposta"],
        "kpi": b["kpi_label"], "pais": b["pais"],
        "periodo": b["atual_label"], "comparado_com": f"{b['base_label']} ({b['comparacao']})",
        "quebra": b["quebra_label"],
        "valor_inicial": fmt_valor(b, b["inicio"]), "valor_final": fmt_valor(b, b["fim"]),
        "variacao_total": fmt_impacto(b, b["fim"] - b["inicio"]),
        "passos": [{"fator": p["rotulo"], "impacto": fmt_impacto(b, p["valor"]),
                    "efeito": i18n.t("fx.favoravel" if favoravel(b, p["valor"]) else "fx.desfavoravel", b["lang"])}
                   for p in b["passos"]],
        **({"nota": "Impacto por grupo = contribuição para a variação do indicador; junta o desempenho do grupo "
                    "e a mudança do peso dele no total (efeito mix)."} if b["efeito_mix"] else {}),
        "exibicao": "O bridge já aparece para o usuário junto da sua resposta. Comente os 2 ou 3 fatores "
                    "mais relevantes e a implicação; não repita todos os números.",
    }


# --------------------------------------------------------------------------- #
# HTML (SVG + tabela)
# --------------------------------------------------------------------------- #

_E = _html.escape
COR = {  # tokens do painel com fallback (tema claro) para a página independente
    "pos": "var(--bridge-pos, #2a78d6)", "neg": "var(--bridge-neg, #e34948)", "total": "var(--bridge-total, #898781)",
    "texto": "var(--text-primary, #0b0b0b)", "texto2": "var(--text-secondary, #52514e)",
    "muted": "var(--text-muted, #6f6d68)", "linha": "var(--baseline, #c3c2b7)", "grade": "var(--grid, #e1e0d9)",
}


def _cortar(rotulo: str, limite: int = 19) -> str:
    return rotulo if len(rotulo) <= limite else rotulo[: limite - 1].rstrip() + "…"


def html(b: dict) -> str:
    """Fragmento <figure> com o bridge (cascata horizontal em SVG) e a tabela equivalente, no idioma de `b`.

    Horizontal de propósito: uma linha por fator (nome à esquerda, valor à direita) cabe no
    painel estreito do chat e continua legível em tela larga.
    """
    linhas = [{"rotulo": b["base_label"], "tipo": "total", "de": None, "ate": b["inicio"]}]
    acum = b["inicio"]
    for p in b["passos"]:
        linhas.append({"rotulo": p["rotulo"], "tipo": "passo", "de": acum, "ate": acum + p["valor"], "valor": p["valor"]})
        acum += p["valor"]
    linhas.append({"rotulo": b["atual_label"], "tipo": "total", "de": None, "ate": b["fim"]})

    tx = lambda chave, **kw: i18n.t(chave, b["lang"], **kw)  # noqa: E731
    W, rot_w, val_w, row_h, top = 460, 136, 88, 30, 4
    x0, x1 = rot_w + 8, W - val_w - 10
    H = top + row_h * len(linhas) + 4
    niveis = [x for ln in linhas for x in (ln["de"], ln["ate"]) if x is not None]
    hi, lo = max(niveis), min(niveis)
    span = (hi - lo) or abs(hi) or 1.0
    lo_eixo = lo - span * 0.6
    if lo >= 0 and lo_eixo < 0:
        lo_eixo = 0.0
    hi_eixo = hi + span * 0.04
    x = lambda v: x0 + (x1 - x0) * (v - lo_eixo) / (hi_eixo - lo_eixo)  # noqa: E731

    partes = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="{_E(_titulo(b))}" '
              f'style="display:block;max-width:{W}px;font-family:inherit">']
    partes.append(f'<line x1="{x0}" x2="{x0}" y1="{top}" y2="{H - 4}" style="stroke:{COR["linha"]};stroke-width:1"/>')
    bh = row_h - 10
    for i, ln in enumerate(linhas):
        yc = top + row_h * i + row_h / 2
        if ln["tipo"] == "total":
            xa, xb, cor = x0, x(ln["ate"]), COR["total"]
            valor = fmt_valor(b, ln["ate"])
            dica = f'{ln["rotulo"]}: {valor}'
        else:
            xa, xb = sorted((x(ln["de"]), x(ln["ate"])))
            bom = favoravel(b, ln["valor"])
            cor = COR["pos"] if bom else COR["neg"]
            valor = fmt_impacto(b, ln["valor"])
            dica = f'{ln["rotulo"]}: {valor} ({tx("fx.favoravel" if bom else "fx.desfavoravel")})'
        largura = max(2.0, xb - xa)
        peso = "650" if ln["tipo"] == "total" else "500"
        partes.append(f'<g><title>{_E(dica)}</title>'
                      f'<rect x="{xa:.1f}" y="{yc - bh / 2:.1f}" width="{largura:.1f}" height="{bh}" rx="3" style="fill:{cor}"/>'
                      f'<text x="{rot_w}" y="{yc + 4:.1f}" text-anchor="end" style="font-size:12px;font-weight:{peso};'
                      f'fill:{COR["texto2"] if ln["tipo"] == "passo" else COR["texto"]}">{_E(_cortar(ln["rotulo"]))}</text>'
                      f'<text x="{W - 2}" y="{yc + 4:.1f}" text-anchor="end" style="font-size:12px;font-weight:{"650" if ln["tipo"] == "total" else "600"};'
                      f'fill:{COR["texto"]};font-variant-numeric:tabular-nums">{_E(valor)}</text></g>')
        if i < len(linhas) - 1:                        # conector até a linha seguinte
            xn = x(ln["ate"])
            partes.append(f'<line x1="{xn:.1f}" x2="{xn:.1f}" y1="{yc + bh / 2:.1f}" y2="{yc + row_h - bh / 2:.1f}" '
                          f'style="stroke:{COR["linha"]};stroke-width:1;stroke-dasharray:2 2"/>')
    partes.append("</svg>")

    nota_eixo = tx("bridge.escala", v=fmt_valor(b, lo_eixo)) if lo_eixo > 0 else ""
    nota_moeda = tx("bridge.moeda", m=b["moeda"]["codigo"]) if b["fmt"].startswith("moeda") else ""
    nota_mix = tx("bridge.mix") if b["efeito_mix"] else ""
    linhas_tab = "".join(
        f'<tr><th scope="row">{_E(p["rotulo"])}</th><td class="n">{_E(fmt_impacto(b, p["valor"]))}</td>'
        f'<td>{tx("bridge.favoravel" if favoravel(b, p["valor"]) else "bridge.desfavoravel")}</td></tr>' for p in b["passos"])
    tabela = (f'<details class="bridge-tabela"><summary>{_E(tx("bridge.ver_tabela"))}</summary><table>'
              f'<thead><tr><th scope="col">{_E(tx("bridge.col_fator"))}</th><th scope="col" class="n">{_E(tx("bridge.col_impacto"))}</th>'
              f'<th scope="col">{_E(tx("bridge.col_efeito"))}</th></tr></thead>'
              f'<tbody><tr><th scope="row">{_E(b["base_label"])} ({_E(b["comparacao"])})</th>'
              f'<td class="n">{_E(fmt_valor(b, b["inicio"]))}</td><td>{_E(tx("bridge.partida"))}</td></tr>{linhas_tab}'
              f'<tr><th scope="row">{_E(b["atual_label"])}</th><td class="n">{_E(fmt_valor(b, b["fim"]))}</td>'
              f'<td>{_E(tx("bridge.var_total", v=fmt_impacto(b, b["fim"] - b["inicio"])))}</td></tr></tbody></table></details>')
    legenda = (f'<span style="display:inline-flex;align-items:center;gap:5px"><i style="display:inline-block;width:10px;'
               f'height:10px;border-radius:2px;background:{COR["pos"]}"></i>{_E(tx("bridge.favoravel"))}</span>'
               f'<span style="display:inline-flex;align-items:center;gap:5px"><i style="display:inline-block;width:10px;'
               f'height:10px;border-radius:2px;background:{COR["neg"]}"></i>{_E(tx("bridge.desfavoravel"))}</span>'
               f'<span style="display:inline-flex;align-items:center;gap:5px"><i style="display:inline-block;width:10px;'
               f'height:10px;border-radius:2px;background:{COR["total"]}"></i>{_E(tx("bridge.total"))}</span>')
    return (f'<figure class="bridge" style="margin:0">'
            f'<figcaption style="margin-bottom:6px"><strong style="font-size:14px;color:{COR["texto"]}">{_E(_titulo(b))}</strong>'
            f'<span style="display:block;font-size:12px;color:{COR["texto2"]}">'
            f'{_E(tx("bridge.legenda", pais=b["pais"], q=b["quebra_label"], c=b["comparacao"], v=fmt_impacto(b, b["fim"] - b["inicio"])))}'
            f'</span></figcaption>'
            f'<div style="display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:{COR["texto2"]};margin-bottom:4px">{legenda}</div>'
            + "".join(partes)
            + f'<p style="font-size:11.5px;color:{COR["muted"]};margin:6px 0 0">{_E(nota_eixo + nota_mix + nota_moeda)}</p>'
            + tabela + "</figure>")


def _titulo(b: dict) -> str:
    """O título diz a quebra: dois bridges do mesmo KPI nunca parecem iguais."""
    quebra = (i18n.t("bridge.titulo_fatores", b["lang"]) if b["quebra"] == "fatores"
              else i18n.t("bridge.titulo_por", b["lang"], q=b["quebra_label"]))
    return f"{b['kpi_label']} {quebra}: {b['base_label']} → {b['atual_label']}"


def documento(b: dict) -> str:
    """Página HTML independente (abrir em nova aba / baixar), com tema claro e escuro."""
    return f"""<!doctype html>
<html lang="{i18n.IDIOMAS[b['lang']]['html']}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_E(_titulo(b))} · {_E(b['pais'])}</title>
<style>
:root {{ color-scheme: light; --page:#f9f9f7; --surface-1:#fcfcfb; --text-primary:#0b0b0b; --text-secondary:#52514e;
  --text-muted:#6f6d68; --baseline:#c3c2b7; --grid:#e1e0d9; --border:rgba(11,11,11,.10);
  --bridge-pos:#2a78d6; --bridge-neg:#e34948; --bridge-total:#898781; }}
@media (prefers-color-scheme: dark) {{ :root {{ color-scheme: dark; --page:#0d0d0d; --surface-1:#1a1a19; --text-primary:#f0efec;
  --text-secondary:#c3c2b7; --text-muted:#a3a29b; --baseline:#383835; --grid:#2c2c2a; --border:rgba(255,255,255,.10);
  --bridge-pos:#3987e5; --bridge-neg:#e66767; --bridge-total:#898781; }} }}
body {{ margin:0; background:var(--page); color:var(--text-primary); font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }}
main {{ max-width:760px; margin:32px auto; padding:20px 24px; background:var(--surface-1); border:1px solid var(--border); border-radius:12px; }}
table {{ width:100%; border-collapse:collapse; font-size:13px; margin-top:8px; }}
th, td {{ padding:6px 8px; text-align:left; border-bottom:1px solid var(--border); }}
.n {{ text-align:right; font-variant-numeric:tabular-nums; }}
summary {{ cursor:pointer; font-size:12px; color:var(--text-secondary); margin-top:8px; }}
</style></head><body><main>{html(b)}</main></body></html>"""
