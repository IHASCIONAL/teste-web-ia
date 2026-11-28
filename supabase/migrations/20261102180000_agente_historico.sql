-- F4 (histórico de perguntas e avaliação 0–10) + F5 (conversas fora da memória).
-- Acesso: só o backend (papel postgres, que ignora RLS). RLS ligado sem políticas e
-- sem privilégios para anon/authenticated: nada exposto pela chave pública.
-- Retenção: 6 meses (decisão do usuário em 02/11/2026), limpeza diária via pg_cron.

-- Conversas do agente (F5). O histórico é append-only e guarda os blocos de
-- pensamento exatamente como vieram da API (precisam ser reenviados intactos).
create table public.agente_conversas (
  id              uuid primary key default gen_random_uuid(),
  sessao_anonima  uuid not null,
  criado_em       timestamptz not null default now(),
  atualizado_em   timestamptz not null default now(),
  mensagens       jsonb not null default '[]'::jsonb check (jsonb_typeof(mensagens) = 'array'),
  notas           jsonb not null default '[]'::jsonb check (jsonb_typeof(notas) = 'array')
);
comment on table public.agente_conversas is
  'Histórico do agente por conversa (append-only). notas = respostas prontas ainda não vistas pelo agente.';
create index agente_conversas_atualizado_em_idx on public.agente_conversas (atualizado_em);

-- Toda pergunta feita no chat, avaliada ou não (F4).
create table public.agente_interacoes (
  id                    uuid primary key default gen_random_uuid(),
  criado_em             timestamptz not null default now(),
  sessao_anonima        uuid not null,
  conversa_id           uuid references public.agente_conversas (id) on delete set null,
  pergunta              text not null check (char_length(pergunta) between 1 and 4000),
  origem                text not null check (origem in ('catalogo', 'agente')),
  pergunta_catalogo_id  text,
  fonte                 text,          -- catálogo: regra | cache | armazenada | gerada
  filtros               jsonb not null default '{}'::jsonb check (jsonb_typeof(filtros) = 'object'),
  versao_dados          text,
  modelo                text,
  duracao_ms            integer check (duracao_ms >= 0),
  n_consultas           smallint not null default 0 check (n_consultas >= 0),
  tokens_entrada        integer check (tokens_entrada >= 0),
  tokens_saida          integer check (tokens_saida >= 0),
  resposta              text,
  erro                  text,
  constraint agente_interacoes_catalogo_tem_id
    check (origem <> 'catalogo' or pergunta_catalogo_id is not null)
);
comment on table public.agente_interacoes is
  'Perguntas do chat do painel. Sem dados de identificação: sessao_anonima é um UUID gerado no navegador.';
create index agente_interacoes_criado_em_idx on public.agente_interacoes (criado_em);
create index agente_interacoes_sessao_idx on public.agente_interacoes (sessao_anonima, criado_em);
create index agente_interacoes_conversa_idx on public.agente_interacoes (conversa_id);

-- Uma avaliação por interação; a pessoa pode trocar a própria nota.
create table public.agente_avaliacoes (
  interacao_id   uuid primary key references public.agente_interacoes (id) on delete cascade,
  nota           smallint not null check (nota between 0 and 10),
  comentario     text check (char_length(comentario) <= 1000),
  criado_em      timestamptz not null default now(),
  atualizado_em  timestamptz not null default now()
);
create index agente_avaliacoes_atualizado_em_idx on public.agente_avaliacoes (atualizado_em);

alter table public.agente_conversas  enable row level security;
alter table public.agente_interacoes enable row level security;
alter table public.agente_avaliacoes enable row level security;
revoke all on public.agente_conversas, public.agente_interacoes, public.agente_avaliacoes
  from anon, authenticated;

-- Retenção de 6 meses, todo dia às 06:00 UTC (avaliações caem junto, por cascade).
create extension if not exists pg_cron;
select cron.schedule(
  'agente_retencao_6_meses',
  '0 6 * * *',
  $$
    delete from public.agente_interacoes where criado_em < now() - interval '6 months';
    delete from public.agente_conversas  where atualizado_em < now() - interval '6 months';
  $$
);
