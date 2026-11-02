# Plano de execução — Painel Executivo de Logística

> Documento vivo. Marque `[x]` ao concluir cada item e registre decisões na seção **Diário de decisões**.
> Última revisão: 02/11/2026.

## Objetivo

Levar o painel executivo e o agente de IA para produção na **Vercel**, preparados para muitos usuários
simultâneos, sem consultas desnecessárias ao banco nem chamadas desnecessárias à IA, e com um
**histórico de perguntas e avaliações (0–10)** para medir e melhorar a qualidade das respostas.

---

## Guia para o próximo agente (leia primeiro)

**Próximo passo:** F2 (snapshot versionado). Antes, confirmar com o usuário se a chave da Anthropic já foi rotacionada (F1).
O trabalho está na branch `feat/agente-ia` (ainda não enviada ao GitHub). Não pule fases sem combinar com o usuário. Ele conversa em português; responda em português.

### Mapa do código
| Arquivo | O que faz |
|---|---|
| `app.py` | Entrada local: `uv run app.py` → http://localhost:5000 (escuta em `0.0.0.0` por causa do WSL2 → Windows) |
| `dashboard/__init__.py` | Rotas: `/` (página), `GET /api/painel?periodo&regiao&segmento`, `POST /api/agente` (SSE), `/healthz` |
| `dashboard/data.py` | Carrega a tabela-fato do Supabase (cache em memória, TTL 10 min), calcula KPIs, séries, rankings e insights. `_janela()` define os períodos (só meses fechados) e a comparação é ano contra ano |
| `dashboard/agente.py` | Agente Claude: prompt de sistema com as definições de KPI, ferramentas `executar_sql` (DuckDB) e `resumo_painel`, laço de ferramentas com streaming, conversas em memória |
| `dashboard/static/js/charts.js` | Biblioteca de gráficos em SVG puro (specs da skill dataviz) |
| `dashboard/static/js/dashboard.js` | Filtros, KPIs, insights, gráficos; expõe `window.painelFiltros()` para o agente |
| `dashboard/static/js/agente.js` | Chat lateral: leitura do SSE, markdown (marked + DOMPurify via cdnjs), passos de consulta |
| `dashboard/static/css/dashboard.css` | Tokens claro/escuro da paleta validada + layout + chat |
| `gerar_dados_logistica.py` | Gera e carrega a base sintética (`--recriar` apaga e recarrega as 5 tabelas) |

### Ambiente e segredos
- `.env` (ignorado pelo Git) contém `SUPABASE_DB_URL` (session pooler, porta 5432) e `ANTHROPIC_API_KEY`.
  Carregue com `load_dotenv(".env")` (passe o caminho: `load_dotenv()` sem argumento falha quando o script vem de stdin).
- Dependências via `uv` (`pyproject.toml`): flask, pandas, psycopg, python-dotenv, anthropic **2.3.0**, duckdb **2.0.0**.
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
- Dados vão de dez/2024 a 01/11/2026; novembro/2026 está incompleto e fica fora das comparações.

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
- [ ] **Não** vincular projeto nesta fase (o guia pede para vincular só quando for necessário, na F6).

---

## F1 — Commit do agente e higiene

- [x] Commit do agente de IA: `3ff04e6` na branch `feat/agente-ia`.
- [ ] **Rotacionar a `ANTHROPIC_API_KEY`**: a atual foi exposta em texto puro na conversa.
      Gerar nova chave no Console da Anthropic, revogar a antiga e atualizar o `.env`.
- [x] Criar `.vercelignore` com `.env`, `.venv/`, `__pycache__/`, `.claude/` para nada disso subir no deploy.

---

## F2 — Snapshot versionado + painel pré-calculado

Meta: a carga no banco depende de quantas vezes os dados mudam, não de quantos usuários existem.

- [ ] Script `jobs/gerar_snapshot.py`:
  - lê as 5 tabelas **uma vez**;
  - gera `snapshot.parquet` (ou `.duckdb`) + `versao_dados`;
  - pré-calcula o payload do painel para os **180 recortes** (5 períodos × 6 regiões × 6 segmentos);
  - grava tudo no **Vercel Blob** sob `versoes/<versao_dados>/`;
  - só no fim, troca o ponteiro `versao_atual.json` (troca atômica: ninguém vê versão pela metade).
- [ ] App passa a ler o painel do Blob e serve com `Cache-Control` + `ETag` = versão (CDN da Vercel absorve picos).
- [ ] Agente (`executar_sql`) usa o snapshot da versão atual baixado para `/tmp` da instância.
- [ ] **Gatilhos de atualização:**
  - fim do `gerar_dados_logistica.py` chama o job;
  - **Vercel Cron** periódico verifica se o banco mudou (pela data do pedido mais recente) e só regenera se mudou.
- [ ] Coalescer requisições: requisições idênticas e simultâneas compartilham um único cálculo.

---

## F3 — Q&R de perguntas prováveis

Meta: perguntas comuns respondidas na hora, sem custo de IA, avisando a data dos dados.

### F3.1 Catálogo e fichas
- [ ] `dashboard/catalogo.py` com ~15 perguntas iniciais, cada uma com: `id`, texto canônico, variações,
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
- [ ] O job da F2 calcula as fichas de **todas as perguntas × todos os recortes** (barato, sem IA).

### F3.2 Texto das respostas
- [ ] Texto gerado pela IA **a partir da ficha**:
  - pré-gerado na F2 para as perguntas mais comuns no recorte padrão (`12m`, todas as regiões, todos os segmentos);
  - demais combinações sob demanda, na primeira vez que alguém perguntar, e guardadas até a próxima versão.
- [ ] Validação: todo número citado no texto precisa existir na ficha; se não existir, a resposta não é publicada
      e a pergunta cai no agente completo.

### F3.3 Reconhecimento da pergunta (antes de chamar o agente)
- [ ] Nível 1: botões de sugestão apontam direto para o `id` da pergunta.
- [ ] Nível 2: texto digitado igual a uma pergunta conhecida, depois de normalizado (minúsculas, sem acentos nem pontuação).
- [ ] Nível 3 (depois): Claude Haiku 5.5 tenta encaixar o texto livre numa pergunta do catálogo e extrair o recorte.
      Só usa a resposta pronta com alta confiança; senão, agente completo.
- [ ] Cabeçalho obrigatório da resposta pronta:
      `Respondendo: <pergunta canônica> · <recorte>` / `Dados até <data> · atualizado em <data hora>` /
      botão **"Não era isso? Perguntar ao analista"**.

---

## F4 — Histórico de perguntas e avaliação 0–10

**Decisão: concordo em guardar pergunta + nota**, com as salvaguardas abaixo. Sem esse histórico não há como
saber se as respostas são boas, quais perguntas promover ao catálogo (F3) ou se uma mudança melhorou ou piorou.

### O que guardar
Tabela `agente_interacoes` (toda pergunta, avaliada ou não):
`id`, `criado_em`, `sessao_anonima` (id aleatório do navegador, sem identidade), `pergunta`,
`origem` (`catalogo` | `agente`), `pergunta_catalogo_id` (nullable), `filtros` (jsonb), `versao_dados`,
`modelo`, `duracao_ms`, `n_consultas`, `tokens_entrada`, `tokens_saida`, `resposta` (texto exibido), `erro` (nullable).

Tabela `agente_avaliacoes` (1 por interação; o usuário pode alterar a própria nota):
`interacao_id` (PK/FK), `nota` (smallint, check 0–10), `comentario` (text, nullable, máx. 1.000 caracteres),
`criado_em`, `atualizado_em`.

### Salvaguardas (LGPD e segurança)
- [ ] Nenhum dado de identificação (nome, e-mail, IP). `sessao_anonima` é um UUID gerado no navegador.
- [ ] Aviso visível no chat: *"Perguntas e avaliações são registradas para melhorar o assistente. Não inclua dados pessoais."*
- [ ] Retenção definida (sugestão: 12 meses) com limpeza periódica via job.
- [ ] RLS ligado: só o backend (`service_role`) escreve e lê. Nada exposto à chave pública.
- [ ] Validação no servidor: nota inteira 0–10, comentário ≤ 1.000 caracteres, limite de envios por sessão.

### Interface
- [ ] Abaixo de cada resposta (pronta ou do agente): *"Quanto esta resposta ajudou?"* com escala **0–10**
      (11 botões, rótulos nas pontas "Nada" / "Muito"), operável por teclado.
- [ ] Ao escolher a nota, abre um campo opcional de comentário com botão **Enviar**. Confirmação discreta ("Obrigado!").
- [ ] A nota pode ser trocada enquanto a resposta estiver na tela.

### Uso do histórico
- [ ] Revisão mensal: perguntas frequentes que caíram no agente completo viram candidatas ao catálogo.
- [ ] Respostas com nota ≤ 6 entram numa fila de revisão (texto, ficha, SQL usado).
- [ ] (Depois) Aba "Qualidade do assistente" no painel: nota média, distribuição 0–10 e % catálogo vs. agente.

---

## F5 — Adaptar o app para serverless (Vercel)

- [ ] **Conversas fora da memória:** persistir o histórico do agente (sem perder os blocos de pensamento,
      que precisam ser reenviados como vieram) em Postgres (`agente_conversas`) ou Redis (Upstash, via Vercel Marketplace).
- [ ] **Conexão com o Supabase:** usar o *transaction pooler* (porta 6543) e desligar prepared statements
      no psycopg (`prepare_threshold=None`), porque cada instância serverless abre conexões curtas.
- [ ] **Tempo máximo da função:** o agente leva de 20 a 60 s e responde em streaming (SSE). Configurar `maxDuration`
      do endpoint `/api/agente` e testar o streaming na Vercel.
- [ ] **Tamanho do pacote:** pandas + numpy + duckdb + anthropic precisam caber no limite de função Python da Vercel.
      Medir; se estourar, mover o cálculo pesado para o job da F2 e deixar a função só lendo resultados prontos.
- [ ] Remover dependências de processo longo: `debug=True`, servidor em `0.0.0.0` e cache só em memória (o `app.py` local continua igual).
- [ ] Entrada Flask compatível com a Vercel (exportar `app` WSGI) + `vercel.json` se precisar de rotas ou `maxDuration`.

---

## F6 — Variáveis de ambiente, deploy e verificação na Vercel

- [ ] `vercel link` (cria ou vincula o projeto; só agora, conforme o guia).
- [ ] Variáveis de ambiente (Production e Preview), **sem colar valores em logs ou no Git**:
  - `SUPABASE_DB_URL` (transaction pooler, ver F5);
  - `ANTHROPIC_API_KEY` (a **nova**, rotacionada na F1);
  - `BLOB_READ_WRITE_TOKEN` (Vercel Blob, F2);
  - `CRON_SECRET` (protege o endpoint do Cron, F2);
  - Redis/Upstash, se for a escolha da F5.
- [ ] Deploy de **preview** e testes de fumaça:
  - painel carrega nos 5 períodos, com filtro de região e de segmento;
  - pergunta do catálogo responde na hora, com cabeçalho de versão;
  - pergunta livre aciona o agente e o streaming chega ao navegador;
  - avaliação 0–10 + comentário grava nas tabelas da F4;
  - tema escuro e mobile (390 px) sem rolagem horizontal.
- [ ] Deploy de **produção** só após os testes de preview passarem e o usuário aprovar.

---

## F7 — Depois do lançamento

- [ ] Nível 3 de reconhecimento (Haiku 5.5) — F3.3.
- [ ] Limite de perguntas por sessão e fila com concorrência máxima para o agente.
- [ ] Painel de custo: tokens por pergunta, % de respostas do catálogo, tempo de resposta.
- [ ] Revisar o catálogo mensalmente com base no histórico da F4.

---

## Pendências que dependem do usuário

| # | Pendência | Por quê |
|---|---|---|
| 1 | ~~Login na Vercel e OAuth do MCP (F0)~~ ✅ 02/11 | Só o dono da conta pode autenticar |
| 2 | Rotacionar a chave da Anthropic (F1) | A atual foi exposta na conversa |
| 3 | **Aprovar as migrations no Supabase** (F4, F5) | Na sessão de 02/11, a criação de papel/tabelas foi bloqueada pela proteção do modo automático. Liberar `mcp__supabase__apply_migration` ou aprovar caso a caso |
| 4 | Escolher Postgres ou Redis para as conversas (F5) | Redis exige serviço extra (Upstash); Postgres já existe |
| 5 | Definir prazo de retenção das perguntas e avaliações (F4) | LGPD; sugestão: 12 meses |
| 6 | Aprovar o deploy de produção (F6) | Ação pública |

---

## Diário de decisões

| Data | Decisão | Motivo |
|---|---|---|
| 02/11/2026 | SQL do agente roda em DuckDB local, não no Supabase | Migration de papel só-leitura foi bloqueada; DuckDB somente-leitura sem acesso externo isola o banco |
| 02/11/2026 | Comparações do painel são ano contra ano, só com meses fechados | Sazonalidade forte (Black Friday/Natal) distorce comparação com o período anterior |
| 02/11/2026 | Q&R guarda **números** pré-calculados para todos os recortes; **texto** da IA sob demanda | Gerar 3.600 textos por atualização desperdiça custo; números são baratos e determinísticos |
| 02/11/2026 | Commit do agente numa branch (`feat/agente-ia`), não na `main` | Revisar antes de integrar; deploy da F6 pode usar preview da branch |
| 02/11/2026 | Guardar pergunta + nota 0–10 + comentário, sem identificação | Necessário para medir qualidade e evoluir o catálogo; anonimizado por LGPD |
