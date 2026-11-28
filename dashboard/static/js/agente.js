/* Chat do agente de IA — painel lateral com streaming via SSE (fetch + ReadableStream). */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const painel = $("#agente"), lista = $("#agente-msgs"), form = $("#agente-form"), campo = $("#agente-input");
  const btnAbrir = $("#agente-abrir"), btnFechar = $("#agente-fechar"), btnNova = $("#agente-nova");
  let conversaId = null, ocupado = false;

  // sessão anônima (F4): UUID aleatório deste navegador, sem nenhuma identidade
  const novoId = () => (crypto.randomUUID ? crypto.randomUUID()
    : "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) =>
        (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16)));
  const sessao = (() => {
    try {
      let s = localStorage.getItem("painel_sessao");
      if (!s) { s = novoId(); localStorage.setItem("painel_sessao", s); }
      return s;
    } catch { return novoId(); }   // sem storage: vale só enquanto a página estiver aberta
  })();

  // perguntas do catálogo (resposta pronta, nível 1: vão com o id) + um exemplo livre para o agente
  let SUGESTOES = [];
  try { SUGESTOES = JSON.parse($("#sugestoes")?.textContent || "[]"); } catch { /* sem sugestões */ }
  SUGESTOES.push({ texto: "Compare a Black Friday de 2025 com a de 2024." });

  // gráfico gerado por uma ferramenta (ex.: bridge): HTML/SVG do servidor, sanitizado de novo aqui
  function visual(d) {
    const card = h("div", "visual");
    const area = h("div", "visual-area");
    if (window.DOMPurify) {
      area.innerHTML = DOMPurify.sanitize(d.html, { USE_PROFILES: { html: true, svg: true } });
    } else {
      area.appendChild(h("p", "muted", "Não foi possível exibir o gráfico aqui. Use \"Abrir em nova aba\"."));
    }
    const acoes = h("div", "visual-acoes");
    const url = URL.createObjectURL(new Blob([d.documento], { type: "text/html" }));
    const abrir = h("a", "btn-ghost", "Abrir em nova aba");
    abrir.href = url; abrir.target = "_blank"; abrir.rel = "noopener";
    const baixar = h("a", "btn-ghost", "Baixar HTML");
    baixar.href = url;
    baixar.download = `${(d.titulo || "grafico").normalize("NFD").replace(/[^\w]+/g, "-").replace(/^-|-$/g, "").toLowerCase()}.html`;
    acoes.append(abrir, baixar);
    card.append(area, acoes);
    return card;
  }

  // markdown seguro: marked + DOMPurify; sem as libs, cai para texto puro
  function renderMarkdown(el, md) {
    if (window.marked && window.DOMPurify) {
      el.innerHTML = DOMPurify.sanitize(marked.parse(md, { breaks: true, gfm: true }));
      el.querySelectorAll("table").forEach((t) => {
        if (!t.parentElement.classList.contains("md-tabela")) {
          const w = document.createElement("div"); w.className = "md-tabela";
          t.replaceWith(w); w.appendChild(t);
        }
      });
    } else el.textContent = md;
  }

  const h = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
  const rolar = () => { lista.scrollTop = lista.scrollHeight; };

  function boasVindas() {
    lista.replaceChildren();
    const w = h("div", "agente-vazio");
    w.append(
      h("p", "agente-vazio-titulo", "Pergunte qualquer coisa sobre a operação"),
      h("p", "muted", "O agente consulta a base dos 5 países (pedidos, entregas, clientes, CDs e transportadoras) e responde com números. Ele considera o país, o mês e a visão que estão na tela."),
    );
    const chips = h("div", "agente-sugestoes");
    SUGESTOES.forEach((s) => {
      const b = h("button", "chip", s.texto); b.type = "button";
      b.addEventListener("click", () => enviar(s.texto, { perguntaId: s.id }));
      chips.appendChild(b);
    });
    w.appendChild(chips);
    lista.appendChild(w);
  }

  function abrir() {
    painel.hidden = false;
    requestAnimationFrame(() => painel.classList.add("aberto"));
    btnAbrir.setAttribute("aria-expanded", "true");
    campo.focus();
  }
  function fechar() {
    painel.classList.remove("aberto");
    btnAbrir.setAttribute("aria-expanded", "false");
    setTimeout(() => { painel.hidden = true; }, 180);
    btnAbrir.focus();
  }
  btnAbrir.addEventListener("click", () => (painel.hidden ? abrir() : fechar()));
  btnFechar.addEventListener("click", fechar);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !painel.hidden) fechar(); });
  btnNova.addEventListener("click", () => { if (!ocupado) { conversaId = null; boasVindas(); campo.focus(); } });

  // ---- envio -------------------------------------------------------------
  form.addEventListener("submit", (e) => { e.preventDefault(); enviar(campo.value); });
  campo.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); enviar(campo.value); }
  });
  campo.addEventListener("input", () => { campo.style.height = "auto"; campo.style.height = `${Math.min(160, campo.scrollHeight)}px`; });

  // cabeçalho obrigatório da resposta pronta (F3.3): o que respondeu e de quando são os dados
  function respostaPronta(resp, corpo, d, textoOriginal) {
    const cab = h("div", "pronta-cab");
    const l1 = h("p", "pronta-resp");
    l1.append(h("span", "pronta-rotulo", "Respondendo: "), h("strong", null, d.pergunta), document.createTextNode(` · ${d.recorte}`));
    cab.append(l1, h("p", "pronta-dados", `Dados até ${d.dados_ate} · atualizado em ${d.atualizado_em}`));
    resp.insertBefore(cab, corpo);
    renderMarkdown(corpo, d.texto);
    const b = h("button", "btn-ghost pronta-agente", "Não era isso? Perguntar ao analista");
    b.type = "button";
    b.addEventListener("click", () => {
      if (ocupado) return;
      b.disabled = true;
      enviar(textoOriginal, { forcar: true });
    });
    resp.appendChild(b);
  }

  // avaliação 0–10 (F4): nota pode ser trocada enquanto a resposta estiver na tela
  function avaliacao(interacaoId) {
    const caixa = h("div", "avaliacao");
    const tituloId = `aval-${interacaoId}`;
    const titulo = h("p", "aval-titulo", "Quanto esta resposta ajudou?"); titulo.id = tituloId;
    const escala = h("div", "aval-escala"); escala.setAttribute("role", "group"); escala.setAttribute("aria-labelledby", tituloId);
    const pontas = h("div", "aval-pontas"); pontas.append(h("span", null, "0 · Nada"), h("span", null, "Muito · 10"));
    const form = h("form", "aval-coment"); form.hidden = true;
    const txt = h("textarea"); txt.maxLength = 1000; txt.rows = 2;
    txt.placeholder = "Comentário (opcional): o que faltou ou sobrou?"; txt.setAttribute("aria-label", "Comentário sobre a resposta");
    const btn = h("button", "btn-ghost", "Enviar"); btn.type = "submit";
    form.append(txt, btn);
    const st = h("p", "aval-status muted"); st.setAttribute("aria-live", "polite");
    let nota = null;

    async function salvar(comComentario) {
      st.textContent = "Salvando…";
      try {
        const r = await fetch("/api/avaliacao", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ interacao_id: interacaoId, sessao_anonima: sessao, nota,
                                 comentario: txt.value.trim() || null }),
        });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.erro || `HTTP ${r.status}`);
        st.textContent = comComentario ? "Obrigado pelo comentário!" : "Obrigado!";
      } catch (e) { st.textContent = `Não foi possível salvar: ${e.message}`; }
    }

    for (let n = 0; n <= 10; n++) {
      const b = h("button", "aval-nota", String(n)); b.type = "button";
      b.setAttribute("aria-pressed", "false");
      b.setAttribute("aria-label", `Nota ${n} de 10`);
      b.addEventListener("click", () => {
        nota = n;
        escala.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
        form.hidden = false;
        salvar(false);
      });
      escala.appendChild(b);
    }
    form.addEventListener("submit", (e) => { e.preventDefault(); if (nota !== null) salvar(true); });
    caixa.append(titulo, escala, pontas, form, st);
    return caixa;
  }

  async function enviar(texto, opcoes = {}) {
    texto = (texto || "").trim();
    if (!texto || ocupado) return;
    ocupado = true;
    form.classList.add("ocupado");
    campo.value = ""; campo.style.height = "auto";
    $(".agente-vazio", lista)?.remove();

    if (opcoes.forcar) lista.appendChild(h("p", "msg-encaminhada muted", "Encaminhado ao analista de IA"));
    else lista.appendChild(h("div", "msg msg-usuario", texto));
    const resp = h("div", "msg msg-agente");
    const atividade = h("div", "atividade");
    const visuais = h("div", "visuais");
    const corpo = h("div", "md");
    const status = h("div", "status-agente");
    status.append(h("span", "pulso"), h("span", null, "Analisando…"));
    resp.append(atividade, visuais, corpo, status);
    lista.appendChild(resp);
    rolar();

    let md = "", agendado = false, interacaoId = null;
    const pintar = () => { agendado = false; renderMarkdown(corpo, md); rolar(); };
    const ferramentas = {};
    // um passo por chamada de ferramenta (criado no início da chamada, completado depois)
    const passo = (d, rotulo) => {
      let item = ferramentas[d.id];
      if (!item) {
        item = h("details", "passo");
        const sum = h("summary");
        sum.append(h("span", "passo-icone", "…"), h("span", "passo-rotulo", ""), h("span", "passo-res", ""));
        item.appendChild(sum);
        atividade.appendChild(item);
        ferramentas[d.id] = item;
      }
      item.querySelector(".passo-rotulo").textContent = rotulo;
      item.querySelector(".passo-rotulo").title = `Ferramenta: ${d.nome}`;
      rolar();
      return item;
    };

    try {
      const filtros = window.painelFiltros ? window.painelFiltros() : {};
      const r = await fetch("/api/agente", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          conversa_id: conversaId, mensagem: texto, filtros,
          pergunta_id: opcoes.perguntaId || null, forcar_agente: !!opcoes.forcar, sessao_anonima: sessao,
        }),
      });
      if (!r.ok || !r.body) {
        const j = await r.json().catch(() => ({}));
        throw new Error(j.erro || `HTTP ${r.status}`);
      }
      const leitor = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await leitor.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const bloco = buf.slice(0, i); buf = buf.slice(i + 2);
          let evento = "message", dados = "";
          for (const linha of bloco.split("\n")) {
            if (linha.startsWith("event: ")) evento = linha.slice(7);
            else if (linha.startsWith("data: ")) dados += linha.slice(6);
          }
          if (!dados) continue;
          const d = JSON.parse(dados);
          if (evento === "inicio") conversaId = d.conversa_id;
          else if (evento === "fim") { if (d.interacao_id) interacaoId = d.interacao_id; }
          else if (evento === "status") { status.hidden = false; status.lastChild.textContent = d.texto; }
          else if (evento === "pronta") { status.hidden = true; respostaPronta(resp, corpo, d, texto); md = null; }
          else if (evento === "texto") {
            md += d.delta;
            status.hidden = true;
            if (!agendado) { agendado = true; requestAnimationFrame(pintar); }
          } else if (evento === "ferramenta_inicio") {
            // o modelo começou a escrever a chamada: o passo aparece já, ainda sem argumentos
            status.hidden = false;
            status.lastChild.textContent = "Preparando consulta…";
            passo(d, d.nome === "executar_sql" ? "Escrevendo consulta SQL…" : "Escolhendo o scorecard…");
          } else if (evento === "ferramenta") {
            status.hidden = false;
            status.lastChild.textContent = "Consultando os dados…";
            const rot = d.objetivo || (d.nome === "executar_sql" ? "Consulta SQL" : "Lendo o scorecard");
            const item = passo(d, rot);
            item.querySelector(".passo-icone").textContent = "◷";
            if (d.sql) { const pre = h("pre"); pre.textContent = d.sql; item.appendChild(pre); }
            else if (d.args) item.appendChild(h("p", "muted", `resumo_painel · ${d.args.pais} · ${d.args.mes || "mês mais recente"} · ${d.args.visao}`));
            rolar();
          } else if (evento === "resultado") {
            const item = ferramentas[d.id];
            if (item) {
              item.querySelector(".passo-icone").textContent = d.erro ? "!" : "✓";
              item.classList.add(d.erro ? "falhou" : "ok");
              item.querySelector(".passo-res").textContent =
                d.erro ? "erro, corrigindo" : d.linhas != null ? `${d.linhas} ${d.linhas === 1 ? "linha" : "linhas"}` : d.recorte || "";
            }
            if (d.erro) { const p = h("p", "muted"); p.textContent = `Erro devolvido ao modelo: ${d.erro}`; item?.appendChild(p); }
            status.lastChild.textContent = "Analisando…";
          } else if (evento === "visual") {
            visuais.appendChild(visual(d));
            rolar();
          } else if (evento === "erro") {
            throw new Error(d.mensagem);
          }
        }
      }
      if (md !== null) pintar();
      if (interacaoId) resp.appendChild(avaliacao(interacaoId));
    } catch (e) {
      const erro = h("div", "msg-erro", e.message || "Falha ao falar com o agente.");
      resp.appendChild(erro);
    } finally {
      status.remove();
      if (!atividade.children.length) atividade.remove();
      if (!visuais.children.length) visuais.remove();
      ocupado = false;
      form.classList.remove("ocupado");
      rolar();
      campo.focus();
    }
  }

  boasVindas();
})();
