# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

`acoes-analyzer-agent` is a Brazilian stock (ações) investment analysis agent. It applies fundamentalist analysis principles (à la Warren Buffett / Benjamin Graham) to evaluate whether stocks are undervalued, fairly priced, or overvalued. Built on the Anthropic SDK with an MCP server for Yahoo Finance data.

## Environment Setup

This project uses **uv** for package/environment management and **Python 3.12**.

```bash
uv sync          # install dependencies into .venv
uv add <pkg>     # add a dependency
uv run <cmd>     # run a command inside the venv
```

Activate the venv manually if needed: `source .venv/bin/activate`

A valid `ANTHROPIC_API_KEY` must be set in `.env` or in the shell environment.

## Running the Agent

```bash
make run
# or directly:
uv run python agents/agent.py
```

## Running the MCP Server standalone

```bash
uv run python mcp/yfinance_mcp.py   # starts the MCP server via stdio
```

The MCP server is auto-registered in `.claude/settings.json` (name: `yfinance`) and starts automatically when Claude Code opens the project.

## Architecture

```
agents/
  agent.py                          # CLI agent — agentic loop with tool use
mcp/
  yfinance_mcp.py                   # MCP server — Yahoo Finance integration (FastMCP)
prompts/
  acoes-analyzer-agent.md           # Core system prompt for the analysis agent
  acoes-analyzer-skill.md           # Prompt variant used by the Claude Code skill
.claude/
  settings.json                     # MCP server registration
  skills/acoes-analyzer/SKILL.md    # Claude Code skill — fundamentalist analysis
pyproject.toml                      # Project metadata and dependencies (uv)
Makefile                            # make run → uv run python agents/agent.py
```

## Agent (`agents/agent.py`)

- Model: `claude-opus-4-7` with **adaptive thinking** (`effort=high`)
- System prompt loaded from `prompts/acoes-analyzer-agent.md` with `cache_control: ephemeral` (5-min TTL) to reduce latency across turns
- Maintains full conversation history within a session
- Dispatches tool calls synchronously via `execute_tool()`, wrapping the async yfinance functions with `asyncio.run()`

## MCP Server (`mcp/yfinance_mcp.py`)

FastMCP-based server named `yfinance`. All tools auto-append the `.SA` suffix for B3 tickers. Available tools:

| Tool | Description |
|---|---|
| `yfinance_get_quote` | Current price, daily change, market cap, 52-week high/low |
| `yfinance_get_company_info` | Company profile, sector, industry, business description |
| `yfinance_get_indicators` | P/L, P/VP, EV/EBITDA, DY, ROE, margins, Net Debt/EBITDA |
| `yfinance_get_income_statement` | Annual P&L: revenue, gross profit, EBITDA, net income, margins |
| `yfinance_get_balance_sheet` | Balance sheet: assets, equity, gross/net debt, cash |
| `yfinance_get_cash_flow` | Cash flow: operating CF, CapEx, FCF (Free Cash Flow) |
| `yfinance_get_price_history` | OHLCV history with configurable period and interval |
| `yfinance_compare_stocks` | Side-by-side comparison of up to 5 stocks |

All tools accept `response_format: "markdown"` (default) or `"json"`.

## Core Prompt (`prompts/acoes-analyzer-agent.md`)

The agent's analytical framework. Defines a six-pillar methodology:

1. **Quantitative** — Revenue growth, margins, ROE/ROIC, FCF, P/L, P/VP, EV/EBITDA, Dividend Yield
2. **Qualitative** — Business model, competitive moat, governance, management quality
3. **Macroeconomic** — Interest rates, inflation, FX exposure
4. **Valuation** — DCF, comparable multiples, margin of safety
5. **Risks** — Sector, regulatory, financial, operational
6. **Conclusion** — Buy/Hold/Sell recommendation with investment horizon

Output structure: Resumo Executivo → Indicadores Financeiros → Análise do Negócio → Cenário Macroeconômico → Valuation → Riscos → Conclusão.

This prompt is the source of truth for what the agent analyzes and how it responds.
