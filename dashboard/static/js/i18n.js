/* Idioma da página: textos e formatação. O dicionário vem do servidor (dashboard/i18n.py),
 * embutido no HTML; aqui só há as regras de formatação, iguais às do Python. */
const I18N = (() => {
  const cfg = JSON.parse(document.getElementById("i18n").textContent);

  // texto com {parâmetros}
  function t(chave, params = {}) {
    let s = cfg.t[chave] ?? (chave.startsWith("cat.") ? chave.slice(4) : chave);
    for (const [k, v] of Object.entries(params)) s = s.replaceAll(`{${k}}`, v);
    return s;
  }
  const semZero = (v, c) => { const r = Number(Number(v).toFixed(c)); return r === 0 ? 0 : r; };   // −0 → 0

  // número com separadores do idioma (sem depender do Intl: mesmo resultado que o Python)
  function num(v, casas = 0) {
    const [int, frac] = Math.abs(semZero(v, casas)).toFixed(casas).split(".");
    const agrupado = int.replace(/\B(?=(\d{3})+(?!\d))/g, cfg.mil);
    return `${semZero(v, casas) < 0 ? "-" : ""}${agrupado}${frac ? cfg.dec + frac : ""}`;
  }
  function compacto(v) {
    for (const [lim, suf] of cfg.compacto) {
      if (Math.abs(v) >= lim) return `${num(v / lim, 1)}${cfg.espaco ? " " : ""}${suf}`;
    }
    return num(v, 0);
  }
  const sinal = (v, c) => `${semZero(v, c) < 0 ? "−" : "+"}${num(Math.abs(v), c)}`;

  // "AAAA-MM" → índice de mês
  const idx = (mid) => { const [a, m] = mid.split("-").map(Number); return a * 12 + m - 1; };
  function mesLabel(mid, comAno = true) {
    const i = typeof mid === "number" ? mid : idx(mid);
    const nome = cfg.meses[i % 12];
    return comAno ? cfg.mes_ano.replace("{m}", nome).replace("{a}", String(Math.floor(i / 12)).slice(2)) : nome;
  }
  function janela(ids) {
    if (!ids || !ids.length) return "";
    if (ids.length === 1) return mesLabel(ids[0]);
    const a = idx(ids[0]), b = idx(ids[ids.length - 1]);
    const mesmoAno = Math.floor(a / 12) === Math.floor(b / 12);
    return `${mesLabel(a, !mesmoAno)}–${mesLabel(b)}`;
  }
  // "2026-11-27" ou "2026-11-28T14:57" → data no padrão do idioma
  function data(iso) {
    const [a, m, d] = iso.slice(0, 10).split("-");
    return cfg.data.replace("{d}", d).replace("{m}", m).replace("{a}", a);
  }
  const dataHora = (iso) => `${data(iso)} ${iso.slice(11, 16)}`;

  function formatar(fmt, v, moeda) {
    if (v == null) return "—";
    switch (fmt) {
      case "moeda": return `${v < 0 ? "−" : ""}${moeda.simbolo} ${num(Math.abs(v), moeda.casas)}`;
      case "moeda_compacto": return Math.abs(v) < 1000 ? formatar("moeda", v, moeda) : `${v < 0 ? "−" : ""}${moeda.simbolo} ${compacto(Math.abs(v))}`;
      case "int": return num(v, 0);
      case "pct": return `${num(v * 100, 1)}%`;
      case "nota": return num(v, 2);
      case "dias": return `${num(v, 1)} ${t("ui.dias")}`;
      case "horas": return `${num(v, 1)} h`;
      case "pp": return `${sinal(v * 100, 1)} ${cfg.pp}`;
      default: return String(v);
    }
  }
  // variação vs ano anterior no tipo do KPI (null sem base)
  function delta(k) {
    const d = k.delta;
    if (d == null) return null;
    if (k.delta_tipo === "rel") return `${sinal(d * 100, 1)}%`;
    if (k.delta_tipo === "pp") return `${sinal(d * 100, 1)} ${cfg.pp}`;
    const casas = { nota: 2, int: 0 }[k.fmt] ?? 1;
    return `${sinal(d, casas)}${{ dias: ` ${t("ui.dias")}`, horas: " h" }[k.fmt] || ""}`;
  }
  function deltaNeutro(k) {
    if (k.delta == null) return true;
    if (k.delta_tipo === "abs") return semZero(k.delta, { nota: 2, int: 0 }[k.fmt] ?? 1) === 0;
    return semZero(k.delta * 100, 1) === 0;
  }

  // troca de idioma: recarrega com ?lang= (o servidor lembra a escolha num cookie)
  const sel = document.getElementById("f-idioma");
  if (sel) sel.addEventListener("change", () => {
    const u = new URL(location.href);
    u.searchParams.set("lang", sel.value);
    location.href = u.toString();
  });

  return { lang: cfg.lang, t, num, compacto, mesLabel, janela, data, dataHora, formatar, delta, deltaNeutro };
})();
