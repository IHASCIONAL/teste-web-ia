-- Revisão da qualidade do assistente (F4). Rodar no SQL Editor do Supabase.
-- Tabelas: agente_interacoes (toda pergunta) e agente_avaliacoes (nota 0–10 + comentário).

-- 1. Resumo do mês: volume, % catálogo, nota média e custo em tokens.
select date_trunc('month', i.criado_em)                        as mes,
       count(*)                                                as perguntas,
       round(100.0 * count(*) filter (where i.origem = 'catalogo') / count(*), 1) as pct_catalogo,
       count(a.nota)                                           as avaliadas,
       round(avg(a.nota), 2)                                   as nota_media,
       count(*) filter (where i.erro is not null)              as erros,
       percentile_cont(0.5) within group (order by i.duracao_ms) as mediana_ms,
       sum(i.tokens_entrada)                                   as tokens_entrada,
       sum(i.tokens_saida)                                     as tokens_saida
from public.agente_interacoes i
left join public.agente_avaliacoes a on a.interacao_id = i.id
group by 1 order by 1 desc;

-- 2. Distribuição das notas 0–10 por origem.
select i.origem, a.nota, count(*)
from public.agente_avaliacoes a join public.agente_interacoes i on i.id = a.interacao_id
group by 1, 2 order by 1, 2;

-- 3. Fila de revisão: respostas com nota ≤ 6 (texto, recorte, versão dos dados e comentário).
select a.atualizado_em, a.nota, a.comentario, i.origem, i.pergunta_catalogo_id, i.pergunta,
       i.filtros, i.versao_dados, i.n_consultas, i.resposta
from public.agente_avaliacoes a join public.agente_interacoes i on i.id = a.interacao_id
where a.nota <= 6
order by a.atualizado_em desc;

-- 4. Candidatas ao catálogo: perguntas livres mais repetidas (texto normalizado) nos últimos 30 dias.
select lower(regexp_replace(i.pergunta, '[[:punct:]]', '', 'g')) as pergunta_normalizada,
       count(*) as vezes, round(avg(a.nota), 1) as nota_media
from public.agente_interacoes i
left join public.agente_avaliacoes a on a.interacao_id = i.id
where i.origem = 'agente' and i.criado_em > now() - interval '30 days'
group by 1 having count(*) >= 2
order by vezes desc limit 30;

-- 5. Perguntas do catálogo que caíram no agente (texto recusado pela validação).
select i.pergunta_catalogo_id, count(*) from public.agente_interacoes i
where i.origem = 'agente' and i.fonte = 'encaminhada'
group by 1 order by 2 desc;
