#!/usr/bin/env python3
"""
Agente fundamentalista local para análise de ações brasileiras (B3).

System prompt : prompts/acoes-analyzer-agent.md
Ferramentas   : yfinance via mcp/yfinance_mcp.py  (8 tools)
Modelo        : claude-opus-4-7  (adaptive thinking, effort=high)

Uso:
    uv run python agents/agent.py
    ANTHROPIC_API_KEY=sk-... uv run python agents/agent.py
"""

import asyncio
import sys
from pathlib import Path

import anthropic

ROOT = Path(__file__).parent.parent

# Adiciona mcp/ ao path para importar yfinance_mcp sem conflito com o pacote mcp instalado
sys.path.insert(0, str(ROOT / "mcp"))
from yfinance_mcp import (
    CompareInput,
    FinancialStatementInput,
    PriceHistoryInput,
    TickerInput,
    yfinance_compare_stocks,
    yfinance_get_balance_sheet,
    yfinance_get_cash_flow,
    yfinance_get_company_info,
    yfinance_get_income_statement,
    yfinance_get_indicators,
    yfinance_get_price_history,
    yfinance_get_quote,
)

# ---------------------------------------------------------------------------
# Definição das ferramentas (JSON Schema → Anthropic tool_use)
# ---------------------------------------------------------------------------

TOOLS: list[dict] = [
    {
        "name": "yfinance_get_quote",
        "description": (
            "Cotação atual da ação: preço, variação do dia, abertura, "
            "mín/máx 52 semanas, market cap e volume médio 3 meses."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {
                    "type": "string",
                    "description": "Ticker B3 (ex: 'PETR4', 'VALE3'). Sufixo .SA adicionado automaticamente.",
                },
                "response_format": {
                    "type": "string",
                    "enum": ["markdown", "json"],
                    "description": "Formato de saída. Padrão: 'markdown'.",
                },
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "yfinance_get_company_info",
        "description": (
            "Perfil da empresa: setor, indústria, país, cidade, "
            "nº de funcionários, website e descrição do negócio."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "Ticker B3 (ex: 'PETR4')."},
                "response_format": {"type": "string", "enum": ["markdown", "json"]},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "yfinance_get_indicators",
        "description": (
            "Indicadores fundamentalistas: P/L (trailing e forward), P/VP, EV/EBITDA, "
            "EV/Receita, PEG, Dividend Yield, DPA, ROE, ROA, margens bruta/operacional/"
            "líquida, Dívida Líq./EBITDA, crescimento de receita e lucro YoY, beta."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "Ticker B3 (ex: 'PETR4')."},
                "response_format": {"type": "string", "enum": ["markdown", "json"]},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "yfinance_get_income_statement",
        "description": (
            "DRE anual: receita total, lucro bruto, EBITDA, lucro líquido, "
            "margem bruta e margem líquida. Útil para calcular CAGR e tendências."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "Ticker B3 (ex: 'PETR4')."},
                "periodos": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 8,
                    "description": "Nº de períodos anuais (1–8). Padrão: 4.",
                },
                "response_format": {"type": "string", "enum": ["markdown", "json"]},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "yfinance_get_balance_sheet",
        "description": (
            "Balanço patrimonial anual: total de ativos, patrimônio líquido, "
            "dívida bruta, caixa e dívida líquida. Essencial para avaliar alavancagem."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "Ticker B3 (ex: 'PETR4')."},
                "periodos": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 8,
                    "description": "Nº de períodos anuais (1–8). Padrão: 4.",
                },
                "response_format": {"type": "string", "enum": ["markdown", "json"]},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "yfinance_get_cash_flow",
        "description": (
            "Fluxo de caixa anual: CF operacional, CF investimentos, "
            "CF financiamentos, CapEx e FCL (Fluxo de Caixa Livre). "
            "Fundamental para valuation por DCF."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "Ticker B3 (ex: 'PETR4')."},
                "periodos": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 8,
                    "description": "Nº de períodos anuais (1–8). Padrão: 4.",
                },
                "response_format": {"type": "string", "enum": ["markdown", "json"]},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "yfinance_get_price_history",
        "description": (
            "Histórico de preços OHLCV com retorno total do período. "
            "Útil para análise técnica, volatilidade e tendências de longo prazo."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "Ticker B3 (ex: 'PETR4')."},
                "periodo": {
                    "type": "string",
                    "enum": ["1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max"],
                    "description": "Período do histórico. Padrão: '1y'.",
                },
                "intervalo": {
                    "type": "string",
                    "enum": ["1m", "5m", "15m", "30m", "1h", "1d", "1wk", "1mo"],
                    "description": "Intervalo entre candles. Padrão: '1d'.",
                },
                "response_format": {"type": "string", "enum": ["markdown", "json"]},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "yfinance_compare_stocks",
        "description": (
            "Comparativo de múltiplas ações (máx. 5) lado a lado: "
            "P/L, P/VP, EV/EBITDA, Dividend Yield, ROE, margem líquida, beta e market cap. "
            "Ideal para peer comparison (análise comparativa por setor)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "tickers": {
                    "type": "string",
                    "description": "Tickers separados por vírgula (ex: 'PETR4,VALE3,ITUB4'). Máx. 5 tickers.",
                },
                "response_format": {"type": "string", "enum": ["markdown", "json"]},
            },
            "required": ["tickers"],
        },
    },
]

# ---------------------------------------------------------------------------
# Execução das ferramentas
# ---------------------------------------------------------------------------


def _run(coro):
    """Executa uma corrotina assíncrona a partir de contexto síncrono."""
    return asyncio.run(coro)


def execute_tool(name: str, tool_input: dict) -> str:
    """Despacha chamada de ferramenta para a função yfinance correspondente."""
    rf = tool_input.get("response_format", "markdown")
    ticker = tool_input.get("ticker", "")
    try:
        if name == "yfinance_get_quote":
            return _run(yfinance_get_quote(TickerInput(ticker=ticker, response_format=rf)))

        if name == "yfinance_get_company_info":
            return _run(yfinance_get_company_info(TickerInput(ticker=ticker, response_format=rf)))

        if name == "yfinance_get_indicators":
            return _run(yfinance_get_indicators(TickerInput(ticker=ticker, response_format=rf)))

        if name == "yfinance_get_income_statement":
            return _run(yfinance_get_income_statement(
                FinancialStatementInput(
                    ticker=ticker,
                    periodos=tool_input.get("periodos", 4),
                    response_format=rf,
                )
            ))

        if name == "yfinance_get_balance_sheet":
            return _run(yfinance_get_balance_sheet(
                FinancialStatementInput(
                    ticker=ticker,
                    periodos=tool_input.get("periodos", 4),
                    response_format=rf,
                )
            ))

        if name == "yfinance_get_cash_flow":
            return _run(yfinance_get_cash_flow(
                FinancialStatementInput(
                    ticker=ticker,
                    periodos=tool_input.get("periodos", 4),
                    response_format=rf,
                )
            ))

        if name == "yfinance_get_price_history":
            return _run(yfinance_get_price_history(
                PriceHistoryInput(
                    ticker=ticker,
                    periodo=tool_input.get("periodo", "1y"),
                    intervalo=tool_input.get("intervalo", "1d"),
                    response_format=rf,
                )
            ))

        if name == "yfinance_compare_stocks":
            return _run(yfinance_compare_stocks(
                CompareInput(
                    tickers=tool_input.get("tickers", ""),
                    response_format=rf,
                )
            ))

        return f'{{"error": "Ferramenta não encontrada: {name}"}}'

    except Exception as exc:
        return f'{{"error": "Falha na execução de {name}: {exc}"}}'


# ---------------------------------------------------------------------------
# Loop agentico
# ---------------------------------------------------------------------------


def run_turn(
    client: anthropic.Anthropic,
    system: list,
    messages: list,
) -> tuple[str, list]:
    """
    Executa um turno do usuário até o agente retornar end_turn.
    Lida com quantas chamadas de ferramenta forem necessárias.
    Retorna (texto final, histórico atualizado).
    """
    history = list(messages)

    while True:
        response = client.messages.create(
            model="claude-opus-4-7",
            max_tokens=16000,
            thinking={"type": "adaptive"},
            output_config={"effort": "high"},
            system=system,
            tools=TOOLS,
            messages=history,
        )

        # Adiciona a resposta do assistente ao histórico (inclui thinking blocks)
        history.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":
            text = "\n".join(b.text for b in response.content if b.type == "text")
            return text, history

        if response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    print(f"  → {block.name}({block.input})", flush=True)
                    result = execute_tool(block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    })
            history.append({"role": "user", "content": tool_results})
            continue

        # stop_reason inesperado
        text = "\n".join(b.text for b in response.content if b.type == "text")
        return text, history


# ---------------------------------------------------------------------------
# CLI principal
# ---------------------------------------------------------------------------


def main() -> None:
    client = anthropic.Anthropic()

    prompt_path = ROOT / "prompts" / "acoes-analyzer-agent.md"
    system_text = prompt_path.read_text(encoding="utf-8")

    # System prompt cacheado — TTL 5 min; reutilizado em toda a sessão
    system = [
        {
            "type": "text",
            "text": system_text,
            "cache_control": {"type": "ephemeral"},
        }
    ]

    print("╔══════════════════════════════════════════════════════╗")
    print("║  Agente Fundamentalista — Ações Brasileiras (B3)     ║")
    print("║  Modelo : claude-opus-4-7                            ║")
    print("║  Tools  : 8 ferramentas yfinance                     ║")
    print("║  Digite 'sair' para encerrar                         ║")
    print("╚══════════════════════════════════════════════════════╝\n")

    messages: list = []

    while True:
        try:
            user_input = input("Você: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nEncerrando.")
            break

        if not user_input:
            continue

        if user_input.lower() in ("sair", "exit", "quit"):
            print("Encerrando agente.")
            break

        messages.append({"role": "user", "content": user_input})

        print("\nAgente:", flush=True)
        response_text, messages = run_turn(client, system, messages)
        print(response_text)
        print()


if __name__ == "__main__":
    main()
