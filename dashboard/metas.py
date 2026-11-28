"""Metas do scorecard por país e KPI.

Cada meta é uma de:
  ("valor", x)        alvo absoluto na unidade do KPI (frações para %, moeda local para valores);
  ("crescimento", g)  alvo = valor do mesmo recorte no ano anterior × (1 + g). Usado onde o
                      volume tem sazonalidade forte (receita, pedidos): uma meta fixa deixaria
                      novembro sempre verde e janeiro sempre vermelho.

Status (ver `data._status`): verde atinge a meta; amarelo fica dentro da tolerância do KPI
(definida em `data.KPIS`); vermelho fora dela. Sem meta (ou sem ano anterior para metas de
crescimento) o KPI aparece sem status.

Mudou uma meta? Gere uma versão nova do snapshot (`uv run jobs/gerar_snapshot.py`): o status
é calculado no job, não no navegador.
"""

META: dict[str, dict[str, tuple[str, float]]] = {
    "brasil": {
        "receita": ("crescimento", 0.15), "pedidos": ("crescimento", 0.12),
        "ticket": ("valor", 7_800), "cancelamento": ("valor", 0.025),
        "otd": ("valor", 0.88), "otif": ("valor", 0.87),
        "atraso_medio": ("valor", 2.0), "primeira_tentativa": ("valor", 0.95),
        "frete_receita": ("valor", 0.055), "custo_entrega": ("valor", 420),
        "custo_kg": ("valor", 1.20), "custo_pedido": ("valor", 550),
        "nota": ("valor", 4.30), "satisfeitos": ("valor", 0.88),
        "avaria": ("valor", 0.015), "devolucao": ("valor", 0.010),
        "lead_h": ("valor", 16), "despacho_24h": ("valor", 0.78),
        "aderencia_sla": ("valor", 0.0), "transp_abaixo_sla": ("valor", 2),
    },
    "argentina": {
        "receita": ("crescimento", 0.25), "pedidos": ("crescimento", 0.12),
        "ticket": ("valor", 1_350_000), "cancelamento": ("valor", 0.045),
        "otd": ("valor", 0.80), "otif": ("valor", 0.79),
        "atraso_medio": ("valor", 2.0), "primeira_tentativa": ("valor", 0.94),
        "frete_receita": ("valor", 0.075), "custo_entrega": ("valor", 110_000),
        "custo_kg": ("valor", 400), "custo_pedido": ("valor", 130_000),
        "nota": ("valor", 4.25), "satisfeitos": ("valor", 0.85),
        "avaria": ("valor", 0.015), "devolucao": ("valor", 0.008),
        "lead_h": ("valor", 18), "despacho_24h": ("valor", 0.70),
        "aderencia_sla": ("valor", 0.0), "transp_abaixo_sla": ("valor", 2),
    },
    "chile": {
        "receita": ("crescimento", 0.15), "pedidos": ("crescimento", 0.12),
        "ticket": ("valor", 1_650_000), "cancelamento": ("valor", 0.020),
        "otd": ("valor", 0.93), "otif": ("valor", 0.92),
        "atraso_medio": ("valor", 2.0), "primeira_tentativa": ("valor", 0.97),
        "frete_receita": ("valor", 0.055), "custo_entrega": ("valor", 95_000),
        "custo_kg": ("valor", 250), "custo_pedido": ("valor", 110_000),
        "nota": ("valor", 4.40), "satisfeitos": ("valor", 0.92),
        "avaria": ("valor", 0.005), "devolucao": ("valor", 0.003),
        "lead_h": ("valor", 14), "despacho_24h": ("valor", 0.85),
        "aderencia_sla": ("valor", 0.0), "transp_abaixo_sla": ("valor", 1),
    },
    "colombia": {
        "receita": ("crescimento", 0.20), "pedidos": ("crescimento", 0.20),
        "ticket": ("valor", 4_300_000), "cancelamento": ("valor", 0.030),
        "otd": ("valor", 0.85), "otif": ("valor", 0.84),
        "atraso_medio": ("valor", 2.0), "primeira_tentativa": ("valor", 0.93),
        "frete_receita": ("valor", 0.030), "custo_entrega": ("valor", 130_000),
        "custo_kg": ("valor", 470), "custo_pedido": ("valor", 180_000),
        "nota": ("valor", 4.30), "satisfeitos": ("valor", 0.86),
        "avaria": ("valor", 0.010), "devolucao": ("valor", 0.007),
        "lead_h": ("valor", 17), "despacho_24h": ("valor", 0.75),
        "aderencia_sla": ("valor", 0.0), "transp_abaixo_sla": ("valor", 1),
    },
    "mexico": {
        "receita": ("crescimento", 0.30), "pedidos": ("crescimento", 0.25),
        "ticket": ("valor", 28_500), "cancelamento": ("valor", 0.030),
        "otd": ("valor", 0.85), "otif": ("valor", 0.84),
        "atraso_medio": ("valor", 2.0), "primeira_tentativa": ("valor", 0.93),
        "frete_receita": ("valor", 0.040), "custo_entrega": ("valor", 1_050),
        "custo_kg": ("valor", 3.00), "custo_pedido": ("valor", 1_350),
        "nota": ("valor", 4.20), "satisfeitos": ("valor", 0.84),
        "avaria": ("valor", 0.018), "devolucao": ("valor", 0.010),
        "lead_h": ("valor", 17), "despacho_24h": ("valor", 0.75),
        "aderencia_sla": ("valor", 0.0), "transp_abaixo_sla": ("valor", 2),
    },
}
