#!/usr/bin/env python3
"""
Gera uma base sintética de logística em 5 países (5 tabelas relacionadas) e grava no Supabase.

Países: Brasil, Argentina, Chile, Colômbia e México. Cada país tem CDs, cidades,
transportadoras locais e moeda própria (valores monetários na moeda local:
BRL, ARS, CLP, COP, MXN). A coluna `pais` em centros_distribuicao, transportadoras
e clientes identifica o país; um pedido é sempre atendido dentro do país do cliente.

Tabelas:
    centros_distribuicao  -> CDs da operação (país, capacidade, custo fixo)
    transportadoras       -> parceiros de frete (país, modal, SLA contratado, custo/km)
    clientes              -> carteira de clientes (país, segmento, cidade, região)
    pedidos               -> pedidos (cliente x CD, valor, peso, canal, prioridade)
    entregas              -> execução do frete (prazos, atrasos, custo, avaria, nota)

Relacionamentos:
    pedidos.cliente_id        -> clientes.id
    pedidos.cd_id             -> centros_distribuicao.id
    entregas.pedido_id        -> pedidos.id  (1:1, pedidos cancelados não têm entrega)
    entregas.transportadora_id-> transportadoras.id

Os dados não são uniformes de propósito: há sazonalidade (Black Friday, Natal),
crescimento mês a mês, transportadoras que entregam abaixo do SLA contratado, CDs
com expedição mais lenta, atrasos que derrubam a nota do cliente e perfis diferentes
por país (Chile é a referência de serviço; México piora ao longo do tempo; Colômbia
sofre com endereço e destinatário ausente; Argentina tem mais cancelamento e
expedição lenta).

Uso:
    uv sync
    # preencha SUPABASE_DB_URL no .env
    uv run gerar_dados_logistica.py                # cria tabelas e carrega
    uv run gerar_dados_logistica.py --recriar      # apaga e recria as 5 tabelas
    uv run gerar_dados_logistica.py --dry-run      # só gera e mostra o resumo
"""

from __future__ import annotations

import argparse
import math
import os
import random
import sys
from datetime import date, datetime, timedelta, time

# --------------------------------------------------------------------------- #
# Dados de referência
# --------------------------------------------------------------------------- #

# CDs: (nome, cidade, uf, regiao, lat, lon, capacidade_m3, custo_fixo_mensal_brl, eficiencia)
#   eficiencia: 1.0 = expedição no prazo; valores menores = CD mais lento.
#   custo_fixo_mensal em BRL (convertido pela taxa `fx` do país) e proporcional ao
#   volume desta base sintética.
# Transportadoras: (nome, modal, sla_contratado_pct, custo_fixo_envio, custo_km, custo_kg,
#                   confiabilidade_real, taxa_avaria) — custos em BRL, convertidos por `fx`.
#   confiabilidade_real é "escondida": não vai para o banco. A análise deve revelar
#   a diferença entre o SLA contratado e o que de fato foi entregue.
# Cidades: (cidade, uf, regiao, lat, lon, peso_demanda)
# Perfil (multiplicadores sobre o comportamento do Brasil):
#   cancelamento     taxa de pedidos cancelados
#   falha            multiplica a probabilidade de atraso
#   tendencia        variação da probabilidade de atraso do início ao fim do histórico
#   eficiencia       multiplica a eficiência dos CDs
#   avaria           multiplica a taxa de avaria
#   endereco         multiplica o peso dos motivos "ausente" e "endereço incorreto"
#   custo_frete      multiplica o custo do frete
#   ticket           multiplica o ticket médio dos segmentos
#   crescimento      crescimento mensal da demanda
#   regioes_dificeis regiões de acesso difícil (mais atraso)
PAISES = {
    "Brasil": {
        "moeda": "BRL", "fx": 1.0, "participacao": 0.375,
        "perfil": dict(cancelamento=0.025, falha=1.0, tendencia=-0.30, eficiencia=1.0, avaria=1.0,
                       endereco=1.0, custo_frete=1.0, ticket=1.0, crescimento=1.016,
                       regioes_dificeis={"Norte"}),
        "cds": [
            ("CD Cajamar", "Cajamar", "SP", "Sudeste", -23.356, -46.877, 120_000, 46_000, 1.00),
            ("CD Duque de Caxias", "Duque de Caxias", "RJ", "Sudeste", -22.786, -43.311, 70_000, 29_000, 0.90),
            ("CD Contagem", "Contagem", "MG", "Sudeste", -19.932, -44.054, 60_000, 22_000, 0.95),
            ("CD São José dos Pinhais", "São José dos Pinhais", "PR", "Sul", -25.535, -49.206, 50_000, 19_000, 0.97),
            ("CD Canoas", "Canoas", "RS", "Sul", -29.917, -51.183, 35_000, 13_500, 0.93),
            ("CD Jaboatão", "Jaboatão dos Guararapes", "PE", "Nordeste", -8.113, -35.015, 45_000, 15_000, 0.82),
            ("CD Camaçari", "Camaçari", "BA", "Nordeste", -12.698, -38.324, 30_000, 10_500, 0.86),
            ("CD Anápolis", "Anápolis", "GO", "Centro-Oeste", -16.328, -48.953, 40_000, 13_000, 0.91),
        ],
        "transportadoras": [
            ("RotaSul Cargas", "Rodoviário", 85.0, 18.0, 0.42, 0.00, 0.93, 0.010),
            ("Expresso Horizonte", "Rodoviário", 85.0, 16.0, 0.38, 0.00, 0.84, 0.022),
            ("TransBrasil Log", "Rodoviário", 82.0, 14.0, 0.33, 0.00, 0.80, 0.030),
            ("Via Norte Transportes", "Rodoviário", 80.0, 15.0, 0.36, 0.00, 0.78, 0.018),
            ("Carga Certa", "Rodoviário", 85.0, 20.0, 0.47, 0.00, 0.95, 0.008),
            ("FlashLog Express", "Rodoviário Expresso", 88.0, 28.0, 0.62, 0.00, 0.92, 0.012),
            ("Pronto Entrega", "Rodoviário Expresso", 88.0, 25.0, 0.58, 0.00, 0.86, 0.015),
            ("AeroCargo Brasil", "Aéreo", 92.0, 45.0, 0.00, 6.80, 0.95, 0.006),
            ("JetFrete", "Aéreo", 92.0, 40.0, 0.00, 6.10, 0.89, 0.009),
            ("Última Milha Urbana", "Rodoviário", 82.0, 12.0, 0.55, 0.00, 0.88, 0.014),
        ],
        "ultima_milha": "Última Milha Urbana",
        "cidades": [
            ("São Paulo", "SP", "Sudeste", -23.550, -46.633, 120), ("Campinas", "SP", "Sudeste", -22.906, -47.061, 18),
            ("Ribeirão Preto", "SP", "Sudeste", -21.177, -47.810, 10), ("Sorocaba", "SP", "Sudeste", -23.502, -47.458, 9),
            ("São José dos Campos", "SP", "Sudeste", -23.179, -45.887, 9), ("Santos", "SP", "Sudeste", -23.961, -46.333, 7),
            ("Rio de Janeiro", "RJ", "Sudeste", -22.907, -43.173, 60), ("Niterói", "RJ", "Sudeste", -22.883, -43.104, 8),
            ("Belo Horizonte", "MG", "Sudeste", -19.917, -43.934, 30), ("Uberlândia", "MG", "Sudeste", -18.919, -48.277, 9),
            ("Juiz de Fora", "MG", "Sudeste", -21.764, -43.350, 6), ("Vitória", "ES", "Sudeste", -20.315, -40.312, 10),
            ("Curitiba", "PR", "Sul", -25.429, -49.271, 22), ("Londrina", "PR", "Sul", -23.310, -51.163, 7),
            ("Maringá", "PR", "Sul", -23.420, -51.933, 6), ("Porto Alegre", "RS", "Sul", -30.034, -51.217, 20),
            ("Caxias do Sul", "RS", "Sul", -29.168, -51.179, 6), ("Florianópolis", "SC", "Sul", -27.595, -48.548, 10),
            ("Joinville", "SC", "Sul", -26.304, -48.846, 8), ("Blumenau", "SC", "Sul", -26.919, -49.066, 5),
            ("Recife", "PE", "Nordeste", -8.047, -34.877, 18), ("Salvador", "BA", "Nordeste", -12.971, -38.501, 20),
            ("Fortaleza", "CE", "Nordeste", -3.732, -38.527, 19), ("Natal", "RN", "Nordeste", -5.794, -35.211, 8),
            ("João Pessoa", "PB", "Nordeste", -7.115, -34.861, 7), ("Maceió", "AL", "Nordeste", -9.666, -35.735, 7),
            ("Aracaju", "SE", "Nordeste", -10.947, -37.073, 5), ("Teresina", "PI", "Nordeste", -5.089, -42.802, 6),
            ("São Luís", "MA", "Nordeste", -2.530, -44.303, 7), ("Feira de Santana", "BA", "Nordeste", -12.267, -38.967, 4),
            ("Goiânia", "GO", "Centro-Oeste", -16.686, -49.264, 16), ("Brasília", "DF", "Centro-Oeste", -15.794, -47.882, 26),
            ("Campo Grande", "MS", "Centro-Oeste", -20.469, -54.620, 7), ("Cuiabá", "MT", "Centro-Oeste", -15.601, -56.097, 7),
            ("Manaus", "AM", "Norte", -3.119, -60.021, 12), ("Belém", "PA", "Norte", -1.455, -48.502, 11),
            ("Porto Velho", "RO", "Norte", -8.761, -63.903, 4), ("Palmas", "TO", "Norte", -10.184, -48.333, 3),
            ("Macapá", "AP", "Norte", 0.034, -51.069, 2), ("Rio Branco", "AC", "Norte", -9.975, -67.824, 2),
        ],
    },
    "Argentina": {
        "moeda": "ARS", "fx": 230.0, "participacao": 0.15,
        "perfil": dict(cancelamento=0.055, falha=1.15, tendencia=-0.10, eficiencia=0.82, avaria=1.1,
                       endereco=1.0, custo_frete=1.30, ticket=0.9, crescimento=1.010,
                       regioes_dificeis={"Patagonia"}),
        "cds": [
            ("CD Ezeiza", "Ezeiza", "BA", "AMBA", -34.853, -58.523, 60_000, 26_000, 0.88),
            ("CD Córdoba", "Córdoba", "CB", "Pampeana", -31.420, -64.188, 25_000, 11_000, 0.80),
            ("CD Rosario", "Rosario", "SF", "Pampeana", -32.947, -60.639, 20_000, 9_000, 0.92),
        ],
        "transportadoras": [
            ("Transportes del Plata", "Rodoviário", 62.0, 17.0, 0.40, 0.00, 0.86, 0.016),
            ("Ruta 40 Logística", "Rodoviário", 70.0, 15.0, 0.35, 0.00, 0.79, 0.024),
            ("Pampa Cargas", "Rodoviário", 70.0, 19.0, 0.44, 0.00, 0.92, 0.010),
            ("Expreso Rioplatense", "Rodoviário Expresso", 85.0, 27.0, 0.60, 0.00, 0.88, 0.013),
            ("AeroSur Cargas", "Aéreo", 90.0, 44.0, 0.00, 6.50, 0.93, 0.007),
            ("Entregas Porteñas", "Rodoviário", 72.0, 12.0, 0.52, 0.00, 0.85, 0.015),
        ],
        "ultima_milha": "Entregas Porteñas",
        "cidades": [
            ("Buenos Aires", "CA", "AMBA", -34.604, -58.382, 60), ("La Plata", "BA", "AMBA", -34.921, -57.955, 8),
            ("Quilmes", "BA", "AMBA", -34.724, -58.254, 6), ("Córdoba", "CB", "Pampeana", -31.420, -64.188, 14),
            ("Rosario", "SF", "Pampeana", -32.947, -60.639, 12), ("Mar del Plata", "BA", "Pampeana", -38.002, -57.556, 5),
            ("Bahía Blanca", "BA", "Pampeana", -38.719, -62.272, 3), ("Mendoza", "MZ", "Cuyo", -32.889, -68.845, 8),
            ("San Juan", "SJ", "Cuyo", -31.537, -68.536, 3), ("San Miguel de Tucumán", "TM", "Norte", -26.808, -65.217, 6),
            ("Salta", "SA", "Norte", -24.782, -65.423, 4), ("Neuquén", "NQ", "Patagonia", -38.951, -68.059, 4),
            ("Comodoro Rivadavia", "CT", "Patagonia", -45.864, -67.496, 2), ("Bariloche", "RN", "Patagonia", -41.133, -71.310, 2),
        ],
    },
    "Chile": {
        "moeda": "CLP", "fx": 175.0, "participacao": 0.1125,
        "perfil": dict(cancelamento=0.018, falha=0.55, tendencia=0.0, eficiencia=1.10, avaria=0.6,
                       endereco=0.8, custo_frete=1.15, ticket=1.1, crescimento=1.012,
                       regioes_dificeis={"Austral"}),
        "cds": [
            ("CD Pudahuel", "Pudahuel", "RM", "Metropolitana", -33.440, -70.780, 50_000, 19_000, 1.00),
            ("CD Concepción", "Concepción", "BI", "Sur", -36.827, -73.050, 15_000, 6_500, 0.95),
            ("CD Antofagasta", "Antofagasta", "AN", "Norte", -23.650, -70.400, 10_000, 4_500, 0.93),
        ],
        "transportadoras": [
            ("Cordillera Cargo", "Rodoviário", 88.0, 18.0, 0.43, 0.00, 0.92, 0.008),
            ("Transportes Pacífico Sur", "Rodoviário", 88.0, 16.0, 0.39, 0.00, 0.88, 0.012),
            ("Rápido Andino", "Rodoviário Expresso", 93.0, 26.0, 0.59, 0.00, 0.93, 0.009),
            ("Cóndor Aéreo Carga", "Aéreo", 95.0, 42.0, 0.00, 6.40, 0.95, 0.005),
            ("Última Milla Santiago", "Rodoviário", 88.0, 12.0, 0.54, 0.00, 0.91, 0.010),
        ],
        "ultima_milha": "Última Milla Santiago",
        "cidades": [
            ("Santiago", "RM", "Metropolitana", -33.449, -70.669, 55), ("Puente Alto", "RM", "Metropolitana", -33.611, -70.575, 6),
            ("Valparaíso", "VS", "Centro", -33.047, -71.613, 10), ("Viña del Mar", "VS", "Centro", -33.025, -71.552, 7),
            ("Rancagua", "LI", "Centro", -34.170, -70.741, 5), ("Concepción", "BI", "Sur", -36.827, -73.050, 9),
            ("Temuco", "AR", "Sur", -38.739, -72.598, 5), ("Antofagasta", "AN", "Norte", -23.650, -70.400, 6),
            ("La Serena", "CO", "Norte", -29.904, -71.249, 5), ("Iquique", "TA", "Norte", -20.214, -70.152, 3),
            ("Puerto Montt", "LL", "Austral", -41.469, -72.942, 4), ("Punta Arenas", "MA", "Austral", -53.163, -70.917, 2),
        ],
    },
    "Colômbia": {
        "moeda": "COP", "fx": 760.0, "participacao": 0.1375,
        "perfil": dict(cancelamento=0.030, falha=1.0, tendencia=0.10, eficiencia=0.96, avaria=1.0,
                       endereco=2.4, custo_frete=1.0, ticket=0.85, crescimento=1.020,
                       regioes_dificeis={"Pacífico", "Orinoquía"}),
        "cds": [
            ("CD Funza", "Funza", "CU", "Andina", 4.716, -74.211, 40_000, 17_000, 0.93),
            ("CD Itagüí", "Itagüí", "AN", "Andina", 6.184, -75.599, 25_000, 10_000, 0.95),
            ("CD Barranquilla", "Barranquilla", "AT", "Caribe", 10.964, -74.796, 15_000, 6_500, 0.84),
        ],
        "transportadoras": [
            ("Transandina Carga", "Rodoviário", 75.0, 16.0, 0.38, 0.00, 0.85, 0.015),
            ("Ruta Cafetera", "Rodoviário", 75.0, 14.0, 0.34, 0.00, 0.81, 0.021),
            ("Mensajería Caribe", "Rodoviário", 80.0, 18.0, 0.42, 0.00, 0.90, 0.012),
            ("Express Bacatá", "Rodoviário Expresso", 85.0, 25.0, 0.57, 0.00, 0.89, 0.013),
            ("AeroAndes Carga", "Aéreo", 92.0, 40.0, 0.00, 6.00, 0.94, 0.007),
            ("Domicilios Capital", "Rodoviário", 80.0, 11.0, 0.50, 0.00, 0.87, 0.014),
        ],
        "ultima_milha": "Domicilios Capital",
        "cidades": [
            ("Bogotá", "DC", "Andina", 4.711, -74.072, 50), ("Soacha", "CU", "Andina", 4.579, -74.217, 5),
            ("Medellín", "AN", "Andina", 6.244, -75.581, 20), ("Bucaramanga", "ST", "Andina", 7.119, -73.123, 6),
            ("Pereira", "RI", "Andina", 4.813, -75.696, 4), ("Cúcuta", "NS", "Andina", 7.894, -72.508, 4),
            ("Barranquilla", "AT", "Caribe", 10.964, -74.796, 10), ("Cartagena", "BL", "Caribe", 10.391, -75.479, 7),
            ("Santa Marta", "MG", "Caribe", 11.241, -74.199, 3), ("Cali", "VC", "Pacífico", 3.452, -76.532, 15),
            ("Pasto", "NA", "Pacífico", 1.214, -77.281, 3), ("Villavicencio", "ME", "Orinoquía", 4.142, -73.627, 3),
        ],
    },
    "México": {
        "moeda": "MXN", "fx": 3.6, "participacao": 0.225,
        "perfil": dict(cancelamento=0.035, falha=1.20, tendencia=0.45, eficiencia=0.95, avaria=1.6,
                       endereco=1.2, custo_frete=0.95, ticket=1.0, crescimento=1.025,
                       regioes_dificeis={"Sureste"}),
        "cds": [
            ("CD Tepotzotlán", "Tepotzotlán", "EM", "Centro", 19.714, -99.224, 70_000, 27_000, 0.90),
            ("CD Guadalajara", "Guadalajara", "JA", "Occidente", 20.659, -103.349, 35_000, 13_500, 0.94),
            ("CD Apodaca", "Apodaca", "NL", "Norte", 25.781, -100.188, 40_000, 15_000, 0.97),
            ("CD Mérida", "Mérida", "YU", "Sureste", 20.967, -89.624, 12_000, 5_000, 0.80),
        ],
        "transportadoras": [
            ("Transportes Águila Real", "Rodoviário", 72.0, 17.0, 0.39, 0.00, 0.87, 0.016),
            ("Fletes del Norte", "Rodoviário", 75.0, 15.0, 0.34, 0.00, 0.80, 0.026),
            ("Paquetería Azteca", "Rodoviário", 75.0, 18.0, 0.41, 0.00, 0.90, 0.013),
            ("Rápido Bajío", "Rodoviário Expresso", 80.0, 26.0, 0.58, 0.00, 0.86, 0.017),
            ("Quetzal Aéreo Carga", "Aéreo", 90.0, 41.0, 0.00, 6.20, 0.93, 0.008),
            ("Entrega Urbana CDMX", "Rodoviário", 75.0, 11.0, 0.52, 0.00, 0.84, 0.018),
        ],
        "ultima_milha": "Entrega Urbana CDMX",
        "cidades": [
            ("Ciudad de México", "CX", "Centro", 19.433, -99.133, 60), ("Toluca", "EM", "Centro", 19.283, -99.656, 5),
            ("Puebla", "PU", "Centro", 19.041, -98.206, 10), ("Querétaro", "QT", "Bajío", 20.588, -100.390, 7),
            ("León", "GT", "Bajío", 21.122, -101.684, 7), ("Guadalajara", "JA", "Occidente", 20.659, -103.349, 20),
            ("Monterrey", "NL", "Norte", 25.686, -100.316, 20), ("Tijuana", "BC", "Norte", 32.514, -117.038, 8),
            ("Chihuahua", "CH", "Norte", 28.632, -106.069, 4), ("Mérida", "YU", "Sureste", 20.967, -89.624, 6),
            ("Cancún", "QR", "Sureste", 21.161, -86.851, 5), ("Veracruz", "VE", "Sureste", 19.173, -96.134, 4),
        ],
    },
}

# segmento -> (peso na carteira, ticket médio em BRL, peso médio kg, canal preferido)
SEGMENTOS = {
    "Varejo":      (0.30,  4_800, 180, "B2B"),
    "Atacado":     (0.12, 18_500, 950, "B2B"),
    "E-commerce":  (0.35,    420,   6, "B2C"),
    "Indústria":   (0.10, 26_000, 1_400, "B2B"),
    "Farma":       (0.13,  7_200,  45, "B2B"),
}

PREFIXOS = ["Grupo", "Comercial", "Distribuidora", "Mercantil", "Loja", "Rede", "Casa", "Empório", "Atacadão", "Super"]
NOMES = ["Aurora", "Horizonte", "Bela Vista", "Primavera", "Atlântico", "Ipê", "Cerrado", "Litoral", "Serra Azul",
         "Jacarandá", "Planalto", "Boa Esperança", "Sol Nascente", "Vale Verde", "Pioneira", "Estrela", "Central",
         "Alvorada", "Nova Era", "Três Rios", "Bandeirantes", "Ouro Preto", "Paraná", "Tropical", "Brisa"]
SUFIXOS = ["Ltda", "S.A.", "ME", "EIRELI", "Comércio", "Varejo", "Distribuição"]
# nomes de empresa nos países hispânicos
PREFIXOS_ES = ["Grupo", "Comercial", "Distribuidora", "Almacenes", "Tienda", "Red", "Casa", "Supermercado", "Mayorista"]
NOMES_ES = ["Aurora", "Horizonte", "Buena Vista", "Primavera", "Pacífico", "Los Andes", "El Roble", "Litoral",
            "Sierra Azul", "Jacarandá", "Altiplano", "Esperanza", "Sol Naciente", "Valle Verde", "Pionera",
            "Estrella", "Central", "Alborada", "Nueva Era", "Tres Ríos", "Del Sur", "Cóndor", "Tropical", "Brisa"]
SUFIXOS_ES = ["S.A.", "S.R.L.", "S.A.S.", "SpA", "S.A. de C.V.", "Ltda.", "Hnos."]

MOTIVOS_ATRASO = [
    ("Falha operacional da transportadora", 0.30),
    ("Restrição de tráfego / congestionamento", 0.18),
    ("Destinatário ausente", 0.15),
    ("Endereço incorreto ou incompleto", 0.10),
    ("Condições climáticas", 0.08),
    ("Falta de veículo / capacidade", 0.12),
    ("Problema fiscal / documentação", 0.07),
]
MOTIVOS_ENDERECO = ("Destinatário ausente", "Endereço incorreto ou incompleto")

# --------------------------------------------------------------------------- #
# DDL
# --------------------------------------------------------------------------- #

TABELAS = ["entregas", "pedidos", "clientes", "transportadoras", "centros_distribuicao"]

DDL = """
create table if not exists public.centros_distribuicao (
    id                 integer primary key,
    pais               text not null,
    nome               text not null,
    cidade             text not null,
    uf                 char(2) not null,
    regiao             text not null,
    latitude           numeric(8,5) not null,
    longitude          numeric(8,5) not null,
    capacidade_m3      integer not null,
    custo_fixo_mensal  numeric(16,2) not null,
    data_inauguracao   date not null
);

create table if not exists public.transportadoras (
    id                  integer primary key,
    pais                text not null,
    nome                text not null,
    modal               text not null,
    sla_contratado_pct  numeric(5,2) not null,
    custo_fixo_envio    numeric(12,2) not null,
    custo_km            numeric(12,4) not null,
    custo_kg            numeric(12,4) not null,
    inicio_contrato     date not null
);

create table if not exists public.clientes (
    id             integer primary key,
    pais           text not null,
    nome           text not null,
    segmento       text not null,
    cidade         text not null,
    uf             char(2) not null,
    regiao         text not null,
    data_cadastro  date not null
);

create table if not exists public.pedidos (
    id                 bigint primary key,
    cliente_id         integer not null references public.clientes(id),
    cd_id              integer not null references public.centros_distribuicao(id),
    data_pedido        timestamp not null,
    canal              text not null,
    prioridade         text not null,
    qtd_itens          integer not null,
    valor_mercadoria   numeric(18,2) not null,
    peso_kg            numeric(10,2) not null,
    volume_m3          numeric(10,3) not null,
    status             text not null
);

create table if not exists public.entregas (
    id                  bigint primary key,
    pedido_id           bigint not null unique references public.pedidos(id),
    transportadora_id   integer not null references public.transportadoras(id),
    data_despacho       timestamp not null,
    data_prevista       date not null,
    data_entrega        timestamp,
    distancia_km        numeric(10,1) not null,
    custo_frete         numeric(16,2) not null,
    tentativas_entrega  smallint not null,
    status_entrega      text not null,
    no_prazo            boolean,
    dias_atraso         integer,
    motivo_atraso       text,
    avaria              boolean not null,
    nota_cliente        smallint check (nota_cliente between 1 and 5)
);

create index if not exists idx_pedidos_data      on public.pedidos (data_pedido);
create index if not exists idx_pedidos_cliente   on public.pedidos (cliente_id);
create index if not exists idx_pedidos_cd        on public.pedidos (cd_id);
create index if not exists idx_entregas_transp   on public.entregas (transportadora_id);
create index if not exists idx_entregas_despacho on public.entregas (data_despacho);
create index if not exists idx_clientes_pais     on public.clientes (pais);

-- Supabase expõe o schema public pela API. Com RLS ligado e sem policies,
-- a chave anon não lê nada; o acesso fica restrito a service_role / postgres.
alter table public.centros_distribuicao enable row level security;
alter table public.transportadoras      enable row level security;
alter table public.clientes             enable row level security;
alter table public.pedidos              enable row level security;
alter table public.entregas             enable row level security;
"""

# --------------------------------------------------------------------------- #
# Geração
# --------------------------------------------------------------------------- #


def distancia_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distância rodoviária aproximada (haversine x fator de sinuosidade 1,25)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a)) * 1.25


def fator_sazonal(d: date) -> float:
    """Multiplicador de demanda por dia: Black Friday, Natal, janeiro fraco, fim de semana."""
    f = 1.0
    if d.month == 11:
        # Black Friday: 4ª sexta-feira de novembro
        primeiro = date(d.year, 11, 1)
        bf = primeiro + timedelta(days=(4 - primeiro.weekday()) % 7 + 21)
        delta = (d - bf).days
        if -3 <= delta <= 3:
            f *= 2.8 if delta in (0, 3) else 1.9  # sexta e Cyber Monday
        else:
            f *= 1.25
    elif d.month == 12:
        f *= 1.45 if d.day <= 20 else 0.75
    elif d.month == 1:
        f *= 0.80
    elif d.month in (5, 8):   # Dia das Mães / Dia dos Pais
        f *= 1.12
    if d.weekday() == 5:
        f *= 0.55
    elif d.weekday() == 6:
        f *= 0.35
    return f


def em_pico(d: date) -> bool:
    return (d.month == 11 and d.day >= 20) or (d.month == 12 and d.day <= 22)


def nome_empresa(rng: random.Random, usados: set[str], hispanico: bool) -> str:
    pre, nom, suf = (PREFIXOS_ES, NOMES_ES, SUFIXOS_ES) if hispanico else (PREFIXOS, NOMES, SUFIXOS)
    while True:
        n = f"{rng.choice(pre)} {rng.choice(nom)} {rng.choice(suf)}"
        if n not in usados:
            usados.add(n)
            return n
        n = f"{n} {rng.randint(2, 99)}"
        if n not in usados:
            usados.add(n)
            return n


def gerar(n_pedidos: int, n_clientes: int, inicio: date, fim: date, seed: int) -> dict[str, list[tuple]]:
    """Gera os 5 países. `n_pedidos` e `n_clientes` são totais, repartidos pela participação de cada país."""
    rng = random.Random(seed)
    dados: dict[str, list] = {t: [] for t in TABELAS}
    ids = {"cd": 0, "transp": 0, "cliente": 0, "pedido": 0, "entrega": 0}
    usados: set[str] = set()
    for pais, cfg in PAISES.items():
        _gerar_pais(pais, cfg, round(n_pedidos * cfg["participacao"]), round(n_clientes * cfg["participacao"]),
                    inicio, fim, rng, ids, usados, dados)
    return {t: [tuple(r) for r in v] for t, v in dados.items()}


def _gerar_pais(pais: str, cfg: dict, n_pedidos: int, n_clientes: int, inicio: date, fim: date,
                rng: random.Random, ids: dict, usados: set[str], dados: dict[str, list]) -> None:
    hoje = fim + timedelta(days=1)
    fx, pf = cfg["fx"], cfg["perfil"]
    cidades, cds_ref, transp_ref = cfg["cidades"], cfg["cds"], cfg["transportadoras"]
    hispanico = pais != "Brasil"

    # ---- centros_distribuicao ------------------------------------------------
    cds, cd_ids = [], []
    for nome, cidade, uf, regiao, lat, lon, cap, custo, _ef in cds_ref:
        ids["cd"] += 1
        inaug = date(rng.randint(2012, 2021), rng.randint(1, 12), rng.randint(1, 28))
        cds.append((ids["cd"], pais, nome, cidade, uf, regiao, lat, lon, cap, round(custo * fx, 2), inaug))
        cd_ids.append(ids["cd"])
    dados["centros_distribuicao"] += cds

    # ---- transportadoras ----------------------------------------------------
    t_ids = []
    for nome, modal, sla, cfix, ckm, ckg, _conf, _av in transp_ref:
        ids["transp"] += 1
        ini = date(rng.randint(2018, 2023), rng.randint(1, 12), 1)
        dados["transportadoras"].append((ids["transp"], pais, nome, modal, sla, round(cfix * fx, 2),
                                         round(ckm * fx, 4), round(ckg * fx, 4), ini))
        t_ids.append(ids["transp"])
    por_modal: dict[str, list[int]] = {}
    for k, t in enumerate(transp_ref):
        por_modal.setdefault(t[1], []).append(k)
    k_ultima_milha = next(k for k, t in enumerate(transp_ref) if t[0] == cfg["ultima_milha"])

    # ---- clientes -----------------------------------------------------------
    pesos_cidade = [c[5] for c in cidades]
    segs = list(SEGMENTOS)
    pesos_seg = [SEGMENTOS[s][0] for s in segs]
    cliente_info = []  # (cliente_id, cidade_idx, segmento, data_cadastro, peso_compra)
    for _ in range(n_clientes):
        ids["cliente"] += 1
        i = ids["cliente"]
        ci = rng.choices(range(len(cidades)), weights=pesos_cidade)[0]
        seg = rng.choices(segs, weights=pesos_seg)[0]
        cidade, uf, regiao = cidades[ci][:3]
        # 65% já era cliente antes do período; os demais entram ao longo dele
        if rng.random() < 0.65:
            cad = inicio - timedelta(days=rng.randint(30, 2000))
        else:
            cad = inicio + timedelta(days=rng.randint(0, (fim - inicio).days - 30))
        if seg == "E-commerce":
            nome = f"{'Tienda Online' if hispanico else 'Loja Online'} {rng.choice(NOMES_ES if hispanico else NOMES)} {i}"
        else:
            nome = nome_empresa(rng, usados, hispanico)
        dados["clientes"].append((i, pais, nome, seg, cidade, uf, regiao, cad))
        # Pareto: poucos clientes compram muito
        cliente_info.append((i, ci, seg, cad, rng.paretovariate(1.3)))

    # CD mais próximo de cada cidade (atendimento padrão) + distâncias
    dist_cd_cidade = [[distancia_km(cd[4], cd[5], c[3], c[4]) for c in cidades] for cd in cds_ref]
    cd_padrao = [min(range(len(cds_ref)), key=lambda k: dist_cd_cidade[k][ci]) for ci in range(len(cidades))]

    # ---- distribuição de pedidos no tempo -----------------------------------
    dias = [inicio + timedelta(days=k) for k in range((fim - inicio).days + 1)]
    total_meses = max(1, (fim.year - inicio.year) * 12 + fim.month - inicio.month)
    pesos_dia = []
    for d in dias:
        meses = (d.year - inicio.year) * 12 + d.month - inicio.month
        pesos_dia.append(fator_sazonal(d) * pf["crescimento"] ** meses)
    datas_pedido = sorted(rng.choices(dias, weights=pesos_dia, k=n_pedidos))

    idx_clientes = list(range(n_clientes))
    pesos_clientes = [info[4] for info in cliente_info]
    motivos = [m for m, _ in MOTIVOS_ATRASO]
    pesos_motivos = [p * (pf["endereco"] if m in MOTIVOS_ENDERECO else 1.0) for m, p in MOTIVOS_ATRASO]

    for dped in datas_pedido:
        ids["pedido"] += 1
        pid = ids["pedido"]
        # escolhe cliente já cadastrado na data
        while True:
            k = rng.choices(idx_clientes, weights=pesos_clientes)[0]
            if cliente_info[k][3] <= dped:
                break
        cliente_id, ci, seg, _cad, _w = cliente_info[k]
        _peso_seg, ticket, peso_medio, canal_pref = SEGMENTOS[seg]

        # CD: o mais próximo na maioria; transferência por ruptura nos demais
        cd_idx = cd_padrao[ci] if rng.random() < 0.88 else rng.randrange(len(cds_ref))
        if rng.random() < 0.10:
            cd_idx = 0  # o 1º CD do país cobre ruptura nacional
        cd_id = cd_ids[cd_idx]
        ef_cd = cds_ref[cd_idx][8] * pf["eficiencia"]

        canal = canal_pref
        if seg == "E-commerce":
            canal = "Marketplace" if rng.random() < 0.45 else "B2C"
        elif rng.random() < 0.08:
            canal = "Marketplace"

        prioridade = "Expressa" if rng.random() < (0.30 if seg in ("Farma", "E-commerce") else 0.10) else "Normal"

        valor = round(max(39.9, rng.lognormvariate(math.log(ticket * pf["ticket"]), 0.55)) * fx, 2)
        peso = round(max(0.3, rng.lognormvariate(math.log(peso_medio), 0.6)), 2)
        volume = round(peso / rng.uniform(140, 260), 3)
        itens = max(1, int(rng.lognormvariate(math.log(max(1, valor / fx / 180)), 0.5)))

        hora = time(rng.choices(range(24), weights=[1,1,1,1,1,2,4,6,8,9,9,8,7,8,9,9,8,7,6,6,5,4,3,2])[0],
                    rng.randint(0, 59), rng.randint(0, 59))
        dt_pedido = datetime.combine(dped, hora)
        idade = (hoje - dped).days

        # status do pedido
        if rng.random() < pf["cancelamento"]:
            status = "Cancelado"
        elif idade <= 1:
            status = "Em separação"
        else:
            status = "Faturado"  # ajustado depois conforme a entrega
        if status in ("Cancelado", "Em separação"):
            dados["pedidos"].append((pid, cliente_id, cd_id, dt_pedido, canal, prioridade, itens, valor, peso,
                                     volume, status))
            continue

        # ---- entrega --------------------------------------------------------
        dist = dist_cd_cidade[cd_idx][ci] + rng.uniform(8, 45)
        if prioridade == "Expressa" and dist > 900:
            modal = "Aéreo"
        elif prioridade == "Expressa":
            modal = "Rodoviário Expresso"
        elif dist < 60 and seg == "E-commerce":
            modal = "Rodoviário"
        else:
            modal = "Rodoviário" if rng.random() < 0.93 else "Rodoviário Expresso"
        candidatos = por_modal[modal]
        if modal == "Rodoviário" and dist < 60:
            tk = k_ultima_milha if rng.random() < 0.7 else rng.choice(candidatos)
        else:
            # transportadoras mais baratas ganham mais volume (efeito "menor preço")
            pesos_t = [1 / transp_ref[t][4] if transp_ref[t][4] else 1 for t in candidatos]
            tk = rng.choices(candidatos, weights=pesos_t)[0]
        _n, _m, _sla, cfix, ckm, ckg, conf, tx_av = transp_ref[tk]

        # lead time interno do CD (pedido -> despacho), pior em pico e em CD menos eficiente
        horas_exp = rng.uniform(4, 30) / ef_cd
        if em_pico(dped):
            horas_exp *= rng.uniform(1.4, 2.6)
        if prioridade == "Expressa":
            horas_exp *= 0.5
        dt_desp = dt_pedido + timedelta(hours=horas_exp)

        # prazo prometido a partir da data do pedido
        if modal == "Aéreo":
            dias_transito = 1 + (dist > 2500)
        elif modal == "Rodoviário Expresso":
            dias_transito = 1 + math.ceil(dist / 750)
        else:
            dias_transito = 1 + math.ceil(dist / 450)
        prazo_total = dias_transito + 1  # 1 dia de expedição contratado
        data_prevista = dped + timedelta(days=prazo_total)

        # atraso: falha da transportadora + pico + distância + perfil do país (com tendência no tempo)
        meses_dec = (dped.year - inicio.year) * 12 + dped.month - inicio.month
        p_falha = (1 - conf) * pf["falha"] * (1 + pf["tendencia"] * meses_dec / total_meses)
        if em_pico(dped):
            p_falha *= 2.2
        if cidades[ci][2] in pf["regioes_dificeis"]:
            p_falha *= 1.6
        if dist > 2000:
            p_falha *= 1.3
        p_falha = min(p_falha, 0.85)

        transito_real = dias_transito + rng.uniform(-0.6, 0.3)
        motivo = None
        tentativas = 1
        if rng.random() < p_falha:
            motivo = rng.choices(motivos, weights=pesos_motivos)[0]
            transito_real += rng.choices([1, 2, 3, 4, 6, 9], weights=[40, 25, 15, 10, 6, 4])[0]
            if motivo in MOTIVOS_ENDERECO:
                tentativas = rng.choice([2, 2, 3])
        elif rng.random() < 0.02 * pf["endereco"]:
            tentativas = 2          # 2ª tentativa resolvida ainda dentro do prazo
        dt_entrega_prev = dt_desp + timedelta(days=max(0.15, transito_real))
        if dt_entrega_prev.date() > data_prevista and motivo is None:
            motivo = "Atraso na expedição do CD"

        avaria = rng.random() < tx_av * pf["avaria"] * (1.5 if em_pico(dped) else 1.0)

        # custo do frete (BRL × fx do país)
        if modal == "Aéreo":
            custo = cfix + peso * ckg + dist * 0.05
        else:
            fator_peso = 1 + max(0.0, peso - 30) / 400
            custo = cfix + dist * ckm * fator_peso
        custo *= rng.uniform(0.92, 1.10) * (1.12 if em_pico(dped) else 1.0) * pf["custo_frete"]
        custo *= 1 + 0.35 * (tentativas - 1)
        custo = round(custo * fx, 2)

        if dt_entrega_prev >= datetime.combine(hoje, time(0)):
            # ainda não entregue
            status_ent = "Em trânsito"
            dt_entrega, no_prazo, dias_atraso, nota = None, None, None, None
            motivo = None
            status = "Em trânsito"
        elif avaria and rng.random() < 0.55:
            status_ent = "Devolvido"
            dt_entrega, no_prazo, dias_atraso = None, False, None
            motivo = "Avaria na carga"
            nota = rng.choice([1, 1, 2]) if rng.random() < 0.8 else None
            status = "Devolvido"
        else:
            status_ent = "Entregue"
            dt_entrega = dt_entrega_prev
            atraso = (dt_entrega.date() - data_prevista).days
            no_prazo = atraso <= 0
            dias_atraso = max(0, atraso)
            if no_prazo:
                motivo = None
            status = "Entregue"
            # nota do cliente (só ~55% respondem)
            if rng.random() < 0.55:
                base = 4.6 - 0.45 * dias_atraso - (1.8 if avaria else 0) - 0.3 * (tentativas - 1)
                nota = int(min(5, max(1, round(rng.gauss(base, 0.7)))))
            else:
                nota = None

        dados["pedidos"].append((pid, cliente_id, cd_id, dt_pedido, canal, prioridade, itens, valor, peso,
                                 volume, status))
        ids["entrega"] += 1
        dados["entregas"].append((ids["entrega"], pid, t_ids[tk], dt_desp.replace(microsecond=0), data_prevista,
                                  dt_entrega.replace(microsecond=0) if dt_entrega else None, round(dist, 1), custo,
                                  tentativas, status_ent, no_prazo, dias_atraso, motivo, avaria, nota))


COLUNAS = {
    "centros_distribuicao": ["id", "pais", "nome", "cidade", "uf", "regiao", "latitude", "longitude",
                             "capacidade_m3", "custo_fixo_mensal", "data_inauguracao"],
    "transportadoras": ["id", "pais", "nome", "modal", "sla_contratado_pct", "custo_fixo_envio",
                        "custo_km", "custo_kg", "inicio_contrato"],
    "clientes": ["id", "pais", "nome", "segmento", "cidade", "uf", "regiao", "data_cadastro"],
    "pedidos": ["id", "cliente_id", "cd_id", "data_pedido", "canal", "prioridade", "qtd_itens",
                "valor_mercadoria", "peso_kg", "volume_m3", "status"],
    "entregas": ["id", "pedido_id", "transportadora_id", "data_despacho", "data_prevista", "data_entrega",
                 "distancia_km", "custo_frete", "tentativas_entrega", "status_entrega", "no_prazo",
                 "dias_atraso", "motivo_atraso", "avaria", "nota_cliente"],
}

# --------------------------------------------------------------------------- #
# Resumo / gravação
# --------------------------------------------------------------------------- #


def resumo(dados: dict[str, list[tuple]]) -> None:
    print("\nRegistros gerados:")
    for t in reversed(TABELAS):
        print(f"  {t:<22} {len(dados[t]):>8,}".replace(",", "."))
    pais_cliente = {c[0]: c[1] for c in dados["clientes"]}
    pedidos = {p[0]: p for p in dados["pedidos"]}
    print(f"\n  {'País':<10} {'pedidos':>8} {'OTD':>7} {'frete/receita':>14} {'nota':>6}")
    for pais in PAISES:
        peds = [p for p in dados["pedidos"] if pais_cliente[p[1]] == pais]
        ents = [e for e in dados["entregas"] if pais_cliente[pedidos[e[1]][1]] == pais]
        fin = [e for e in ents if e[9] in ("Entregue", "Devolvido")]
        receita = sum(p[7] for p in peds if p[10] != "Cancelado")
        notas = [e[14] for e in fin if e[14] is not None]
        otd = sum(bool(e[10]) for e in fin) / len(fin) if fin else 0
        print(f"  {pais:<10} {len(peds):>8,} {otd:>7.1%} {sum(e[7] for e in ents) / receita:>14.2%} "
              f"{sum(notas) / len(notas):>6.2f}".replace(",", "."))


def gravar(dados: dict[str, list[tuple]], db_url: str, recriar: bool) -> None:
    try:
        import psycopg
    except ImportError:
        sys.exit("Falta a dependência: rode com \"uv run\" ou faça \"uv sync\"")

    print("\nConectando ao Supabase...")
    with psycopg.connect(db_url, connect_timeout=15) as conn:
        with conn.cursor() as cur:
            if recriar:
                print("Removendo tabelas existentes...")
                for t in TABELAS:
                    cur.execute(f"drop table if exists public.{t} cascade")
            cur.execute(DDL)

            for t in TABELAS:
                cur.execute(f"select exists (select 1 from public.{t})")
                if cur.fetchone()[0]:
                    conn.rollback()
                    sys.exit(f"A tabela '{t}' já tem dados. Rode com --recriar para apagar e recarregar.")

            for t in reversed(TABELAS):  # pais antes dos filhos
                cols = COLUNAS[t]
                with cur.copy(f"copy public.{t} ({', '.join(cols)}) from stdin") as cp:
                    for row in dados[t]:
                        cp.write_row(row)
                print(f"  {t:<22} {len(dados[t]):>8,} linhas".replace(",", "."))
        conn.commit()
    print("Carga concluída.")


def carregar_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    except ImportError:
        pass


def main() -> None:
    carregar_env()
    ontem = date.today() - timedelta(days=1)
    ap = argparse.ArgumentParser(description="Gera base de logística (5 países) e grava no Supabase.")
    ap.add_argument("--pedidos", type=int, default=80_000, help="total de pedidos nos 5 países (padrão: 80000)")
    ap.add_argument("--clientes", type=int, default=3_200, help="total de clientes nos 5 países (padrão: 3200)")
    ap.add_argument("--meses", type=int, default=24, help="meses de histórico até ontem (padrão: 24)")
    ap.add_argument("--seed", type=int, default=42, help="semente aleatória para reprodutibilidade")
    ap.add_argument("--recriar", action="store_true", help="apaga e recria as 5 tabelas antes de carregar")
    ap.add_argument("--dry-run", action="store_true", help="só gera os dados e mostra o resumo, sem gravar")
    ap.add_argument("--sem-snapshot", action="store_true",
                    help="não publica o snapshot do painel depois da carga")
    args = ap.parse_args()

    fim = ontem
    inicio = date(fim.year, fim.month, 1)
    for _ in range(args.meses - 1):
        inicio = date(inicio.year - (inicio.month == 1), (inicio.month - 2) % 12 + 1, 1)

    print(f"Gerando dados de {inicio:%d/%m/%Y} a {fim:%d/%m/%Y}...")
    dados = gerar(args.pedidos, args.clientes, inicio, fim, args.seed)
    resumo(dados)

    if args.dry_run:
        return

    db_url = os.environ.get("SUPABASE_DB_URL")
    if not db_url:
        sys.exit("\nDefina SUPABASE_DB_URL (veja .env.example).")
    gravar(dados, db_url, args.recriar)

    if not args.sem_snapshot:
        # o painel e o agente leem o snapshot, não o banco: publica a versão nova já
        from dashboard import gerador
        print("\nPublicando snapshot do painel...")
        r = gerador.gerar()
        print(f"Versão {r['versao']} publicada ({r['recortes']} recortes, {r['armazem']}).")


if __name__ == "__main__":
    main()
