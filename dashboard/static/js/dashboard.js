/* Scorecard — busca /api/painel por país × mês × visão e desenha os 20 KPIs.
 * Textos e números no idioma da página (I18N, ver i18n.js); o payload da API é neutro. */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const css = Charts.css;
  const { t } = I18N;
  const h = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };

  // ---- status (cor nunca sozinha: ícone + rótulo) --------------------------
  const STATUS = {
    verde:    { color: "--good",     path: "M8 1.5a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13z", glyph: "✓" },
    amarelo:  { color: "--warning",  path: "M8 1.2l6.8 6.8L8 14.8 1.2 8z", glyph: "!" },
    vermelho: { color: "--critical", path: "M8 1.5a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13z", glyph: "!" },
    sem_meta: { color: "--baseline", path: "M8 1.5a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13z", glyph: "–" },
  };
  function statusIcon(st, size = 14) {
    const s = STATUS[st];
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("width", size); svg.setAttribute("height", size); svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("aria-hidden", "true");
    const p = document.createElementNS(NS, "path");
    p.setAttribute("d", s.path); p.setAttribute("fill", css(s.color));
    const tx = document.createElementNS(NS, "text");
    tx.setAttribute("x", 8); tx.setAttribute("y", 11.6);
    tx.setAttribute("text-anchor", "middle"); tx.setAttribute("font-size", st === "verde" ? 9 : 10);
    tx.setAttribute("font-weight", 700);
    tx.setAttribute("fill", st === "amarelo" ? "#0b0b0b" : "#ffffff");
    tx.textContent = s.glyph;
    svg.append(p, tx);
    return svg;
  }
  function pill(st) {
    const p = h("span", `status-pill st-${st}`);
    p.append(statusIcon(st), document.createTextNode(t(`status.${st}`)));
    return p;
  }
  const contagem = (c) => t("ui.contagem", { v: c.verde, a: c.amarelo, r: c.vermelho });

  // ---- rótulos montados a partir do payload neutro -------------------------
  const nomePais = (id) => t(`pais.${id}`);
  const rotRecorte = (p) => I18N.janela(p.recorte.janela);
  const rotComparacao = (p) => (p.recorte.janela_ant ? `vs ${I18N.janela(p.recorte.janela_ant)}` : null);

  // ---- estado + URL --------------------------------------------------------
  const qs = new URLSearchParams(location.search);
  const state = { pais: qs.get("pais") || "", mes: qs.get("mes") || "", visao: qs.get("visao") || "mes" };
  let payload = null, reqId = 0, modoTabela = false;
  const cache = new Map();                          // recortes já baixados (troca de aba instantânea)
  window.painelFiltros = () => ({ ...state, idioma: I18N.lang });   // o agente de IA usa o recorte e o idioma

  const params = (s, comIdioma = false) => {
    const p = new URLSearchParams();
    for (const k of ["pais", "mes", "visao"]) if (s[k]) p.set(k, s[k]);
    if (comIdioma) p.set("lang", I18N.lang);
    return p;
  };
  const chave = (s) => `${s.pais}|${s.mes}|${s.visao}`;

  async function buscar(s) {
    const k = chave(s);
    if (cache.has(k)) return cache.get(k);
    const r = await fetch(`/api/painel?${params(s)}`);
    const j = await r.json();
    if (!r.ok) throw new Error(j.erro || r.statusText);
    cache.set(chave({ pais: j.recorte.pais, mes: j.recorte.mes, visao: j.recorte.visao }), j);
    return j;
  }

  async function carregar() {
    const id = ++reqId;
    const main = $("#conteudo");
    if (payload) main.classList.add("carregando");   // mantém o quadro anterior
    main.setAttribute("aria-busy", "true");
    try {
      const j = await buscar(state);
      if (id !== reqId) return;
      payload = j;
      Object.assign(state, { pais: j.recorte.pais, mes: j.recorte.mes, visao: j.recorte.visao });
      history.replaceState(null, "", `?${params(state, true)}`);
      $("#erro").hidden = true;
      render();
      preBuscar();
    } catch (e) {
      const box = $("#erro");
      box.textContent = t("ui.erro_carregar", { e: e.message });
      box.hidden = false;
    } finally {
      if (id === reqId) { main.classList.remove("carregando"); main.setAttribute("aria-busy", "false"); }
    }
  }
  // as outras abas do mesmo mês e visão, em segundo plano
  function preBuscar() {
    const ocioso = window.requestIdleCallback || ((f) => setTimeout(f, 300));
    ocioso(() => payload.paises.forEach((p) => {
      if (p.id !== state.pais) buscar({ ...state, pais: p.id }).catch(() => {});
    }));
  }

  // ---- abas de país --------------------------------------------------------
  function renderAbas() {
    const box = $("#abas");
    box.replaceChildren();
    payload.paises.forEach((p) => {
      const b = h("button", "aba");
      b.type = "button"; b.id = `aba-${p.id}`;
      b.setAttribute("role", "tab");
      const sel = p.id === state.pais;
      b.setAttribute("aria-selected", String(sel));
      b.setAttribute("aria-controls", "conteudo");
      b.tabIndex = sel ? 0 : -1;
      b.appendChild(h("span", "aba-nome", nomePais(p.id)));
      const fora = p.resumo.vermelho;
      const badge = h("span", `aba-badge${fora ? "" : " zero"}`);
      if (fora) badge.appendChild(statusIcon("vermelho", 12));
      badge.appendChild(document.createTextNode(t("ui.fora_badge", { n: fora })));
      badge.title = contagem(p.resumo);
      b.appendChild(badge);
      b.addEventListener("click", () => irPara(p.id));
      box.appendChild(b);
    });
    $("#conteudo").setAttribute("aria-labelledby", `aba-${state.pais}`);
    // no celular a faixa de abas rola: mantém a aba ativa visível
    const ativa = $(`#aba-${state.pais}`);
    box.scrollLeft = Math.max(0, ativa.offsetLeft - (box.clientWidth - ativa.offsetWidth) / 2);
  }
  function irPara(pais, foco = false) {
    if (pais === state.pais) return;
    state.pais = pais;
    carregar().then(() => { if (foco) $(`#aba-${pais}`)?.focus(); });
  }
  // setas, Home e End entre as abas (padrão WAI-ARIA)
  $("#abas").addEventListener("keydown", (e) => {
    const ids = payload ? payload.paises.map((p) => p.id) : [];
    const i = ids.indexOf(state.pais);
    let n = null;
    if (e.key === "ArrowRight") n = (i + 1) % ids.length;
    else if (e.key === "ArrowLeft") n = (i - 1 + ids.length) % ids.length;
    else if (e.key === "Home") n = 0;
    else if (e.key === "End") n = ids.length - 1;
    if (n == null) return;
    e.preventDefault();
    irPara(ids[n], true);
  });

  // ---- recorte (mês + visão) ----------------------------------------------
  function renderFiltros() {
    const sel = $("#f-mes");
    if (!sel.options.length) {
      payload.meses.forEach((m) => { const o = h("option", null, I18N.mesLabel(m.id)); o.value = m.id; sel.appendChild(o); });
      sel.addEventListener("change", (e) => { state.mes = e.target.value; carregar(); });
      const seg = $("#f-visao");
      payload.visoes.forEach((v) => {
        const b = h("button", null, t(`visao.${v.id}`));
        b.type = "button"; b.setAttribute("role", "radio"); b.dataset.id = v.id;
        b.addEventListener("click", () => { if (state.visao !== v.id) { state.visao = v.id; carregar(); } });
        seg.appendChild(b);
      });
    }
    sel.value = state.mes;
    [...$("#f-visao").children].forEach((b) => b.setAttribute("aria-checked", String(b.dataset.id === state.visao)));
    const comp = rotComparacao(payload);
    $("#contexto").textContent = comp
      ? t("ui.contexto_var", { pais: nomePais(payload.pais.id), rec: rotRecorte(payload), comp })
      : t("ui.contexto_sem", { pais: nomePais(payload.pais.id), rec: rotRecorte(payload) });
  }

  // ---- resumo das metas ----------------------------------------------------
  function renderResumo() {
    const box = $("#resumo");
    box.replaceChildren();
    const r = payload.resumo;
    const total = r.verde + r.amarelo + r.vermelho + r.sem_meta;
    const titulo = h("div", "resumo-titulo");
    titulo.append(h("h2", null, `${nomePais(payload.pais.id)} · ${rotRecorte(payload)}`),
      h("span", "muted", t("ui.moeda", { visao: t(`visao.${payload.recorte.visao}`), m: payload.pais.moeda.codigo })));
    const lista = h("ul", "resumo-lista");
    for (const st of ["verde", "amarelo", "vermelho", "sem_meta"]) {
      if (st === "sem_meta" && !r.sem_meta) continue;
      const li = h("li");
      li.append(statusIcon(st, 16), h("strong", null, String(r[st])), h("span", null, t(`curto.${st}`)));
      lista.appendChild(li);
    }
    // barra fina sem texto: as contagens ao lado carregam os números
    const barra = h("div", "resumo-barra");
    barra.setAttribute("role", "img");
    barra.setAttribute("aria-label", t("ui.barra_aria", { v: r.verde, t: total, a: r.amarelo, r: r.vermelho }));
    for (const st of ["verde", "amarelo", "vermelho", "sem_meta"]) {
      if (!r[st]) continue;
      const b = h("span");
      b.style.flex = `${r[st]} 1 0`;
      b.style.background = css(STATUS[st].color);
      barra.appendChild(b);
    }
    box.append(titulo, lista, barra);
  }

  // ---- cartões -------------------------------------------------------------
  function linhaMeta(k, moeda) {
    const g = k.meta_crescimento != null ? I18N.num(k.meta_crescimento * 100, 0) : null;
    if (k.meta == null) return g ? t("ui.meta_cresc_sem", { g }) : t("status.sem_meta");
    const v = I18N.formatar(k.fmt, k.meta, moeda);
    return g ? t("ui.meta_cresc", { v, g }) : t("ui.meta", { v });
  }
  function cartao(k) {
    const moeda = payload.pais.moeda;
    const nome = t(`kpi.${k.id}`), ajuda = t(`ajuda.${k.id}`);
    const c = h("article", `card kpi st-${k.status}`);
    const topo = h("div", "kpi-topo");
    const rot = h("h3", "rotulo", nome);
    const info = h("span", "info", "i"); info.title = ajuda; info.setAttribute("aria-label", ajuda); info.setAttribute("role", "img");
    rot.appendChild(info);
    topo.append(rot, pill(k.status));

    const valor = h("div", "valor", I18N.formatar(k.fmt, k.valor, moeda));
    if (k.fmt === "moeda_compacto" && k.valor != null) valor.title = I18N.formatar("moeda", k.valor, moeda);

    const meta = h("div", "kpi-meta", linhaMeta(k, moeda));
    const delta = h("div", "delta");
    const d = I18N.delta(k);
    if (d == null) delta.appendChild(h("span", null, t("ui.sem_base")));
    else {
      const neutro = I18N.deltaNeutro(k);
      const bom = (k.delta > 0) === (k.bom_quando === "up");
      delta.classList.add(neutro ? "neutro" : bom ? "bom" : "ruim");
      delta.append(h("strong", null, `${neutro ? "≈" : k.delta > 0 ? "▲" : "▼"} ${d}`),
        h("span", null, rotComparacao(payload)));
    }
    const spark = h("div", "kpi-spark");
    const rodape = h("div", "kpi-rodape");
    rodape.append(meta, delta);
    c.append(topo, valor, rodape, spark);
    // sparkline depois de entrar no DOM (precisa da largura)
    c._desenhar = () => Charts.sparkline(spark, {
      points: k.spark.map((p) => ({ label: I18N.mesLabel(p.m), v: p.v })),
      ref: k.meta_crescimento != null ? null : k.meta,      // meta relativa muda mês a mês: sem linha
      refLabel: t("ui.meta_curta"), name: nome, fmt: (v) => I18N.formatar(k.fmt, v, moeda),
      semDados: t("ui.sem_dados"),
    });
    return c;
  }

  function renderGrupos() {
    const box = $("#grupos");
    box.replaceChildren();
    const cards = [];
    for (const g of payload.grupos) {
      const sec = h("section", "grupo");
      sec.setAttribute("aria-labelledby", `g-${g.id}`);
      const cab = h("div", "secao-titulo");
      const tt = h("h2", null, t(`grupo.${g.id}`)); tt.id = `g-${g.id}`;
      const cont = { verde: 0, amarelo: 0, vermelho: 0 };
      g.kpis.forEach((k) => { if (k.status in cont) cont[k.status] += 1; });
      cab.append(tt, h("p", "muted", contagem(cont)));
      const grid = h("div", "kpis");
      g.kpis.forEach((k) => { const c = cartao(k); cards.push(c); grid.appendChild(c); });
      sec.append(cab, grid);
      box.appendChild(sec);
    }
    $("#spark-nota")?.remove();
    const nota = h("p", "muted spark-nota", t("ui.spark_nota", { jan: I18N.janela(payload.recorte.spark_janela) }));
    nota.id = "spark-nota";
    box.prepend(nota);
    cards.forEach((c) => c._desenhar());
  }

  function renderTabela() {
    const moeda = payload.pais.moeda;
    const linhas = payload.grupos.flatMap((g) => g.kpis.map((k) => ({ ...k, grupo: t(`grupo.${g.id}`) })));
    Charts.table($("#tabela"), [
      { key: "grupo", label: t("ui.col_grupo") },
      { key: "label", label: t("ui.col_kpi"), header: true, render: (k) => t(`kpi.${k.id}`) },
      { key: "valor", label: t("ui.col_real"), num: true, render: (k) => I18N.formatar(k.fmt, k.valor, moeda) },
      { key: "meta", label: t("ui.col_meta"), num: true, render: (k) => (k.meta == null ? linhaMeta(k, moeda) : I18N.formatar(k.fmt, k.meta, moeda)) },
      { key: "status", label: t("ui.col_status"), render: (k) => {
        const s = h("span", "gap-cell"); s.append(statusIcon(k.status, 13), document.createTextNode(t(`status.${k.status}`))); return s;
      } },
      { key: "ano_anterior", label: t("ui.col_ano_ant"), num: true, render: (k) => I18N.formatar(k.fmt, k.ano_anterior, moeda) },
      { key: "delta", label: t("ui.col_var"), num: true, render: (k) => I18N.delta(k) ?? "—" },
    ], linhas);
  }

  function render() {
    const per = payload.periodo;
    $("#meta-dados").textContent = t("ui.dados_ate", { d: I18N.data(per.dados_ate_iso), h: I18N.dataHora(per.atualizado_iso) });
    renderAbas();
    renderFiltros();
    renderResumo();
    $("#grupos").hidden = modoTabela;
    $("#tabela").hidden = !modoTabela;
    if (modoTabela) renderTabela(); else renderGrupos();
  }

  // ---- alternância de tabela -----------------------------------------------
  $("#btn-tabela").addEventListener("click", (e) => {
    modoTabela = !modoTabela;
    e.currentTarget.setAttribute("aria-pressed", String(modoTabela));
    Charts.hideTip();
    if (payload) render();
  });

  // ---- tema ----------------------------------------------------------------
  const root = () => document.documentElement;
  $("#btn-tema").addEventListener("click", () => {
    const atual = root().dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const novo = atual === "dark" ? "light" : "dark";
    root().dataset.theme = novo;
    try { localStorage.setItem("tema", novo); } catch (e) { /* armazenamento indisponível */ }
    if (payload) render();
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => payload && render());

  // ---- redimensionamento: redesenha as sparklines --------------------------
  let rt, lastW = 0;
  new ResizeObserver(([e]) => {
    const w = Math.round(e.contentRect.width);
    if (!payload || w === lastW || modoTabela) return;
    lastW = w;
    clearTimeout(rt);
    rt = setTimeout(() => { Charts.hideTip(); renderGrupos(); }, 120);
  }).observe($("#conteudo"));

  carregar();
})();
