"""Idiomas do app: português (padrão), inglês e espanhol.

Fonte única dos textos: o Python usa `t()` e os formatadores daqui; a página recebe o
mesmo dicionário (`pacote_cliente()`) embutido no HTML, então não há tradução duplicada
entre Python e JavaScript.

Números seguem a convenção de cada idioma e são formatados igual nos dois lados:
pt 1.234,56 · en 1,234.56 · es 1.234,56. O compacto também é próprio (o Intl do navegador
escreve bilhões em espanhol como "2400 M").

Valores monetários continuam na moeda local de cada país; só a pontuação muda.
"""

from __future__ import annotations

from datetime import date, datetime

PADRAO = "pt"

IDIOMAS = {
    "pt": {"nome": "Português", "html": "pt-BR", "dec": ",", "mil": ".", "espaco": True,
           "compacto": [(1e12, "tri"), (1e9, "bi"), (1e6, "mi"), (1e3, "mil")],
           "meses": ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"],
           "mes_ano": "{m}/{a}", "data": "{d}/{m}/{a}", "resposta": "português do Brasil", "pp": "p.p."},
    "en": {"nome": "English", "html": "en", "dec": ".", "mil": ",", "espaco": False,
           "compacto": [(1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")],
           "meses": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
           "mes_ano": "{m} '{a}", "data": "{m}/{d}/{a}", "resposta": "English (US)", "pp": "pp"},
    "es": {"nome": "Español", "html": "es", "dec": ",", "mil": ".", "espaco": True,
           "compacto": [(1e12, "B"), (1e9, "mil M"), (1e6, "M"), (1e3, "mil")],
           "meses": ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"],
           "mes_ano": "{m}/{a}", "data": "{d}/{m}/{a}", "resposta": "español", "pp": "p.p."},
}

# chave → (pt, en, es). Prefixos: ui. (página), chat. (painel do agente), srv. (mensagens do
# servidor), pais./grupo./kpi./ajuda./visao./status./curto./cat. (dados), bridge., cat_q. (catálogo)
TEXTOS: dict[str, tuple[str, str, str]] = {
    # ---- página ----------------------------------------------------------
    "ui.titulo": ("Scorecard de Logística", "Logistics Scorecard", "Scorecard de Logística"),
    "ui.eyebrow": ("Logística · 20 KPIs · 5 países", "Logistics · 20 KPIs · 5 countries", "Logística · 20 KPI · 5 países"),
    "ui.tema": ("Tema", "Theme", "Tema"),
    "ui.tema_aria": ("Alternar tema claro/escuro", "Toggle light/dark theme", "Alternar tema claro/oscuro"),
    "ui.idioma": ("Idioma", "Language", "Idioma"),
    "ui.aria_pais": ("País", "Country", "País"),
    "ui.aria_recorte": ("Recorte do scorecard", "Scorecard filters", "Filtros del scorecard"),
    "ui.mes": ("Mês", "Month", "Mes"),
    "ui.visao": ("Visão", "View", "Vista"),
    "ui.ver_tabela": ("Ver como tabela", "Show as table", "Ver como tabla"),
    "ui.resumo_aria": ("Resumo das metas", "Target summary", "Resumen de metas"),
    "ui.rodape": ("Fonte: Supabase · pedidos, entregas, clientes, transportadoras e centros_distribuicao. "
                  "Valores monetários na moeda local de cada país: não compare valores em moeda entre as abas. "
                  "Status: <strong>na meta</strong> atinge a meta; <strong>atenção</strong> fica dentro da tolerância do KPI; "
                  "<strong>fora da meta</strong> passa dela. Variações contra o mesmo período do ano anterior. "
                  "Meses incompletos ficam fora.",
                  "Source: Supabase · orders, deliveries, customers, carriers and distribution centers. "
                  "Money values are in each country's local currency: do not compare money values across tabs. "
                  "Status: <strong>on target</strong> meets the target; <strong>watch</strong> is within the KPI's tolerance; "
                  "<strong>off target</strong> is beyond it. Changes are against the same period of the prior year. "
                  "Incomplete months are excluded.",
                  "Fuente: Supabase · pedidos, entregas, clientes, transportistas y centros de distribución. "
                  "Los valores monetarios están en la moneda local de cada país: no compares montos entre pestañas. "
                  "Estado: <strong>en meta</strong> alcanza la meta; <strong>atención</strong> está dentro de la tolerancia del KPI; "
                  "<strong>fuera de meta</strong> la supera. Variaciones contra el mismo período del año anterior. "
                  "Los meses incompletos quedan fuera."),
    "ui.dados_ate": ("Dados até {d} · atualizado {h}", "Data through {d} · updated {h}", "Datos hasta {d} · actualizado {h}"),
    "ui.contexto_var": ("{pais} · {rec} · variações {comp}", "{pais} · {rec} · changes {comp}", "{pais} · {rec} · variaciones {comp}"),
    "ui.contexto_sem": ("{pais} · {rec} · sem base do ano anterior", "{pais} · {rec} · no prior-year baseline",
                        "{pais} · {rec} · sin base del año anterior"),
    "ui.moeda": ("{visao} · moeda {m}", "{visao} · currency {m}", "{visao} · moneda {m}"),
    "ui.contagem": ("{v} na meta · {a} em atenção · {r} fora da meta", "{v} on target · {a} watch · {r} off target",
                    "{v} en meta · {a} en atención · {r} fuera de meta"),
    "ui.barra_aria": ("{v} de {t} na meta, {a} em atenção, {r} fora da meta", "{v} of {t} on target, {a} watch, {r} off target",
                      "{v} de {t} en meta, {a} en atención, {r} fuera de meta"),
    "ui.spark_nota": ("Linha em cada cartão: {jan}, mês a mês; ponto azul = mês selecionado; tracejado = meta.",
                      "Line on each card: {jan}, month by month; blue dot = selected month; dashed = target.",
                      "Línea en cada tarjeta: {jan}, mes a mes; punto azul = mes seleccionado; punteado = meta."),
    "ui.meta": ("Meta {v}", "Target {v}", "Meta {v}"),
    "ui.meta_cresc": ("Meta {v} (+{g}% vs ano anterior)", "Target {v} (+{g}% vs prior year)", "Meta {v} (+{g}% vs año anterior)"),
    "ui.meta_cresc_sem": ("Meta: crescer {g}% sobre o ano anterior", "Target: grow {g}% over the prior year",
                          "Meta: crecer {g}% sobre el año anterior"),
    "ui.meta_curta": ("Meta", "Target", "Meta"),
    "ui.sem_base": ("sem base do ano anterior", "no prior-year baseline", "sin base del año anterior"),
    "ui.fora_badge": ("{n} fora", "{n} off", "{n} fuera"),
    "ui.erro_carregar": ("Não foi possível carregar os dados: {e}", "Could not load the data: {e}",
                         "No se pudieron cargar los datos: {e}"),
    "ui.sem_dados": ("sem dados", "no data", "sin datos"),
    "ui.col_grupo": ("Grupo", "Group", "Grupo"),
    "ui.col_kpi": ("KPI", "KPI", "KPI"),
    "ui.col_real": ("Real", "Actual", "Real"),
    "ui.col_meta": ("Meta", "Target", "Meta"),
    "ui.col_status": ("Status", "Status", "Estado"),
    "ui.col_ano_ant": ("Ano anterior", "Prior year", "Año anterior"),
    "ui.col_var": ("Variação", "Change", "Variación"),
    "ui.dias": ("dias", "days", "días"),
    # ---- chat ------------------------------------------------------------
    "chat.fab": ("Pergunte aos dados", "Ask the data", "Pregunta a los datos"),
    "chat.titulo": ("Analista de IA", "AI analyst", "Analista de IA"),
    "chat.sub": ("Claude · consulta a base dos 5 países", "Claude · queries the data for all 5 countries",
                 "Claude · consulta la base de los 5 países"),
    "chat.aria": ("Agente de IA", "AI agent", "Agente de IA"),
    "chat.nova": ("Nova conversa", "New conversation", "Nueva conversación"),
    "chat.fechar": ("Fechar", "Close", "Cerrar"),
    "chat.placeholder": ("Pergunte sobre os dados…", "Ask about the data…", "Pregunta sobre los datos…"),
    "chat.input_aria": ("Pergunta para o agente", "Question for the agent", "Pregunta para el agente"),
    "chat.enviar": ("Enviar", "Send", "Enviar"),
    "chat.aviso": ("Respostas geradas por IA a partir dos dados. Confira números críticos antes de decidir. "
                   "Perguntas e avaliações são registradas para melhorar o assistente. Não inclua dados pessoais.",
                   "AI-generated answers based on the data. Double-check critical numbers before deciding. "
                   "Questions and ratings are recorded to improve the assistant. Do not include personal data.",
                   "Respuestas generadas por IA a partir de los datos. Verifica los números críticos antes de decidir. "
                   "Las preguntas y valoraciones se registran para mejorar el asistente. No incluyas datos personales."),
    "chat.vazio_titulo": ("Pergunte qualquer coisa sobre a operação", "Ask anything about the operation",
                          "Pregunta lo que quieras sobre la operación"),
    "chat.vazio_texto": ("O agente consulta a base dos 5 países (pedidos, entregas, clientes, CDs e transportadoras) e "
                         "responde com números. Ele considera o país, o mês e a visão que estão na tela.",
                         "The agent queries the data for all 5 countries (orders, deliveries, customers, DCs and carriers) "
                         "and answers with numbers. It uses the country, month and view on screen.",
                         "El agente consulta la base de los 5 países (pedidos, entregas, clientes, CD y transportistas) y "
                         "responde con números. Considera el país, el mes y la vista en pantalla."),
    "chat.exemplo_livre": ("Compare a Black Friday de 2025 com a de 2024.", "Compare Black Friday 2025 with 2024.",
                           "Compara el Black Friday de 2025 con el de 2024."),
    "chat.visual_erro": ("Não foi possível exibir o gráfico aqui. Use \"Abrir em nova aba\".",
                         "The chart could not be shown here. Use \"Open in new tab\".",
                         "No se pudo mostrar el gráfico aquí. Usa \"Abrir en otra pestaña\"."),
    "chat.abrir_aba": ("Abrir em nova aba", "Open in new tab", "Abrir en otra pestaña"),
    "chat.baixar": ("Baixar HTML", "Download HTML", "Descargar HTML"),
    "chat.respondendo": ("Respondendo: ", "Answering: ", "Respondiendo: "),
    "chat.dados_pronta": ("Dados até {d} · atualizado em {h}", "Data through {d} · updated {h}", "Datos hasta {d} · actualizado {h}"),
    "chat.nao_era": ("Não era isso? Perguntar ao analista", "Not what you meant? Ask the analyst",
                     "¿No era eso? Preguntar al analista"),
    "chat.aval_titulo": ("Quanto esta resposta ajudou?", "How helpful was this answer?", "¿Cuánto te ayudó esta respuesta?"),
    "chat.aval_nada": ("0 · Nada", "0 · Not at all", "0 · Nada"),
    "chat.aval_muito": ("Muito · 10", "A lot · 10", "Mucho · 10"),
    "chat.aval_coment": ("Comentário (opcional): o que faltou ou sobrou?", "Comment (optional): what was missing or unnecessary?",
                         "Comentario (opcional): ¿qué faltó o sobró?"),
    "chat.aval_coment_aria": ("Comentário sobre a resposta", "Comment on the answer", "Comentario sobre la respuesta"),
    "chat.nota_aria": ("Nota {n} de 10", "Score {n} of 10", "Nota {n} de 10"),
    "chat.salvando": ("Salvando…", "Saving…", "Guardando…"),
    "chat.obrigado": ("Obrigado!", "Thanks!", "¡Gracias!"),
    "chat.obrigado_coment": ("Obrigado pelo comentário!", "Thanks for the comment!", "¡Gracias por el comentario!"),
    "chat.nao_salvou": ("Não foi possível salvar: {e}", "Could not save: {e}", "No se pudo guardar: {e}"),
    "chat.encaminhado": ("Encaminhado ao analista de IA", "Forwarded to the AI analyst", "Enviado al analista de IA"),
    "chat.analisando": ("Analisando…", "Analyzing…", "Analizando…"),
    "chat.consultando": ("Consultando os dados…", "Querying the data…", "Consultando los datos…"),
    "chat.preparando": ("Preparando consulta…", "Preparing query…", "Preparando consulta…"),
    "chat.prep_executar_sql": ("Escrevendo consulta SQL…", "Writing SQL query…", "Escribiendo consulta SQL…"),
    "chat.prep_resumo_painel": ("Escolhendo o scorecard…", "Choosing the scorecard…", "Eligiendo el scorecard…"),
    "chat.prep_gerar_bridge": ("Montando o bridge…", "Building the bridge…", "Armando el bridge…"),
    "chat.rot_executar_sql": ("Consulta SQL", "SQL query", "Consulta SQL"),
    "chat.rot_resumo_painel": ("Lendo o scorecard", "Reading the scorecard", "Leyendo el scorecard"),
    "chat.rot_gerar_bridge": ("Bridge da variação", "Change bridge", "Bridge de la variación"),
    "chat.erro_passo": ("erro, corrigindo", "error, retrying", "error, corrigiendo"),
    "chat.linhas": ("{n} linhas", "{n} rows", "{n} filas"),
    "chat.linha": ("1 linha", "1 row", "1 fila"),
    "chat.erro_modelo": ("Erro devolvido ao modelo: {e}", "Error returned to the model: {e}", "Error devuelto al modelo: {e}"),
    "chat.falha": ("Falha ao falar com o agente.", "Could not reach the agent.", "No se pudo hablar con el agente."),
    "chat.mes_recente": ("mês mais recente", "latest month", "mes más reciente"),
    "chat.ferramenta": ("Ferramenta: {n}", "Tool: {n}", "Herramienta: {n}"),
    # ---- servidor --------------------------------------------------------
    "srv.buscando": ("Buscando resposta pronta…", "Looking for a ready answer…", "Buscando una respuesta lista…"),
    "srv.encaminhando": ("Encaminhando ao analista…", "Forwarding to the analyst…", "Enviando al analista…"),
    "srv.conversa_erro": ("Não foi possível abrir a conversa. Tente novamente.", "Could not open the conversation. Try again.",
                          "No se pudo abrir la conversación. Inténtalo de nuevo."),
    "srv.recusa": ("Não consigo ajudar com esse pedido. Tente reformular a pergunta.",
                   "I can't help with that request. Try rephrasing the question.",
                   "No puedo ayudar con ese pedido. Intenta reformular la pregunta."),
    "srv.longa": ("A resposta ficou longa demais. Tente uma pergunta mais específica.",
                  "The answer got too long. Try a more specific question.",
                  "La respuesta quedó demasiado larga. Intenta una pregunta más específica."),
    "srv.etapas": ("A análise precisou de etapas demais. Tente dividir a pergunta.",
                   "The analysis needed too many steps. Try splitting the question.",
                   "El análisis necesitó demasiados pasos. Intenta dividir la pregunta."),
    "srv.chave": ("Chave da API do Claude inválida ou revogada (ANTHROPIC_API_KEY).",
                  "Claude API key is invalid or revoked (ANTHROPIC_API_KEY).",
                  "Clave de la API de Claude inválida o revocada (ANTHROPIC_API_KEY)."),
    "srv.limite": ("Limite de uso da API atingido. Tente de novo em instantes.", "API usage limit reached. Try again shortly.",
                   "Se alcanzó el límite de uso de la API. Inténtalo de nuevo en unos instantes."),
    "srv.api_erro": ("Erro da API do Claude ({c}). Tente novamente.", "Claude API error ({c}). Try again.",
                     "Error de la API de Claude ({c}). Inténtalo de nuevo."),
    "srv.sem_conexao": ("Sem conexão com a API do Claude.", "No connection to the Claude API.", "Sin conexión con la API de Claude."),
    "srv.inesperada": ("Falha inesperada: {e}", "Unexpected failure: {e}", "Falla inesperada: {e}"),
    "srv.recorte_invalido": ("Recorte inválido (país, mês ou visão).", "Invalid selection (country, month or view).",
                             "Selección inválida (país, mes o vista)."),
    "srv.msg_vazia": ("Mensagem vazia.", "Empty message.", "Mensaje vacío."),
    "srv.msg_longa": ("Mensagem longa demais (máx. 4.000 caracteres).", "Message too long (max. 4,000 characters).",
                      "Mensaje demasiado largo (máx. 4.000 caracteres)."),
    "srv.ids_invalidos": ("Identificadores inválidos.", "Invalid identifiers.", "Identificadores inválidos."),
    "srv.nota_invalida": ("A nota deve ser um inteiro de 0 a 10.", "The score must be an integer from 0 to 10.",
                          "La nota debe ser un entero de 0 a 10."),
    "srv.coment_longo": ("Comentário com mais de {n} caracteres.", "Comment longer than {n} characters.",
                         "Comentario con más de {n} caracteres."),
    "srv.aval_falhou": ("Não foi possível salvar a avaliação.", "Could not save the rating.", "No se pudo guardar la valoración."),
    "srv.aval_limite": ("Muitas avaliações em pouco tempo. Tente mais tarde.", "Too many ratings in a short time. Try later.",
                        "Demasiadas valoraciones en poco tiempo. Inténtalo más tarde."),
    "srv.resp_nao_encontrada": ("Resposta não encontrada.", "Answer not found.", "Respuesta no encontrada."),
    # ---- dados -----------------------------------------------------------
    "pais.brasil": ("Brasil", "Brazil", "Brasil"),
    "pais.argentina": ("Argentina", "Argentina", "Argentina"),
    "pais.chile": ("Chile", "Chile", "Chile"),
    "pais.colombia": ("Colômbia", "Colombia", "Colombia"),
    "pais.mexico": ("México", "Mexico", "México"),
    "grupo.comercial": ("Comercial", "Commercial", "Comercial"),
    "grupo.servico": ("Nível de serviço", "Service level", "Nivel de servicio"),
    "grupo.custo": ("Custo logístico", "Logistics cost", "Costo logístico"),
    "grupo.cliente": ("Cliente e qualidade", "Customer and quality", "Cliente y calidad"),
    "grupo.operacao": ("Operação", "Operations", "Operación"),
    "visao.mes": ("Mês", "Month", "Mes"),
    "visao.ytd": ("Acumulado no ano", "Year to date", "Acumulado del año"),
    "status.verde": ("Na meta", "On target", "En meta"),
    "status.amarelo": ("Atenção", "Watch", "Atención"),
    "status.vermelho": ("Fora da meta", "Off target", "Fuera de meta"),
    "status.sem_meta": ("Sem meta", "No target", "Sin meta"),
    "curto.verde": ("na meta", "on target", "en meta"),
    "curto.amarelo": ("em atenção", "watch", "en atención"),
    "curto.vermelho": ("fora da meta", "off target", "fuera de meta"),
    "curto.sem_meta": ("sem meta", "no target", "sin meta"),
    "kpi.receita": ("Receita", "Revenue", "Ingresos"),
    "kpi.pedidos": ("Pedidos", "Orders", "Pedidos"),
    "kpi.ticket": ("Ticket médio", "Average order value", "Ticket promedio"),
    "kpi.cancelamento": ("Taxa de cancelamento", "Cancellation rate", "Tasa de cancelación"),
    "kpi.otd": ("Entregas no prazo (OTD)", "On-time delivery (OTD)", "Entregas a tiempo (OTD)"),
    "kpi.otif": ("OTIF", "OTIF", "OTIF"),
    "kpi.atraso_medio": ("Atraso médio", "Average delay", "Atraso promedio"),
    "kpi.primeira_tentativa": ("Entrega na 1ª tentativa", "First-attempt delivery", "Entrega en el 1.er intento"),
    "kpi.frete_receita": ("Frete sobre receita", "Freight to revenue", "Flete sobre ingresos"),
    "kpi.custo_entrega": ("Custo por entrega", "Cost per delivery", "Costo por entrega"),
    "kpi.custo_kg": ("Custo por kg", "Cost per kg", "Costo por kg"),
    "kpi.custo_pedido": ("Custo logístico por pedido", "Logistics cost per order", "Costo logístico por pedido"),
    "kpi.nota": ("Nota média do cliente", "Average customer rating", "Nota promedio del cliente"),
    "kpi.satisfeitos": ("Clientes satisfeitos", "Satisfied customers", "Clientes satisfechos"),
    "kpi.avaria": ("Taxa de avaria", "Damage rate", "Tasa de averías"),
    "kpi.devolucao": ("Taxa de devolução", "Return rate", "Tasa de devolución"),
    "kpi.lead_h": ("Tempo de expedição", "Dispatch time", "Tiempo de despacho"),
    "kpi.despacho_24h": ("Despacho em até 24 h", "Dispatched within 24 h", "Despacho en hasta 24 h"),
    "kpi.aderencia_sla": ("Aderência ao SLA contratado", "Adherence to contracted SLA", "Cumplimiento del SLA contratado"),
    "kpi.transp_abaixo_sla": ("Transportadoras abaixo do SLA", "Carriers below SLA", "Transportistas bajo el SLA"),
    "ajuda.receita": ("Valor dos pedidos não cancelados, na moeda local", "Value of non-cancelled orders, in local currency",
                      "Valor de los pedidos no cancelados, en moneda local"),
    "ajuda.pedidos": ("Pedidos não cancelados", "Non-cancelled orders", "Pedidos no cancelados"),
    "ajuda.ticket": ("Receita ÷ pedidos", "Revenue ÷ orders", "Ingresos ÷ pedidos"),
    "ajuda.cancelamento": ("Pedidos cancelados ÷ todos os pedidos", "Cancelled orders ÷ all orders",
                           "Pedidos cancelados ÷ todos los pedidos"),
    "ajuda.otd": ("Entregas no prazo ÷ entregas finalizadas (entregues + devolvidas); devolução conta como fora do prazo",
                  "On-time deliveries ÷ completed deliveries (delivered + returned); returns count as late",
                  "Entregas a tiempo ÷ entregas finalizadas (entregadas + devueltas); la devolución cuenta como fuera de plazo"),
    "ajuda.otif": ("Entregas no prazo e sem avaria ÷ entregas finalizadas", "On-time, undamaged deliveries ÷ completed deliveries",
                   "Entregas a tiempo y sin avería ÷ entregas finalizadas"),
    "ajuda.atraso_medio": ("Média de dias de atraso das entregas que chegaram depois do prazo",
                           "Average days late among deliveries that arrived after the due date",
                           "Promedio de días de atraso de las entregas que llegaron fuera de plazo"),
    "ajuda.primeira_tentativa": ("Entregas finalizadas com uma única tentativa ÷ entregas finalizadas",
                                 "Completed deliveries with a single attempt ÷ completed deliveries",
                                 "Entregas finalizadas con un solo intento ÷ entregas finalizadas"),
    "ajuda.frete_receita": ("Custo de frete ÷ receita", "Freight cost ÷ revenue", "Costo de flete ÷ ingresos"),
    "ajuda.custo_entrega": ("Frete total ÷ entregas despachadas", "Total freight ÷ dispatched deliveries",
                            "Flete total ÷ entregas despachadas"),
    "ajuda.custo_kg": ("Frete total ÷ peso despachado (kg)", "Total freight ÷ dispatched weight (kg)",
                       "Flete total ÷ peso despachado (kg)"),
    "ajuda.custo_pedido": ("(Frete + custo fixo mensal dos CDs do país) ÷ pedidos",
                           "(Freight + the country's monthly DC fixed cost) ÷ orders",
                           "(Flete + costo fijo mensual de los CD del país) ÷ pedidos"),
    "ajuda.nota": ("Escala de 1 a 5, pesquisas respondidas", "Scale of 1 to 5, answered surveys",
                   "Escala de 1 a 5, encuestas respondidas"),
    "ajuda.satisfeitos": ("Avaliações com nota 4 ou 5 ÷ avaliações respondidas", "Ratings of 4 or 5 ÷ answered ratings",
                          "Valoraciones con nota 4 o 5 ÷ valoraciones respondidas"),
    "ajuda.avaria": ("Entregas com avaria ÷ entregas despachadas", "Damaged deliveries ÷ dispatched deliveries",
                     "Entregas con avería ÷ entregas despachadas"),
    "ajuda.devolucao": ("Entregas devolvidas ÷ entregas finalizadas", "Returned deliveries ÷ completed deliveries",
                        "Entregas devueltas ÷ entregas finalizadas"),
    "ajuda.lead_h": ("Média de horas entre o pedido e o despacho", "Average hours between order and dispatch",
                     "Promedio de horas entre el pedido y el despacho"),
    "ajuda.despacho_24h": ("Entregas despachadas em até 24 h do pedido ÷ entregas despachadas",
                           "Deliveries dispatched within 24 h of the order ÷ dispatched deliveries",
                           "Entregas despachadas en hasta 24 h del pedido ÷ entregas despachadas"),
    "ajuda.aderencia_sla": ("OTD − SLA contratado médio das transportadoras, ponderado pelo volume (pontos percentuais)",
                            "OTD − carriers' average contracted SLA, volume-weighted (percentage points)",
                            "OTD − SLA contratado promedio de los transportistas, ponderado por volumen (puntos porcentuales)"),
    "ajuda.transp_abaixo_sla": ("Transportadoras com OTD menor que o SLA contratado (com 20+ entregas finalizadas)",
                                "Carriers with OTD below the contracted SLA (with 20+ completed deliveries)",
                                "Transportistas con OTD menor que el SLA contratado (con 20+ entregas finalizadas)"),
    # valores categóricos da base
    "cat.Varejo": ("Varejo", "Retail", "Minorista"),
    "cat.Atacado": ("Atacado", "Wholesale", "Mayorista"),
    "cat.E-commerce": ("E-commerce", "E-commerce", "E-commerce"),
    "cat.Indústria": ("Indústria", "Industry", "Industria"),
    "cat.Farma": ("Farma", "Pharma", "Farma"),
    "cat.Rodoviário": ("Rodoviário", "Road", "Terrestre"),
    "cat.Rodoviário Expresso": ("Rodoviário Expresso", "Express road", "Terrestre exprés"),
    "cat.Aéreo": ("Aéreo", "Air", "Aéreo"),
    "cat.Normal": ("Normal", "Standard", "Normal"),
    "cat.Expressa": ("Expressa", "Express", "Exprés"),
    "cat.Sem entrega": ("Sem entrega", "No delivery", "Sin entrega"),
    "cat.Falha operacional da transportadora": ("Falha operacional da transportadora", "Carrier operational failure",
                                                "Falla operativa del transportista"),
    "cat.Restrição de tráfego / congestionamento": ("Restrição de tráfego / congestionamento", "Traffic restriction / congestion",
                                                    "Restricción de tráfico / congestión"),
    "cat.Destinatário ausente": ("Destinatário ausente", "Recipient not available", "Destinatario ausente"),
    "cat.Endereço incorreto ou incompleto": ("Endereço incorreto ou incompleto", "Wrong or incomplete address",
                                             "Dirección incorrecta o incompleta"),
    "cat.Condições climáticas": ("Condições climáticas", "Weather conditions", "Condiciones climáticas"),
    "cat.Falta de veículo / capacidade": ("Falta de veículo / capacidade", "Lack of vehicles / capacity",
                                          "Falta de vehículos / capacidad"),
    "cat.Problema fiscal / documentação": ("Problema fiscal / documentação", "Tax / documentation issue",
                                           "Problema fiscal / documentación"),
    "cat.Atraso na expedição do CD": ("Atraso na expedição do CD", "Late dispatch at the DC", "Atraso en el despacho del CD"),
    "cat.Avaria na carga": ("Avaria na carga", "Damaged cargo", "Avería en la carga"),
    # ---- fichas do catálogo ----------------------------------------------
    "fx.cresc": ("{v} (+{g}% vs ano anterior)", "{v} (+{g}% vs prior year)", "{v} (+{g}% vs año anterior)"),
    "fx.st.verde": ("na meta", "on target", "en meta"),
    "fx.st.amarelo": ("atenção (perto da meta)", "watch (close to target)", "atención (cerca de la meta)"),
    "fx.st.vermelho": ("fora da meta", "off target", "fuera de meta"),
    "fx.st.sem_meta": ("sem meta", "no target", "sin meta"),
    "fx.de20": ("{n} de 20", "{n} of 20", "{n} de 20"),
    "fx.de": ("{a} de {b}", "{a} of {b}", "{a} de {b}"),
    "fx.de_transp": ("{a} de {b} transportadoras", "{a} of {b} carriers", "{a} de {b} transportistas"),
    "fx.posicao": ("{a}º de {b}", "#{a} of {b}", "{a}.º de {b}"),
    "fx.sobe": ("sobe", "goes up", "sube"),
    "fx.cai": ("cai", "goes down", "baja"),
    "fx.favoravel": ("favorável", "favorable", "favorable"),
    "fx.desfavoravel": ("desfavorável", "unfavorable", "desfavorable"),
    "fx.sem_base": ("sem base do ano anterior", "no prior-year baseline", "sin base del año anterior"),
    "fx.criterio_paises": ("só indicadores sem moeda; valores em moeda local não se comparam entre países",
                           "only currency-free indicators; local-currency values are not comparable across countries",
                           "solo indicadores sin moneda; los valores en moneda local no se comparan entre países"),
    "fx.criterio_piora": ("ordenados pela piora relativa ao valor do ano anterior",
                          "sorted by how much they worsened relative to the prior-year value",
                          "ordenados por el empeoramiento relativo al valor del año anterior"),
    "fx.nenhum_vermelho": ("Nenhum KPI está fora da meta neste recorte.", "No KPI is off target in this selection.",
                           "Ningún KPI está fuera de meta en esta selección."),
    "fx.otd_na_meta": ("O OTD deste recorte está na meta ou acima dela.", "OTD in this selection is at or above target.",
                       "El OTD de esta selección está en la meta o por encima."),
    "fx.escala_nota": ("1 a 5", "1 to 5", "1 a 5"),
    "fx.no_prazo": ("No prazo", "On time", "A tiempo"),
    "fx.1dia": ("1 dia", "1 day", "1 día"),
    "fx.2dias": ("2 dias", "2 days", "2 días"),
    "fx.3dias": ("3+ dias", "3+ days", "3+ días"),
    "sd.sem_paises": ("Não há outros países com dados neste recorte para comparar.",
                      "There are no other countries with data in this selection to compare.",
                      "No hay otros países con datos en esta selección para comparar."),
    "sd.sem_base": ("Não há base do ano anterior para este recorte. Escolha um mês mais recente.",
                    "There is no prior-year baseline for this selection. Choose a more recent month.",
                    "No hay base del año anterior para esta selección. Elige un mes más reciente."),
    "sd.sem_otd": ("Não há entregas finalizadas neste recorte para calcular o OTD.",
                   "There are no completed deliveries in this selection to calculate OTD.",
                   "No hay entregas finalizadas en esta selección para calcular el OTD."),
    "sd.poucas_transp": ("Há poucas entregas neste recorte para comparar transportadoras. Escolha a visão 'Acumulado no ano'.",
                         "There are too few deliveries in this selection to compare carriers. Choose the 'Year to date' view.",
                         "Hay pocas entregas en esta selección para comparar transportistas. Elige la vista 'Acumulado del año'."),
    "sd.sem_entregas": ("Não há entregas despachadas neste recorte.", "There are no dispatched deliveries in this selection.",
                        "No hay entregas despachadas en esta selección."),
    "sd.poucos_cds": ("Há poucos pedidos neste recorte para comparar os CDs. Escolha a visão 'Acumulado no ano'.",
                      "There are too few orders in this selection to compare DCs. Choose the 'Year to date' view.",
                      "Hay pocos pedidos en esta selección para comparar los CD. Elige la vista 'Acumulado del año'."),
    "sd.sem_pedidos": ("Não há pedidos neste recorte.", "There are no orders in this selection.",
                       "No hay pedidos en esta selección."),
    # ---- bridge ----------------------------------------------------------
    "bridge.favoravel": ("Favorável", "Favorable", "Favorable"),
    "bridge.desfavoravel": ("Desfavorável", "Unfavorable", "Desfavorable"),
    "bridge.total": ("Total do período", "Period total", "Total del período"),
    "bridge.escala": ("Escala a partir de {v}. ", "Scale starts at {v}. ", "Escala desde {v}. "),
    "bridge.mix": ("Impacto de cada grupo = contribuição para a variação, incluindo a mudança do peso dele no total. ",
                   "Each group's impact = its contribution to the change, including the shift in its weight in the total. ",
                   "Impacto de cada grupo = contribución a la variación, incluido el cambio de su peso en el total. "),
    "bridge.moeda": ("Valores na moeda local ({m}).", "Values in local currency ({m}).", "Valores en moneda local ({m})."),
    "bridge.ver_tabela": ("Ver tabela", "Show table", "Ver tabla"),
    "bridge.col_fator": ("Fator", "Factor", "Factor"),
    "bridge.col_impacto": ("Impacto", "Impact", "Impacto"),
    "bridge.col_efeito": ("Efeito", "Effect", "Efecto"),
    "bridge.partida": ("Ponto de partida", "Starting point", "Punto de partida"),
    "bridge.var_total": ("Variação total {v}", "Total change {v}", "Variación total {v}"),
    "bridge.legenda": ("{pais} · por {q} · vs {c} · variação {v}", "{pais} · by {q} · vs {c} · change {v}",
                       "{pais} · por {q} · vs {c} · variación {v}"),
    "bridge.titulo_fatores": ("volume × ticket", "volume × order value", "volumen × ticket"),
    "bridge.titulo_por": ("por {q}", "by {q}", "por {q}"),
    "bridge.volume": ("Volume de pedidos", "Order volume", "Volumen de pedidos"),
    "bridge.ticket": ("Ticket médio", "Average order value", "Ticket promedio"),
    "bridge.outros": ("Outros ({n})", "Others ({n})", "Otros ({n})"),
    "bridge.q.fatores": ("volume × ticket médio", "volume × average order value", "volumen × ticket promedio"),
    "bridge.q.segmento": ("segmento", "segment", "segmento"),
    "bridge.q.regiao": ("região", "region", "región"),
    "bridge.q.canal": ("canal", "channel", "canal"),
    "bridge.q.prioridade": ("prioridade", "priority", "prioridad"),
    "bridge.q.cd": ("centro de distribuição", "distribution center", "centro de distribución"),
    "bridge.q.transportadora": ("transportadora", "carrier", "transportista"),
    "bridge.q.modal": ("modal", "transport mode", "modo de transporte"),
    "bridge.c.ano_anterior": ("ano anterior", "prior year", "año anterior"),
    "bridge.c.mes_anterior": ("mês anterior", "prior month", "mes anterior"),
}

_IDX = {"pt": 0, "en": 1, "es": 2}


def idioma(valor) -> str:
    """Normaliza um código de idioma ('en-US' → 'en'); desconhecido vira o padrão."""
    v = (valor or "").strip().lower()[:2]
    return v if v in IDIOMAS else PADRAO


def t(chave: str, lang: str = PADRAO, **kw) -> str:
    textos = TEXTOS.get(chave)
    if textos is None:
        return chave.split(".", 1)[-1] if chave.startswith("cat.") else chave
    s = textos[_IDX.get(lang, 0)]
    return s.format(**kw) if kw else s


def categoria(valor: str, lang: str) -> str:
    """Valor categórico da base (segmento, modal...) no idioma; nomes próprios passam direto."""
    return t(f"cat.{valor}", lang)


# --------------------------------------------------------------------------- #
# Números e datas
# --------------------------------------------------------------------------- #

def num(x: float, casas: int, lang: str) -> str:
    cfg = IDIOMAS[lang]
    s = f"{abs(x):,.{casas}f}".replace(",", "\0").replace(".", cfg["dec"]).replace("\0", cfg["mil"])
    return ("-" if x < 0 else "") + s


def compacto(x: float, lang: str) -> str:
    cfg = IDIOMAS[lang]
    for lim, suf in cfg["compacto"]:
        if abs(x) >= lim:
            return f"{num(x / lim, 1, lang)}{' ' if cfg['espaco'] else ''}{suf}"
    return num(x, 0, lang)


def mes_label(idx: int, lang: str, com_ano: bool = True) -> str:
    ano, mes = divmod(idx, 12)
    nome = IDIOMAS[lang]["meses"][mes]
    return IDIOMAS[lang]["mes_ano"].format(m=nome, a=str(ano)[2:]) if com_ano else nome


def rotulo_janela(meses: list[int], lang: str) -> str:
    if len(meses) == 1:
        return mes_label(meses[0], lang)
    mesmo_ano = meses[0] // 12 == meses[-1] // 12
    return f"{mes_label(meses[0], lang, com_ano=not mesmo_ano)}–{mes_label(meses[-1], lang)}"


def data_curta(d: date | datetime, lang: str) -> str:
    return IDIOMAS[lang]["data"].format(d=f"{d.day:02d}", m=f"{d.month:02d}", a=d.year)


def data_hora(d: datetime, lang: str) -> str:
    return f"{data_curta(d, lang)} {d:%H:%M}"


# --------------------------------------------------------------------------- #
# Pacote para a página
# --------------------------------------------------------------------------- #

def pacote_cliente(lang: str) -> dict:
    """Textos e convenções que o JavaScript usa (só o idioma pedido)."""
    cfg = IDIOMAS[lang]
    return {
        "lang": lang,
        "html": cfg["html"],
        "dec": cfg["dec"], "mil": cfg["mil"], "espaco": cfg["espaco"],
        "compacto": cfg["compacto"], "meses": cfg["meses"], "mes_ano": cfg["mes_ano"], "data": cfg["data"],
        "pp": cfg["pp"],
        "t": {k: v[_IDX[lang]] for k, v in TEXTOS.items() if not k.startswith(("srv.", "bridge."))},
        "idiomas": [{"id": k, "nome": v["nome"]} for k, v in IDIOMAS.items()],
    }
