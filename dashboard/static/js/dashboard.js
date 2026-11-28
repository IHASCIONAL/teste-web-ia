/* Scorecard — busca /api/painel por país × mês × visão e desenha os 20 KPIs. */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const css = Charts.css;
  const h = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };

  // ---- formatação pt-BR ----------------------------------------------------
  const nf = (o) => new Intl.NumberFormat("pt-BR", o);
  const dec = (v, c) => nf({ minimumFractionDigits: c, maximumFractionDigits: c }).format(v);
  const semZero = (v, c) => { const r = Number(v.toFixed(c)); return r === 0 ? 0 : r; };   // −0,0 → +0,0
  const sinal = (v, c) => `${semZero(v, c) >= 0 ? "+" : "−"}${dec(Math.abs(v), c)}`;
  function formatar(fmt, v, moeda) {
    if (v == null) return "—";
    switch (fmt) {
      case "moeda": return `${moeda.simbolo} ${dec(v, moeda.casas)}`;
      case "moeda_compacto": return `${moeda.simbolo} ${nf({ notation: "compact", maximumFractionDigits: 1 }).format(v)}`;
      case "int": return nf({ maximumFractionDigits: 0 }).format(v);
      case "pct": return `${dec(v * 100, 1)}%`;
      case "nota": return dec(v, 2);
      case "dias": return `${dec(v, 1)} dias`;
      case "horas": return `${dec(v, 1)} h`;
      case "pp": return `${sinal(v * 100, 1)} p.p.`;
      default: return String(v);
    }
  }
  function formatarDelta(k) {
    const d = k.delta;
    if (d == null) return null;
    if (k.delta_tipo === "rel") return `${sinal(d * 100, 1)}%`;
    if (k.delta_tipo === "pp") return `${sinal(d * 100, 1)} p.p.`;
    const casas = { nota: 2, int: 0 }[k.fmt] ?? 1;
    return `${sinal(d, casas)}${{ dias: " dias", horas: " h" }[k.fmt] || ""}`;
  }
  // delta neutro quando arredonda para zero na casa exibida
  function deltaNeutro(k) {
    if (k.delta == null) return true;
    if (k.delta_tipo === "abs") return semZero(k.delta, { nota: 2, int: 0 }[k.fmt] ?? 1) === 0;
    return semZero(k.delta * 100, 1) === 0;
  }

  // ---- status (cor nunca sozinha: ícone + rótulo) --------------------------
  const STATUS = {
    verde:    { label: "Na meta",      curto: "na meta",      color: "--good",     path: "M8 1.5a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13z", glyph: "✓" },
    amarelo:  { label: "Atenção",      curto: "em atenção",   color: "--warning",  path: "M8 1.2l6.8 6.8L8 14.8 1.2 8z", glyph: "!" },
    vermelho: { label: "Fora da meta", curto: "fora da meta", color: "--critical", path: "M8 1.5a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13z", glyph: "!" },
    sem_meta: { label: "Sem meta",     curto: "sem meta",     color: "--baseline", path: "M8 1.5a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13z", glyph: "–" },
  };
  function statusIcon(st, size = 14) {
    const s = STATUS[st];
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("width", size); svg.setAttribute("height", size); svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("aria-hidden", "true");
    const p = document.createElementNS(NS, "path");
    p.setAttribute("d", s.path); p.setAttribute("fill", css(s.color));
    const t = document.createElementNS(NS, "text");
    t.setAttribute("x", 8); t.setAttribute("y", 11.6);
    t.setAttribute("text-anchor", "middle"); t.setAttribute("font-size", st === "verde" ? 9 : 10);
    t.setAttribute("font-weight", 700);
    t.setAttribute("fill", st === "amarelo" ? "#0b0b0b" : "#ffffff");
    t.textContent = s.glyph;
    svg.append(p, t);
    return svg;
  }
  function pill(st) {
    const p = h("span", `status-pill st-${st}`);
    p.append(statusIcon(st), document.createTextNode(STATUS[st].label));
    return p;
  }

  // ---- estado + URL --------------------------------------------------------
  const qs = new URLSearchParams(location.search);
  const state = { pais: qs.get("pais") || "", mes: qs.get("mes") || "", visao: qs.get("visao") || "mes" };
  let payload = null, reqId = 0, modoTabela = false;
  const cache = new Map();                          // recortes já baixados (troca de aba instantânea)
  window.painelFiltros = () => ({ ...state });       // o agente de IA usa o recorte da tela

  const params = (s) => {
    const p = new URLSearchParams();
    for (const k of ["pais", "mes", "visao"]) if (s[k]) p.set(k, s[k]);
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
      history.replaceState(null, "", `?${params(state)}`);
      $("#erro").hidden = true;
      render();
      preBuscar();
    } catch (e) {
      const box = $("#erro");
      box.textContent = `Não foi possível carregar os dados: ${e.message}`;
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
      b.appendChild(h("span", "aba-nome", p.nome));
      const fora = p.resumo.vermelho;
      const badge = h("span", `aba-badge${fora ? "" : " zero"}`);
      if (fora) badge.appendChild(statusIcon("vermelho", 12));
      badge.appendChild(document.createTextNode(fora ? `${fora} fora` : "0 fora"));
      badge.title = `${p.resumo.verde} na meta · ${p.resumo.amarelo} em atenção · ${fora} fora da meta`;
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
      payload.meses.forEach((m) => { const o = h("option", null, m.label); o.value = m.id; sel.appendChild(o); });
      sel.addEventListener("change", (e) => { state.mes = e.target.value; carregar(); });
      const seg = $("#f-visao");
      payload.visoes.forEach((v) => {
        const b = h("button", null, v.label);
        b.type = "button"; b.setAttribute("role", "radio"); b.dataset.id = v.id;
        b.addEventListener("click", () => { if (state.visao !== v.id) { state.visao = v.id; carregar(); } });
        seg.appendChild(b);
      });
    }
    sel.value = state.mes;
    [...$("#f-visao").children].forEach((b) => b.setAttribute("aria-checked", String(b.dataset.id === state.visao)));
    const r = payload.recorte;
    $("#contexto").textContent = `${payload.pais.nome} · ${r.label}${r.comparacao ? ` · variações ${r.comparacao}` : " · sem base do ano anterior"}`;
  }

  // ---- resumo das metas ----------------------------------------------------
  function renderResumo() {
    const box = $("#resumo");
    box.replaceChildren();
    const r = payload.resumo;
    const total = r.verde + r.amarelo + r.vermelho + r.sem_meta;
    const titulo = h("div", "resumo-titulo");
    titulo.append(h("h2", null, `${payload.pais.nome} · ${payload.recorte.label}`),
      h("span", "muted", `${payload.recorte.visao_label} · moeda ${payload.pais.moeda.codigo}`));
    const lista = h("ul", "resumo-lista");
    for (const st of ["verde", "amarelo", "vermelho", "sem_meta"]) {
      if (st === "sem_meta" && !r.sem_meta) continue;
      const li = h("li");
      li.append(statusIcon(st, 16), h("strong", null, String(r[st])), h("span", null, STATUS[st].curto));
      lista.appendChild(li);
    }
    // barra fina sem texto: as contagens ao lado carregam os números
    const barra = h("div", "resumo-barra");
    barra.setAttribute("role", "img");
    barra.setAttribute("aria-label", `${r.verde} de ${total} na meta, ${r.amarelo} em atenção, ${r.vermelho} fora da meta`);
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
    if (k.meta == null) return k.meta_regra ? `Meta: ${k.meta_regra}` : "Sem meta";
    return `Meta ${formatar(k.fmt, k.meta, moeda)}${k.meta_regra ? ` (${k.meta_regra})` : ""}`;
  }
  function cartao(k) {
    const moeda = payload.pais.moeda;
    const c = h("article", `card kpi st-${k.status}`);
    const topo = h("div", "kpi-topo");
    const rot = h("h3", "rotulo", k.label);
    const info = h("span", "info", "i"); info.title = k.ajuda; info.setAttribute("aria-label", k.ajuda); info.setAttribute("role", "img");
    rot.appendChild(info);
    topo.append(rot, pill(k.status));

    const valor = h("div", "valor", formatar(k.fmt, k.valor, moeda));
    if (k.fmt === "moeda_compacto" && k.valor != null) valor.title = formatar("moeda", k.valor, moeda);

    const meta = h("div", "kpi-meta", linhaMeta(k, moeda));
    const delta = h("div", "delta");
    const d = formatarDelta(k);
    if (d == null) delta.appendChild(h("span", null, "sem base do ano anterior"));
    else {
      const neutro = deltaNeutro(k);
      const bom = (k.delta > 0) === (k.bom_quando === "up");
      delta.classList.add(neutro ? "neutro" : bom ? "bom" : "ruim");
      delta.append(h("strong", null, `${neutro ? "≈" : k.delta > 0 ? "▲" : "▼"} ${d}`),
        h("span", null, payload.recorte.comparacao));
    }
    const spark = h("div", "kpi-spark");
    const rodape = h("div", "kpi-rodape");
    rodape.append(meta, delta);
    c.append(topo, valor, rodape, spark);
    // sparkline depois de entrar no DOM (precisa da largura)
    c._desenhar = () => Charts.sparkline(spark, {
      points: k.spark.map((p) => ({ label: p.mes, v: p.v })),
      ref: k.meta_regra ? null : k.meta,                // meta relativa muda mês a mês: sem linha
      refLabel: "Meta", name: k.label, fmt: (v) => formatar(k.fmt, v, moeda),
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
      const t = h("h2", null, g.nome); t.id = `g-${g.id}`;
      const cont = { verde: 0, amarelo: 0, vermelho: 0 };
      g.kpis.forEach((k) => { if (k.status in cont) cont[k.status] += 1; });
      cab.append(t, h("p", "muted", `${cont.verde} na meta · ${cont.amarelo} em atenção · ${cont.vermelho} fora da meta`));
      const grid = h("div", "kpis");
      g.kpis.forEach((k) => { const c = cartao(k); cards.push(c); grid.appendChild(c); });
      sec.append(cab, grid);
      box.appendChild(sec);
    }
    $("#spark-nota")?.remove();
    const nota = h("p", "muted spark-nota", `Linha em cada cartão: ${payload.recorte.spark_label}; ponto azul = mês selecionado; tracejado = meta.`);
    nota.id = "spark-nota";
    box.prepend(nota);
    cards.forEach((c) => c._desenhar());
  }

  function renderTabela() {
    const moeda = payload.pais.moeda;
    const linhas = payload.grupos.flatMap((g) => g.kpis.map((k) => ({ ...k, grupo: g.nome })));
    Charts.table($("#tabela"), [
      { key: "grupo", label: "Grupo" },
      { key: "label", label: "KPI", header: true },
      { key: "valor", label: "Real", num: true, render: (k) => formatar(k.fmt, k.valor, moeda) },
      { key: "meta", label: "Meta", num: true, render: (k) => (k.meta == null ? (k.meta_regra || "—") : formatar(k.fmt, k.meta, moeda)) },
      { key: "status", label: "Status", render: (k) => {
        const s = h("span", "gap-cell"); s.append(statusIcon(k.status, 13), document.createTextNode(STATUS[k.status].label)); return s;
      } },
      { key: "ano_anterior", label: "Ano anterior", num: true, render: (k) => formatar(k.fmt, k.ano_anterior, moeda) },
      { key: "delta", label: "Variação", num: true, render: (k) => formatarDelta(k) ?? "—" },
    ], linhas);
  }

  function render() {
    $("#meta-dados").textContent = `Dados até ${payload.periodo.dados_ate} · atualizado ${payload.periodo.atualizado_em}`;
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
