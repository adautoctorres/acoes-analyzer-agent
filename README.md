# Agente Fundamentalista de Ações Brasileiras (B3)

Agente de IA para análise fundamentalista de ações da B3, inspirado na metodologia de Warren Buffett e Benjamin Graham. Avalia se uma ação está subvalorizada, precificada justa ou sobrevalorizada com base em dados financeiros reais via Yahoo Finance.

## Funcionalidades

- Análise fundamentalista completa: receita, margens, ROE/ROIC, FCL, P/L, P/VP, EV/EBITDA, Dividend Yield
- Valuation por DCF e múltiplos comparáveis com margem de segurança
- Comparativo entre múltiplas ações (peer comparison)
- Análise de risco setorial, regulatório e financeiro
- Recomendação de Comprar / Manter / Vender com horizonte de investimento
- Loop conversacional com histórico de contexto na sessão

## Pré-requisitos

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- Chave de API da Anthropic (`ANTHROPIC_API_KEY`)

## Instalação

```bash
git clone <repo>
cd acoes-analyzer-agent

cp .env.example .env          # edite e adicione sua ANTHROPIC_API_KEY
uv sync                       # instala dependências no .venv
```

## Uso

```bash
make run
# ou diretamente:
uv run python agents/agent.py
```

Exemplo de interação:

```
Você: Analise PETR4
Você: Compare PETR4, VALE3 e ITUB4
Você: BBAS3 está barata?
Você: sair
```

## Arquitetura

```
agents/
  agent.py                            # CLI — loop agentico com tool use
mcp/
  yfinance_mcp.py                     # Servidor MCP — integração Yahoo Finance
prompts/
  acoes-fundamentalista-analyzer.md   # System prompt com metodologia de análise
.claude/
  settings.json                       # Registro automático do servidor MCP
  skills/acoes-analyzer/SKILL.md      # Skill do Claude Code
pyproject.toml
```

### Ferramentas disponíveis

| Ferramenta | Descrição |
|---|---|
| `yfinance_get_quote` | Cotação atual, variação, market cap, máx/mín 52 semanas |
| `yfinance_get_company_info` | Perfil, setor, indústria, descrição do negócio |
| `yfinance_get_indicators` | P/L, P/VP, EV/EBITDA, DY, ROE, margens, Dívida/EBITDA |
| `yfinance_get_income_statement` | DRE anual: receita, EBITDA, lucro líquido, margens |
| `yfinance_get_balance_sheet` | Balanço: ativos, PL, dívida bruta/líquida, caixa |
| `yfinance_get_cash_flow` | CF operacional, CapEx, FCL — base para DCF |
| `yfinance_get_price_history` | Histórico OHLCV com período e intervalo configuráveis |
| `yfinance_compare_stocks` | Comparativo lado a lado de até 5 ações |

### Modelo

Usa `claude-opus-4-7` com **adaptive thinking** (`effort=high`) e prompt cacheado (TTL 5 min) para reduzir latência e custo nas interações seguintes.

## Variáveis de ambiente

| Variável | Descrição |
|---|---|
| `ANTHROPIC_API_KEY` | Chave de API da Anthropic (obrigatória) |

## Metodologia de análise

O agente aplica seis pilares analíticos:

1. **Quantitativo** — Crescimento de receita, margens, ROE/ROIC, FCL, múltiplos de mercado
2. **Qualitativo** — Modelo de negócio, vantagem competitiva (moat), governança
3. **Macroeconômico** — Juros, inflação, exposição cambial
4. **Valuation** — DCF, múltiplos comparáveis, margem de segurança
5. **Riscos** — Setorial, regulatório, financeiro, operacional
6. **Conclusão** — Recomendação com horizonte de investimento
