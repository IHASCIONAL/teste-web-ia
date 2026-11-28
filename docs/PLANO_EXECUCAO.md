# Plano de execução — Painel Executivo de Logística

> Documento vivo. Marque `[x]` ao concluir cada item e registre decisões na seção **Diário de decisões**.
> Última revisão: 28/11/2026.

## Objetivo

Levar o painel executivo e o agente de IA para produção na **Vercel**, preparados para muitos usuários
simultâneos, sem consultas desnecessárias ao banco nem chamadas desnecessárias à IA, e com um
**histórico de perguntas e avaliações (0–10)** para medir e melhorar a qualidade das respostas.

---

## Guia para o próximo agente (leia primeiro)

**Próximo passo:** F8 em produção desde 28/11/2026. Conferir a próxima execução do Cron (09:00 UTC): deve responder `publicado: false`. Depois, F7.
**Produção:** https://teste-web-ia.vercel.app (F9, commit `2495f27`, deployment `teste-web-c5hrvh6ip`, snapshot `20261128T192100Z`; branch `feat/agente-ia`, ainda não enviada ao GitHub nem integrada à `main`).
O trabalho está na branch `feat/agente-ia` (ainda não enviada ao GitHub). Projeto Vercel já vinculado (`.vercel/`). Não pule fases sem combinar com o usuário. Ele conversa em português; responda em português.

### Mapa do código
| Arquivo | O que faz |
|---|---|
| `app.py` | Entrada local: `uv run app.py` → http://localhost:5000 (escuta em `0.0.0.0` por causa do WSL2 → Windows) |
| `dashboard/__init__.py` | Rotas: `/` (página), `GET /api/painel` (lê do snapshot, `ETag` + `Cache-Control`), `POST /api/agente` (SSE), `GET /api/cron/snapshot` (protegido por `CRON_SECRET`), `/healthz` (mostra a versão) |
| `dashboard/data.py` | Só calcula: os 20 KPIs (`KPIS`, 5 grupos), países/moedas (`PAISES`), `metricas()` e `scorecards()` (todos os recortes país × mês × visão, com meta, status, ano anterior e sparkline). Só meses fechados; comparação ano contra ano. Formatação pt-BR com moeda local (`formatar`, `formatar_delta`) |
| `dashboard/metas.py` | Metas por país e KPI: `("valor", x)` ou `("crescimento", g)` sobre o ano anterior. Mudou meta → gere snapshot novo |
| `dashboard/snapshot.py` | Layout do snapshot, armazenamento (`ArmazemLocal` em `.snapshot/` ou `ArmazemBlob` privado) e `LEITOR`, que o app usa: ponteiro relido a cada 5 min, pacote em memória por versão, download único (coalescido) |
| `dashboard/gerador.py` | Gera e publica uma versão: uma transação no banco → `painel.json.gz` (180 recortes) + `base.duckdb` → ponteiro por último. `se_mudou=True` compara a assinatura do banco e não publica se nada mudou |
| `jobs/gerar_snapshot.py` | CLI do gerador: `uv run jobs/gerar_snapshot.py [--se-mudou] [--armazem local\|blob]` |
| `dashboard/catalogo.py` | 12 perguntas do catálogo (F8; recebem `Contexto` com as linhas do recorte e os scorecards dos outros países) (id, texto, variações, `destaque`), a função de **ficha** de cada uma (números já formatados em pt-BR; `sem_dados` quando o recorte não responde) e `reconhecer()` (nível 2) |
| `dashboard/respostas.py` | Resposta pronta: memória → Blob (`versoes/<v>/respostas/...`) → Claude a partir da ficha; `numeros_invalidos()` recusa número fora da ficha (1 nova tentativa, depois agente); `pre_gerar()` do recorte padrão |
| `dashboard/conversas.py` | Conversas no Supabase (`agente_conversas`): `abrir()` (1 leitura) e `salvar()` (acrescenta as mensagens novas, mesma regra de serialização do SDK) |
| `dashboard/registro.py` | Grava `agente_interacoes` (toda pergunta) e `agente_avaliacoes` (nota 0–10, só a sessão que perguntou; limite de 100/h por sessão) |
| `supabase/migrations/` | SQL das migrations aplicadas (fonte da verdade do esquema novo) |
| `docs/consultas_qualidade.sql` | Consultas de revisão: resumo mensal, distribuição das notas, fila de nota ≤ 6, candidatas ao catálogo |
| `dashboard/i18n.py` | Idiomas (pt padrão, en, es): fonte única dos textos (`TEXTOS`, chave → pt/en/es) e da formatação (números, compacto, meses, datas). A página recebe `pacote_cliente(lang)` embutido no HTML; `static/js/i18n.js` repete só as regras de formatação. Idioma: `?lang=` > cookie `idioma` > idioma do navegador |
| `dashboard/bridge.py` | Bridge (cascata horizontal) da variação de um KPI vs ano ou mês anterior: `calcular()` decompõe por dimensão (impacto do grupo = N1_g/D1 − N0_g/D0; soma exata) ou volume × ticket (receita); `html()` gera SVG + tabela com tokens `--bridge-pos/neg/total` (azul↔vermelho validados); `documento()` gera a página independente |
| `dashboard/agente.py` | Agente Claude: antes dele, `conversar()` tenta o catálogo (evento SSE `pronta`); prompt de sistema com as definições dos 20 KPIs, laço de ferramentas com streaming. Loga no terminal cada pergunta, iteração e chamada de ferramenta (logger `dashboard`, nível INFO) e emite `ferramenta_inicio` assim que o modelo começa uma chamada |
| `dashboard/ferramentas.py` | Ferramentas do agente no padrão função + `Tool(name, description, parameters, func)` + registro `ALL_TOOLS`: `executar_sql` (DuckDB do snapshot, só leitura), `resumo_painel` (scorecard) e `gerar_bridge` (decomposição + gráfico). Uma ferramenta pode devolver `_visual` (HTML): `executar()` tira do que vai ao modelo e o agente envia ao chat no evento SSE `visual`. Funções validam e levantam `ValueError` com mensagem clara, que volta ao modelo como `is_error`; `executar()` confere o input contra o esquema (eager streaming não valida no servidor) |
| `dashboard/static/js/charts.js` | Biblioteca de gráficos em SVG puro (specs da skill dataviz) |
| `dashboard/static/js/dashboard.js` | Filtros, KPIs, insights, gráficos; expõe `window.painelFiltros()` para o agente |
| `dashboard/static/js/agente.js` | Chat lateral: leitura do SSE, markdown (marked + DOMPurify via cdnjs), passos de consulta |
| `dashboard/static/css/dashboard.css` | Tokens claro/escuro da paleta validada + layout + chat |
| `gerar_dados_logistica.py` | Gera e carrega a base sintética dos 5 países (`PAISES`: CDs, cidades, transportadoras, moeda e perfil de cada país; `--recriar` apaga e recarrega as 5 tabelas) e publica um snapshot no fim (`--sem-snapshot` desliga) |
| `vercel.json` | Cron diário 09:00 UTC → `/api/cron/snapshot` |

### Ambiente e segredos
- `.env` (ignorado pelo Git) contém `SUPABASE_DB_URL` (session pooler, porta 5432) e `ANTHROPIC_API_KEY`.
- `.env.local` (ignorado, gerado por `vercel env pull .env.local --yes`) contém `BLOB_READ_WRITE_TOKEN` da loja
  `painel-snapshot` e um `VERCEL_OIDC_TOKEN` que expira em ~12 h. Com o token presente, app e job usam o Blob;
  `SNAPSHOT_ARMAZEM=local` força a pasta `.snapshot/`.
- Vercel: projeto `teste-web-ia` (`prj_PX8c5nJtlAKtZ3GsuwqlGIvitz0t`), time `team_v7W0bcH4EWPEWAWQthHbFr09`,
  Blob privado `painel-snapshot` em `iad1` (mesma região do Supabase, us-east-1).
  Carregue com `load_dotenv(".env")` (passe o caminho: `load_dotenv()` sem argumento falha quando o script vem de stdin).
- Dependências via `uv` (`pyproject.toml`): flask, pandas, psycopg, python-dotenv, anthropic **2.3.0**, duckdb **2.0.0**, vercel-blob **0.5.0** (`vercel.blob.sync`). Não reinstale o pacote `vercel` inteiro: ele empurra o build para o modo de instalação tardia.
- Vercel CLI 65.9.0 logada como `ihascional`; plugin `vercel@claude-plugins-official` instalado (skills `vercel:*`).

### Skills a carregar antes de cada tipo de tarefa
- Gráficos, cores, KPIs ou layout do painel → `dataviz` (rode `scripts/validate_palette.js` para qualquer paleta nova).
- Qualquer código com a API do Claude → `claude-api` (modelo `claude-opus-5-5`; não "chute" parâmetros do SDK).
- Qualquer mudança no banco → `supabase-postgres-best-practices` (e `supabase` para tarefas da plataforma).
- Vercel → skills `vercel:vercel-functions`, `vercel:env-vars`, `vercel:vercel-storage`, `vercel:deployments-cicd`.

### Como testar
- API: `curl -s "localhost:5000/api/painel?periodo=3m&regiao=Norte"`.
- Agente: `curl -sN -X POST localhost:5000/api/agente -H 'Content-Type: application/json' -d '{"mensagem":"...","filtros":{"periodo":"12m","regiao":"todas","segmento":"todos"}}'`
  (cada chamada custa tokens; use com moderação).
- Visual: Playwright em Python via `uv run --no-project --with playwright`, apontando `executable_path` para
  `~/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome` (o `playwright install` não foi rodado; use esse binário).
  Sempre conferir claro, escuro e 390 px, e verificar `document.documentElement.scrollWidth` (sem rolagem horizontal).

### Armadilhas já encontradas
- **Elemento com `display` próprio anula `hidden`.** O chat invisível bloqueava cliques até ganhar `.agente[hidden] { display: none; }`. Repita a regra em qualquer novo painel.
- **Modo automático bloqueia migrations no Supabase.** Não contornar com psycopg. Peça aprovação ao usuário (pendência #3).
- **Não substituir `.` por `,` numa frase inteira** para formatar números: quebra "p.p." e a pontuação. Formate cada número isoladamente (`_dec`, `_pct`, `_pp` em `data.py`).
- **Claude Opus 5.5:** o pensamento não pode ser desligado; esforço definido explicitamente (`medium`); `tool_choice` forçado dá erro 400.
  Blocos de pensamento precisam voltar intactos no histórico (o histórico só recebe acréscimos, nunca edições).
  `fallbacks="default"` + beta `server-side-fallback-2026-07-01` já foi testado e funciona com o SDK 2.3.0.
- **Ferramentas com `eager_input_streaming`** não são validadas pelo servidor; `_validar()` em `agente.py` faz isso.
- Dados vão de dez/2024 a 01/11/2026; novembro/2026 está incompleto e fica fora das comparações. (Após a F8 ir ao banco: 24 meses até a véspera da carga.)
- **Banco e produção andam juntos.** O Cron de produção regenera o snapshot quando o banco muda, com o código que está no ar. Mudou o formato dos dados? Recarregue o banco, publique o snapshot e faça o deploy no mesmo momento (ou antes da próxima execução do Cron, 09:00 UTC).
- Testar sem banco: `gerador.publicar(armazem, tabelas, fato, assinatura)` aceita tabelas já lidas; dá para gerar a base em memória (`gerar_dados_logistica.gerar`) e rodar o `FACT_SQL` num DuckDB com schema `public`.
- **Painel e agente não leem mais o banco.** Depois de mudar dados ou o cálculo em `data.py`, rode
  `uv run jobs/gerar_snapshot.py` (sem `--se-mudou` quando só o cálculo mudou, porque a assinatura do banco é a mesma).
- **Mudou uma ficha ou pergunta em `catalogo.py`?** Gere uma versão nova (`uv run jobs/gerar_snapshot.py`): fichas e
  textos ficam presos à versão. Cada versão nova custa ~15 chamadas de IA (recorte padrão); `--sem-textos` evita.
- **`vercel build` local ignora o `.vercelignore`** e colocaria `.env`/`.env.local` no pacote. O `excludeFiles` em
  `vercel.json` impede isso; **nunca** use `vercel deploy --prebuilt` sem conferir `filePathMap` em `.vc-config.json`.
- Testar como serverless: suba duas instâncias (`PORT=5000` e `PORT=5001`) e alterne as mensagens da mesma conversa.
- **Gravar segredos na Vercel (`vercel env add`) é bloqueado pelo modo automático.** Gere um script sem segredos
  que leia o `.env` e peça ao usuário para rodá-lo com `!`. Na CLI 65.9 a sintaxe é
  `vercel env add NOME --environment production,preview --sensitive --yes < arquivo` (o formato posicional falha).
- Previews têm Deployment Protection: teste a API com `vercel curl <caminho> --deployment <url> -- <args do curl>`;
  para o navegador, gere link temporário com o MCP `get_access_to_vercel_url` (vale 23 h, qualquer um com a URL acessa).
- **`pkill -f app.py` mata o próprio shell** (o padrão casa com o comando). Use `fuser -k 5000/tcp`.
- SDK Python do Blob: `get_blob` não tem `use_cache`; o ponteiro é gravado com `cache_control_max_age=60`.

---

## Onde estamos (02/11/2026)

- [x] Base sintética de logística no Supabase: 5 tabelas, 30 mil pedidos (`gerar_dados_logistica.py`).
- [x] Painel Flask com KPIs, insights automáticos e 8 gráficos (skill de dataviz). Commit `006e3af`.
- [x] Agente de IA (Claude Opus 5.5) com duas ferramentas:
  - `resumo_painel`: os mesmos números do painel;
  - `executar_sql`: consultas numa cópia DuckDB somente-leitura, sem acesso a arquivos ou rede.
- [x] Chat lateral com streaming, passos de consulta visíveis e filtros da tela como contexto.
- [x] Agente commitado em `3ff04e6` (branch `feat/agente-ia`) (`dashboard/agente.py`, `dashboard/static/js/agente.js`, ajustes de HTML/CSS).

### Estado atual que não escala (e o que resolve)

| Hoje | Problema em escala | Resolvido na fase |
|---|---|---|
| Cada processo copia as 5 tabelas do Supabase a cada 10 min | N servidores × base inteira; na Vercel cada instância fria recarrega tudo | F2 |
| Painel recalculado por requisição (pandas) | Trabalho repetido para os mesmos 180 recortes | F2 |
| Conversas do agente na memória do processo | Na Vercel (serverless) a próxima mensagem cai em outra instância | F5 |
| Toda pergunta aciona o agente completo (20–60 s, custo de IA) | Mil pessoas fazendo a mesma pergunta = mil execuções | F3 |
| Nenhum registro de perguntas ou satisfação | Não há como saber o que melhorar | F4 |

---

## Princípios (valem para todas as fases)

1. **Versão dos dados em tudo.** Cada carga do banco gera um `versao_dados` (ex.: `2026-11-02T13:00`).
   Todo cache (painel, fichas, respostas) tem a versão na chave, e trocar a versão invalida tudo de uma vez.
2. **Número só sai de cálculo determinístico.** A IA escreve o texto, mas os números vêm de SQL/pandas.
   Resposta com número que não existe na ficha não é publicada.
3. **Toda resposta pronta mostra o que respondeu e de quando são os dados.** Sempre com saída para o agente completo.
4. **Segredos só em variáveis de ambiente** (`.env` local, Vercel Env em produção). Nunca no Git.
5. **Mudanças no banco via migration revisada**, aplicadas só com aprovação explícita (ver *Pendências do usuário*).

---

## F0 — Conectar a Vercel ao Claude Code

Fonte: https://vercel.com/get-started.md (seções 1 a 3). Esse guia prepara só a máquina e o agente.
Vincular o projeto, configurar variáveis de ambiente e fazer o deploy ficam na F6.

- [x] **CLI:** instalada `vercel` 65.9.0 (`npm install --global vercel@latest`).
- [x] **Login:** autenticado como `ihascional` (time `ihascionals-projects`, plano **Hobby**).
      Na F5, conferir os limites do Hobby (duração máxima de função, Cron, Blob) antes de fechar a arquitetura.
- [x] **Orientação para o agente:** plugin `vercel@claude-plugins-official` 0.50.0 instalado (escopo usuário,
      `npx plugins add vercel/vercel-plugin --target claude-code`). Exige reiniciar o Claude Code para carregar.
- [x] **MCP:** registrado pelo próprio plugin como `plugin:vercel:vercel` → `https://mcp.vercel.com`.
      Não adicionar outra rota (o guia pede uma só por cliente).
- [x] **Autenticar o MCP:** feito pelo usuário em 02/11/2026.
- [x] **Verificar:** `list_teams` → `ihascionals-projects` (`team_v7W0bcH4EWPEWAWQthHbFr09`); `search_vercel_documentation` responde.
- [ ] Manter confirmação humana para qualquer ação do MCP que altere algo.
- [x] **Não** vincular projeto nesta fase. (Vinculado depois, na F2, porque a loja Blob precisa de um projeto.)

---

## F1 — Commit do agente e higiene

- [x] Commit do agente de IA: `3ff04e6` na branch `feat/agente-ia`.
- [x] ~~Rotacionar a `ANTHROPIC_API_KEY`~~ dispensado pelo usuário em 02/11/2026 (projeto de teste).
- [x] Criar `.vercelignore` com `.env`, `.venv/`, `__pycache__/`, `.claude/` para nada disso subir no deploy.

---

## F2 — Snapshot versionado + painel pré-calculado

Meta: a carga no banco depende de quantas vezes os dados mudam, não de quantos usuários existem.

- [x] Script `jobs/gerar_snapshot.py` (lógica em `dashboard/gerador.py`):
  - lê as 5 tabelas + a tabela-fato **uma vez**, numa transação `repeatable read`;
  - gera `base.duckdb` + `versao_dados` (`AAAAMMDDTHHMMSSZ`, UTC);
  - pré-calcula o payload do painel para os **180 recortes** num único `painel.json.gz` (~430 KB);
  - grava no **Vercel Blob** privado sob `versoes/<versao_dados>/`;
  - por último, troca o ponteiro `versao_atual.json` (manifesto: assinatura do banco, intervalos dos períodos, tamanhos).
  - Medido: ~5–8 s de banco, 44–85 s de cálculo (pandas, 180 recortes), 2,6 MB de `base.duckdb`.
- [x] App lê o painel do snapshot e serve com `Cache-Control: public, max-age=60, s-maxage=300, stale-while-revalidate=3600`
      + `ETag` = versão (304 testado). 1ª requisição de uma instância fria ~1 s (download), depois ~2 ms.
- [x] Agente (`executar_sql`) abre a `base.duckdb` da versão vigente baixada para `/tmp`; reabre quando a versão muda.
      `resumo_painel` lê o mesmo payload do painel.
- [x] **Gatilhos de atualização:**
  - [x] fim do `gerar_dados_logistica.py` publica o snapshot (`--sem-snapshot` desliga);
  - [x] **Vercel Cron** diário (09:00 UTC) → `/api/cron/snapshot`, que só regenera se a assinatura do banco mudou
        (contagens + último pedido + somas de valor e frete). Testado localmente (401 sem segredo; `--se-mudou` em 1,8 s).
  - [ ] Cron só passa a rodar após o deploy (F6) e com `CRON_SECRET` nas variáveis da Vercel.
        Precisa de `maxDuration` ≥ 180 s nessa rota (F5), ou de um cálculo mais rápido.
- [x] Coalescer requisições: 50 requisições simultâneas numa instância fria → 1 download do pacote (testado).
- [ ] (Melhoria) Acelerar o cálculo dos 180 recortes (filtrar por período uma vez, ou agregar em DuckDB) e
      apagar versões antigas do Blob (manter as 3 últimas).

---

## F3 — Q&R de perguntas prováveis

Meta: perguntas comuns respondidas na hora, sem custo de IA, avisando a data dos dados.

### F3.1 Catálogo e fichas
- [x] `dashboard/catalogo.py` com ~15 perguntas iniciais, cada uma com: `id`, texto canônico, variações,
      parâmetros de recorte aceitos e uma função que calcula a **ficha** (números) a partir do snapshot.
      Perguntas iniciais, derivadas do painel:
  - Por que o OTD está abaixo da meta?
  - Qual transportadora mais atrasa?
  - Quais transportadoras estão abaixo do SLA contratado?
  - Quanto o pico de Black Friday e Natal afeta prazo e custo?
  - Qual região tem o pior nível de serviço?
  - Quanto o atraso derruba a nota do cliente?
  - Quais são os principais motivos de atraso?
  - Qual CD é o gargalo de expedição?
  - Em qual segmento o frete pesa mais na receita?
  - Quais clientes mais sofrem com atraso?
  - Como evoluiu a receita?
  - Qual a taxa de avaria e quem causa mais?
  - Quanto custaria mover volume da pior para a melhor transportadora?
  - Como estamos contra o ano anterior?
  - Qual transportadora tem o melhor custo-benefício?
- [x] O job da F2 calcula as fichas de **todas as perguntas × todos os recortes** (barato, sem IA): `fichas.json.gz`, ~160 KB.
      Fichas vêm do payload do painel + da fatia do recorte (`data.fatia`); a tabela-fato ganhou o nome do cliente.

### F3.2 Texto das respostas
- [x] Texto gerado pela IA **a partir da ficha** (`claude-opus-5-5`, esforço `low`, `fallbacks="default"`, sem streaming):
  - pré-gerado pelo job para as **15** perguntas no recorte padrão (`12m`, todas, todos), antes de trocar o ponteiro.
    Medido: 15/15 válidos, ~20 s em paralelo, ~18 mil tokens de entrada + ~6 mil de saída por versão;
  - demais combinações sob demanda (medido: ~5,7 s), gravadas no Blob da versão e na memória (depois: ~3 ms).
- [x] Validação: todo número citado precisa existir na ficha (inteiros 0–12 liberados para contagens/listas).
      Falhou → 1 nova tentativa citando os números errados (histórico append-only) → senão vai ao agente e a falha
      fica na memória para não pagar de novo. Recorte sem dados → frase da ficha, sem IA.

### F3.3 Reconhecimento da pergunta (antes de chamar o agente)
- [x] Nível 1: botões de sugestão (perguntas com `destaque`) enviam o `pergunta_id`.
- [x] Nível 2: texto digitado igual ao canônico ou a uma variação, depois de normalizado (minúsculas, sem acentos nem pontuação).
- [ ] Nível 3 (depois): Claude Haiku 5.5 tenta encaixar o texto livre numa pergunta do catálogo e extrair o recorte.
      Só usa a resposta pronta com alta confiança; senão, agente completo.
- [x] Cabeçalho obrigatório da resposta pronta (testado em claro, escuro e 390 px):
      `Respondendo: <pergunta canônica> · <recorte>` / `Dados até <data> · atualizado em <data hora>` /
      botão **"Não era isso? Perguntar ao analista"** (reenvia com `forcar_agente`).
- [x] A resposta pronta entra como contexto na próxima pergunta livre da mesma conversa (sem turno sintético no histórico).

---

## F4 — Histórico de perguntas e avaliação 0–10

**Decisão: concordo em guardar pergunta + nota**, com as salvaguardas abaixo. Sem esse histórico não há como
saber se as respostas são boas, quais perguntas promover ao catálogo (F3) ou se uma mudança melhorou ou piorou.

Migration `20261102180000_agente_historico` aplicada em 02/11/2026 (também cria `agente_conversas`, da F5).

### O que guardar
Tabela `agente_interacoes` (toda pergunta, avaliada ou não):
`id`, `criado_em`, `sessao_anonima` (id aleatório do navegador, sem identidade), `pergunta`,
`origem` (`catalogo` | `agente`), `pergunta_catalogo_id` (nullable), `filtros` (jsonb), `versao_dados`,
`modelo`, `duracao_ms`, `n_consultas`, `tokens_entrada`, `tokens_saida`, `resposta` (texto exibido), `erro` (nullable).

Tabela `agente_avaliacoes` (1 por interação; o usuário pode alterar a própria nota):
`interacao_id` (PK/FK), `nota` (smallint, check 0–10), `comentario` (text, nullable, máx. 1.000 caracteres),
`criado_em`, `atualizado_em`.

### Salvaguardas (LGPD e segurança)
- [x] Nenhum dado de identificação (nome, e-mail, IP). `sessao_anonima` é um UUID do navegador (`localStorage`).
- [x] Aviso visível no chat: *"Perguntas e avaliações são registradas para melhorar o assistente. Não inclua dados pessoais."*
- [x] Retenção de **6 meses** (decisão do usuário) com `pg_cron` diário às 06:00 UTC (`agente_retencao_6_meses`).
- [x] RLS ligado sem políticas + `revoke` de `anon`/`authenticated`: só o backend (papel `postgres`) lê e escreve.
      O advisor avisa "RLS Enabled No Policy" (INFO): é intencional, igual às 5 tabelas de dados.
- [x] Validação no servidor: nota inteira 0–10 (booleano recusado), comentário ≤ 1.000, ids UUID, só a sessão que
      perguntou avalia (404 para outra), limite de 100 avaliações/hora por sessão (429). Constraints repetem as regras no banco.

### Interface
- [x] Abaixo de cada resposta (pronta ou do agente): *"Quanto esta resposta ajudou?"* com escala **0–10**
      (11 botões com `aria-pressed`, rótulos nas pontas "Nada" / "Muito"), operável por teclado (testado).
- [x] Ao escolher a nota, abre um campo opcional de comentário com botão **Enviar**. Confirmação discreta ("Obrigado!").
- [x] A nota pode ser trocada enquanto a resposta estiver na tela (upsert; `atualizado_em` muda).
- [x] Cada interação grava origem, fonte do catálogo, recorte, versão dos dados, modelo, duração, nº de consultas e tokens.
      Medido: catálogo ~0,5–0,9 s; agente 6,8 s com 1 consulta, ~5,5 mil tokens de entrada.

### Uso do histórico
- [x] Consultas prontas em `docs/consultas_qualidade.sql` (candidatas ao catálogo, fila de nota ≤ 6, resumo mensal).
- [ ] Fazer a revisão mensal de fato (processo do usuário; o SQL usado pelo agente ainda não é gravado, só `n_consultas`).
- [ ] (Depois) Aba "Qualidade do assistente" no painel: nota média, distribuição 0–10 e % catálogo vs. agente.

---

## F5 — Adaptar o app para serverless (Vercel)

- [x] **Conversas fora da memória:** `dashboard/conversas.py` no Supabase (`agente_conversas`). Por turno: 1 leitura
      ao abrir e 1 escrita no fim (mesma conexão do registro da F4, que agora preenche `conversa_id`). Serialização
      igual à do SDK (`model_dump(exclude_unset, mode="json", by_alias, exclude=__api_exclude__)`).
      Testado com **duas instâncias** alternando 3 mensagens: nota do catálogo chegou ao agente na outra instância, e o
      histórico com 3 blocos de pensamento (assinados) voltou do banco e foi aceito pela API.
      Conversa de outra sessão não abre (vira conversa nova).
- [x] **Conexão com o Supabase:** `prepare_threshold=None` em `data.conectar()`. Testado no *transaction pooler* (6543):
      conversa, registro, avaliação e o job de snapshot (transação `repeatable read`) funcionam.
      Na Vercel, `SUPABASE_DB_URL` deve usar a porta **6543** (F6).
- [x] **Tempo máximo da função:** `maxDuration: 300` (máximo do Hobby) para a função única do Flask (`app.py`), o que
      cobre o agente (20–60 s) e o job do Cron (~80 s). Streaming na Vercel: testar na F6 (`supportsResponseStreaming: true` no build).
- [x] **Tamanho do pacote:** `vercel build` local passou (Python 3.12). `pyarrow` (162 MB, sem uso) removido.
  - [x] `vercel` (guarda-chuva: Queue, Sandbox, Workflow, `zstandard`, `cryptography`) trocado por `vercel-blob`
        (feito pelo usuário; o modo automático bloqueia instalar pacote externo). Dependências locais: 461 → 254 MB.
        Com isso o build saiu do modo "optimizing dependencies" (que instalava parte das dependências na partida a frio):
        agora tudo vai empacotado. Conferido: sem `.env*` no pacote.
- [x] `debug=True` e `0.0.0.0` só existem no `if __name__ == "__main__"` do `app.py` (a Vercel importa `app`).
      Caches em memória restantes só guardam dados imutáveis por versão (painel, fichas, textos): seguros em serverless.
- [x] Entrada Flask: `app.py` exporta `app`; `vercel.json` com `maxDuration`, `excludeFiles` e o Cron.
      `excludeFiles` tira `.env*`, `.claude/`, `.snapshot/`, docs, migrations e scripts do pacote (conferido no build).

---

## F6 — Variáveis de ambiente, deploy e verificação na Vercel

- [x] `vercel link`: feito na F2 (projeto `teste-web-ia`), junto com a loja Blob `painel-snapshot` conectada a todos os ambientes.
- [x] Variáveis de ambiente (Production e Preview, tipo *sensitive*), cadastradas pelo usuário via script em 02/11:
  - `SUPABASE_DB_URL` (transaction pooler, porta 6543);
  - `ANTHROPIC_API_KEY`;
  - `BLOB_READ_WRITE_TOKEN` (criada pela conexão da loja Blob, F2);
  - `CRON_SECRET` (gerado aleatoriamente; ninguém precisa conhecer o valor).
- [x] Deploy de **preview** (`teste-web-bjgep7f7e-ihascionals-projects.vercel.app`, commit `9306794`) e testes de fumaça:
  - [x] painel nos 5 períodos, com filtro de região e de segmento: 200 em 0,3–0,8 s; `ETag` = versão; CDN `x-vercel-cache: HIT`;
        recorte inválido 400; `/healthz` lê o ponteiro do Blob;
  - [x] pergunta do catálogo com cabeçalho (pergunta · recorte · dados até · atualizado em); recorte novo (Norte) **gerado
        na Vercel e gravado no Blob** (8,9 s), depois servido como `armazenada` (0,5 s);
  - [x] pergunta livre: SSE chega em etapas (início 1,4 s, consulta 6,8 s, resultado 7,3 s, fim 13,6 s);
  - [x] avaliação 0–10 + comentário gravam no Supabase, com `conversa_id` preenchido;
  - [x] claro 1280 px e escuro 390 px sem rolagem horizontal e sem erros no console;
  - [x] `/api/cron/snapshot` sem segredo → 401. Com segredo: só a Vercel conhece; verificar na 1ª execução em produção.
  - Observação: o texto do agente chega num bloco só no fim (84 pedaços em <0,1 s), **igual no local**. Não é a Vercel;
    a API entrega o texto de uma vez depois do raciocínio. Ver F7.
- [x] Deploy de **produção** aprovado pelo usuário em 02/11/2026: https://teste-web-ia.vercel.app
      (deployment `teste-web-10kxgwkw2`). Domínio público (sem proteção), testado com `curl` direto: página e painel nos
      5 períodos em 0,24–0,39 s, `/healthz` ok, resposta pronta do catálogo, Cron sem segredo → 401.
      Cron registrado: `/api/cron/snapshot` às `0 9 * * *`.
- [ ] Verificar a 1ª execução do Cron (03/11 09:00 UTC): deve responder `publicado: false` (banco sem mudanças).

---

## F7 — Depois do lançamento

- [ ] Nível 3 de reconhecimento (Haiku 5.5) — F3.3.
- [ ] Texto do agente chega de uma vez no fim (visto local e na Vercel). Investigar (ex.: efeito do `fallbacks`, ou
      `thinking.display: "updates"` para mostrar progresso) e melhorar o "Analisando…" enquanto isso.
- [ ] Apagar versões antigas do snapshot no Blob (manter as 3 últimas).
- [ ] Limite de perguntas por sessão e fila com concorrência máxima para o agente.
- [ ] Painel de custo: tokens por pergunta, % de respostas do catálogo, tempo de resposta.
- [ ] Revisar o catálogo mensalmente com base no histórico da F4.

---

## F8 — Scorecard de 20 KPIs × 5 países

Decisões do usuário (28/11/2026): domínio de logística mantido; 20 KPIs em 5 grupos propostos pelo agente e
aprovados; países Brasil (1ª aba) + Argentina, Chile, Colômbia, México, cada um na moeda local; cartão completo
(valor, meta, status, vs. ano anterior, sparkline 12 m); gráficos, insights e filtros região/segmento saem; o
agente continua e o catálogo foi reescrito.

### KPIs (↑ maior é melhor, ↓ menor é melhor)
| Grupo | KPI | Cálculo |
|---|---|---|
| Comercial | Receita ↑ | Σ valor dos pedidos não cancelados (moeda local) |
| | Pedidos ↑ | nº de pedidos não cancelados |
| | Ticket médio ↑ | receita ÷ pedidos |
| | Cancelamento ↓ | cancelados ÷ total de pedidos |
| Nível de serviço | OTD ↑ | entregas no prazo ÷ finalizadas |
| | OTIF ↑ | no prazo **e** sem avaria ÷ finalizadas |
| | Atraso médio ↓ | média de `dias_atraso` das atrasadas |
| | Entrega na 1ª tentativa ↑ | `tentativas_entrega = 1` ÷ finalizadas |
| Custo logístico | Frete sobre receita ↓ | frete ÷ receita |
| | Custo por entrega ↓ | frete ÷ entregas despachadas |
| | Custo por kg ↓ | frete ÷ peso despachado |
| | Custo logístico por pedido ↓ | (frete + custo fixo mensal dos CDs × meses) ÷ pedidos |
| Cliente e qualidade | Nota média ↑ | média de `nota_cliente` (1–5) |
| | Clientes satisfeitos ↑ | notas 4–5 ÷ notas respondidas |
| | Avaria ↓ | entregas com avaria ÷ despachadas |
| | Devolução ↓ | `status_entrega = Devolvido` ÷ finalizadas |
| Operação | Tempo de expedição ↓ | média de horas entre pedido e despacho |
| | Despacho em até 24 h ↑ | despachos ≤ 24 h ÷ despachados |
| | Aderência ao SLA contratado ↑ | OTD − SLA contratado médio ponderado (p.p.) |
| | Transportadoras abaixo do SLA ↓ | nº com 20+ finalizadas e OTD < SLA contratado |

### Feito (28/11/2026)
- [x] Gerador com 5 países (80 mil pedidos, 3.200 clientes, 21 CDs, 33 transportadoras), coluna `pais` em
      `centros_distribuicao`, `transportadoras` e `clientes`. Perfis diferentes: Chile é referência (OTD ~93%),
      México piora com o tempo, Colômbia sofre com endereço/ausente (1ª tentativa ~89%), Argentina cancela mais e
      expede devagar. SLAs contratados ajustados para que só parte das transportadoras fique abaixo.
      Custo fixo dos CDs reduzido para a escala da base (senão o custo por pedido ficava irreal).
- [x] `data.py` reescrito (20 KPIs, recorte país × mês × visão `mes|ytd`, 230 recortes); `metas.py` calibrado
      perto da mediana dos últimos 12 meses (mistura de verde/amarelo/vermelho em cada país).
- [x] Snapshot: chave `pais|mes|visao`; manifesto com `padrao`, `meses` e `paises` (no lugar de `intervalos`);
      `gerador.publicar()` separado da leitura do banco. Cálculo: ~15–20 s (antes 44–85 s); pacote 145 KB.
- [x] Catálogo com 12 perguntas (fora da meta, metas, comparar países, ranking de serviço, vs ano anterior,
      o que piorou, OTD, transportadoras × SLA, custo, cliente, expedição, receita). Pré-geração: só o recorte
      padrão (Brasil, último mês) = 12 chamadas por versão.
- [x] Agente: prompt com os 5 países, moedas e as 20 definições; `resumo_painel(pais, mes, visao)`.
- [x] API `/api/painel?pais=&mes=&visao=` (sem parâmetros = recorte padrão da versão).
- [x] Front: abas de país (teclado: setas/Home/End; contador de KPIs fora da meta), seletor de mês, visão
      Mês/Acumulado no ano, resumo com barra de status, 5 grupos × 4 cartões, sparkline com hover e meta
      tracejada, visão em tabela. Testado em claro/escuro, 1280 e 390 px, sem rolagem horizontal nem erros.
- [x] Testes locais com base gerada em memória (snapshot local, sem tocar o banco nem o Blob): API, tabs,
      tabela, ferramentas do agente, resposta pronta por regra (`sem_dados`) com gravação no Supabase.

### Virada para produção (28/11/2026)
- [x] Commit `bb13176`.
- [x] `ANTHROPIC_API_KEY` trocada na Vercel (Production e Preview) por script sem segredo.
- [x] Preview `teste-web-dntt5tx2m` publicado antes de mexer no banco.
- [x] Banco recarregado pelo usuário (`--recriar --sem-snapshot`; o modo automático bloqueia o `--recriar`):
      21 CDs, 33 transportadoras, 3.200 clientes, 80 mil pedidos, 76.981 entregas.
- [x] Snapshot `20261128T185756Z` no Blob: 230 recortes, 12/12 textos pré-gerados (~19,5 mil tokens de entrada), 42 s.
- [x] Preview testado: API (padrão, país/mês/visão, 400 inválido, Cron 401), resposta pronta armazenada (1,7 s),
      agente com 2 bridges (13 s), página e estáticos.
- [x] Produção (`teste-web-n61c20ptp` → https://teste-web-ia.vercel.app): API 0,2–0,9 s, página em claro 1280 e
      escuro 390 px sem erros nem rolagem horizontal, troca de aba, agente com 2 bridges no chat.

---

## F9 — Idiomas (português, inglês, espanhol)

- [x] Seletor de idioma no topo; troca recarrega com `?lang=` e o servidor lembra num cookie. Sem escolha, segue o navegador.
- [x] Página, chat, mensagens do servidor, bridge e catálogo traduzidos. API do painel continua neutra (ids de mês,
      datas ISO, `meta_crescimento`); a página monta os rótulos. Números no padrão de cada idioma (en 1,234.56 · "pp").
- [x] Fichas do catálogo por idioma (`fichas.json.gz` foi de ~225 KB para ~1,1 MB); textos prontos com o idioma no
      caminho (pt mantém o caminho antigo); só pt é pré-gerado. Agente recebe o idioma no contexto de cada mensagem;
      `gerar_bridge` recebe o idioma pelo `contexto` do `Tool` (não vem do modelo).
- [x] Bridge duplicado: o modelo chamava `gerar_bridge` duas vezes com quebras diferentes e títulos iguais. Prompt pede
      um bridge por resposta, chamada idêntica na mesma resposta é recusada e o título diz a quebra.
- [x] Testado local: en/es em claro/escuro, 1280 e 390 px, sem erros nem texto em português na página em inglês;
      resposta pronta em inglês validada; agente + bridge em espanhol e em inglês.
- [x] Em produção desde 28/11/2026: commit `2495f27`, preview `teste-web-exf2i8oz8` testado (pt/en/es, respostas
      prontas, agente + bridge em inglês), snapshot `20261128T192100Z` (fichas por idioma, 1,1 MB), deployment
      `teste-web-c5hrvh6ip`. Fichas ficam num pacote só (decisão do usuário: não separar por idioma).

## Pendências que dependem do usuário

| # | Pendência | Por quê |
|---|---|---|
| 1 | ~~Login na Vercel e OAuth do MCP (F0)~~ ✅ 02/11 | Só o dono da conta pode autenticar |
| 2 | ~~Rotacionar a chave da Anthropic (F1)~~ dispensado (projeto de teste) | — |
| 3 | ~~Aprovar as migrations no Supabase (F4, F5)~~ ✅ aprovado em 02/11 | Na sessão de 02/11, a criação de papel/tabelas foi bloqueada pela proteção do modo automático. Liberar `mcp__supabase__apply_migration` ou aprovar caso a caso |
| 4 | ~~Escolher Postgres ou Redis para as conversas (F5)~~ ✅ Supabase (Postgres) | Redis exige serviço extra (Upstash); Postgres já existe |
| 5 | ~~Definir prazo de retenção (F4)~~ ✅ 6 meses | LGPD; sugestão: 12 meses |
| 6 | ~~Aprovar o deploy de produção (F6)~~ ✅ 02/11 | Ação pública |

---

## Diário de decisões

| Data | Decisão | Motivo |
|---|---|---|
| 02/11/2026 | SQL do agente roda em DuckDB local, não no Supabase | Migration de papel só-leitura foi bloqueada; DuckDB somente-leitura sem acesso externo isola o banco |
| 02/11/2026 | Comparações do painel são ano contra ano, só com meses fechados | Sazonalidade forte (Black Friday/Natal) distorce comparação com o período anterior |
| 02/11/2026 | Q&R guarda **números** pré-calculados para todos os recortes; **texto** da IA sob demanda | Gerar 3.600 textos por atualização desperdiça custo; números são baratos e determinísticos |
| 02/11/2026 | Commit do agente numa branch (`feat/agente-ia`), não na `main` | Revisar antes de integrar; deploy da F6 pode usar preview da branch |
| 02/11/2026 | Chave da Anthropic não será rotacionada | Usuário: projeto de teste |
| 02/11/2026 | Snapshot = 1 pacote gzip com os 180 recortes + 1 `base.duckdb` por versão (não 180 arquivos) | Poucas operações no Blob (franquia do Hobby); o app baixa uma vez por versão e serve da memória |
| 02/11/2026 | Ponteiro relido só sob demanda, no máximo a cada 5 min | Instância ociosa não gasta operação; versão nova aparece em até ~5 min (+ cache da CDN) |
| 02/11/2026 | Assinatura do banco = contagens + último pedido + somas, numa transação | "Data do pedido mais recente" sozinha não detecta correções em pedidos antigos |
| 02/11/2026 | `vercel link` antecipado da F6 para a F2 | A loja Blob precisa de projeto conectado para ter credenciais (OIDC/token) |
| 02/11/2026 | Cron diário | Plano Hobby; os dados mudam por carga, não continuamente |
| 02/11/2026 | Fichas com números já formatados; validação por igualdade de texto dos números | Regra simples e verificável: o modelo copia, não calcula. Arredondar ("81%") é recusado de propósito |
| 02/11/2026 | Catálogo responde pelo mesmo endpoint SSE do agente (evento `pronta`) | Um caminho só no front; queda para o agente é transparente |
| 02/11/2026 | Texto pronto usa Opus 5.5 com esforço `low` | Padrão do projeto; tarefa simples; 7,5 s e válido na 1ª tentativa no teste |
| 02/11/2026 | Retenção de 6 meses, via `pg_cron` no próprio banco | Decisão do usuário; não depende do deploy nem do Cron da Vercel |
| 02/11/2026 | Conversas do agente no Supabase (`agente_conversas`, jsonb append-only) | Decisão do usuário; evita serviço extra (Redis) |
| 02/11/2026 | Ids `uuid` aleatórios (v4) nas tabelas novas | Ids vão ao navegador e não podem ser adivinháveis; PG 17 não tem `uuidv7()` e o volume é pequeno |
| 02/11/2026 | Interação gravada no fim do stream; `interacao_id` só no evento `fim` | Avaliação só existe para o que foi gravado; falha no registro não derruba a resposta |
| 02/11/2026 | Uma função só (Flask) com `maxDuration` 300 s | Hobby: 300 s é o máximo; cobre agente e Cron sem dividir o app |
| 02/11/2026 | `excludeFiles` explícito para `.env*` | O build local não respeita o `.vercelignore`; defesa em profundidade contra vazar segredos |
| 02/11/2026 | Produção publicada sem limite de perguntas por sessão | Aprovado pelo usuário; limite e fila ficam na F7 |
| 02/11/2026 | Guardar pergunta + nota 0–10 + comentário, sem identificação | Necessário para medir qualidade e evoluir o catálogo; anonimizado por LGPD |
