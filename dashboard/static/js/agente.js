/* Chat do agente de IA — painel lateral com streaming via SSE (fetch + ReadableStream). */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const painel = $("#agente"), lista = $("#agente-msgs"), form = $("#agente-form"), campo = $("#agente-input");
  const btnAbrir = $("#agente-abrir"), btnFechar = $("#agente-fechar"), btnNova = $("#agente-nova");
  let conversaId = null, ocupado = false;

  // perguntas do catálogo (resposta pronta, nível 1: vão com o id) + um exemplo livre para o agente
  let SUGESTOES = [];
  try { SUGESTOES = JSON.parse($("#sugestoes")?.textContent || "[]"); } catch { /* sem sugestões */ }
  SUGESTOES.push({ texto: "Compare a Black Friday de 2025 com a de 2024." });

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
      h("p", "muted", "O agente consulta a base de pedidos, entregas, clientes, CDs e transportadoras e responde com números. Ele considera os filtros que estão na tela."),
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
    const corpo = h("div", "md");
    const status = h("div", "status-agente");
    status.append(h("span", "pulso"), h("span", null, "Analisando…"));
    resp.append(atividade, corpo, status);
    lista.appendChild(resp);
    rolar();

    let md = "", agendado = false;
    const pintar = () => { agendado = false; renderMarkdown(corpo, md); rolar(); };
    const ferramentas = {};

    try {
      const filtros = window.painelFiltros ? window.painelFiltros() : {};
      const r = await fetch("/api/agente", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          conversa_id: conversaId, mensagem: texto, filtros,
          pergunta_id: opcoes.perguntaId || null, forcar_agente: !!opcoes.forcar,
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
          else if (evento === "status") { status.hidden = false; status.lastChild.textContent = d.texto; }
          else if (evento === "pronta") { status.hidden = true; respostaPronta(resp, corpo, d, texto); md = null; }
          else if (evento === "texto") {
            md += d.delta;
            status.hidden = true;
            if (!agendado) { agendado = true; requestAnimationFrame(pintar); }
          } else if (evento === "ferramenta") {
            status.hidden = false;
            status.lastChild.textContent = "Consultando os dados…";
            const item = h("details", "passo");
            const sum = h("summary");
            const rot = d.nome === "executar_sql" ? (d.objetivo || "Consulta SQL") : "Lendo os números do painel";
            sum.append(h("span", "passo-icone", "◷"), h("span", "passo-rotulo", rot), h("span", "passo-res", ""));
            item.appendChild(sum);
            if (d.sql) { const pre = h("pre"); pre.textContent = d.sql; item.appendChild(pre); }
            else if (d.args) item.appendChild(h("p", "muted", `Recorte: ${d.args.periodo} · ${d.args.regiao} · ${d.args.segmento}`));
            atividade.appendChild(item);
            ferramentas[d.id] = item;
            rolar();
          } else if (evento === "resultado") {
            const item = ferramentas[d.id];
            if (item) {
              item.querySelector(".passo-icone").textContent = d.erro ? "!" : "✓";
              item.classList.add(d.erro ? "falhou" : "ok");
              item.querySelector(".passo-res").textContent =
                d.erro ? "erro, ajustando" : d.linhas != null ? `${d.linhas} ${d.linhas === 1 ? "linha" : "linhas"}` : d.recorte || "";
            }
            status.lastChild.textContent = "Analisando…";
          } else if (evento === "erro") {
            throw new Error(d.mensagem);
          }
        }
      }
      if (md !== null) pintar();
    } catch (e) {
      const erro = h("div", "msg-erro", e.message || "Falha ao falar com o agente.");
      resp.appendChild(erro);
    } finally {
      status.remove();
      if (!atividade.children.length) atividade.remove();
      ocupado = false;
      form.classList.remove("ocupado");
      rolar();
      campo.focus();
    }
  }

  boasVindas();
})();
