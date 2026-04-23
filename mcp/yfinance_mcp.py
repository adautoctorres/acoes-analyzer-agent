#!/usr/bin/env python3
"""
MCP Server para análise fundamentalista de ações brasileiras via Yahoo Finance.
Utiliza o ticker com sufixo .SA (ex: PETR4.SA) conforme padrão do Yahoo Finance.
"""

import asyncio
import json
from enum import Enum
from typing import Any, Optional

import yfinance as yf
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field, field_validator

mcp = FastMCP("yfinance_mcp")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalize_ticker(ticker: str) -> str:
    """Garante sufixo .SA para tickers da B3."""
    t = ticker.upper().strip()
    if not t.endswith(".SA"):
        t = f"{t}.SA"
    return t


async def _fetch(func, *args, **kwargs):
    """Executa chamadas síncronas do yfinance em thread separada."""
    return await asyncio.to_thread(func, *args, **kwargs)


def _safe_float(value: Any) -> Optional[float]:
    """Converte para float sem lançar exceção."""
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _fmt_number(value: Any, decimals: int = 2, suffix: str = "") -> str:
    """Formata número para exibição. Retorna 'N/D' se inválido."""
    v = _safe_float(value)
    if v is None:
        return "N/D"
    if abs(v) >= 1e9:
        return f"{v / 1e9:.{decimals}f}B{suffix}"
    if abs(v) >= 1e6:
        return f"{v / 1e6:.{decimals}f}M{suffix}"
    return f"{v:.{decimals}f}{suffix}"


def _fmt_pct(value: Any) -> str:
    """Formata percentual. yfinance retorna frações (0.15 = 15%)."""
    v = _safe_float(value)
    if v is None:
        return "N/D"
    return f"{v * 100:.2f}%"


def _error(message: str) -> str:
    return json.dumps({"error": message})


# ---------------------------------------------------------------------------
# Shared input models
# ---------------------------------------------------------------------------

class ResponseFormat(str, Enum):
    MARKDOWN = "markdown"
    JSON = "json"


class TickerInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

    ticker: str = Field(
        ...,
        description="Ticker da ação (ex: 'PETR4', 'VALE3', 'ITUB4'). Sufixo .SA é adicionado automaticamente.",
        min_length=3,
        max_length=10,
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Formato de saída: 'markdown' (legível) ou 'json' (estruturado).",
    )

    @field_validator("ticker")
    @classmethod
    def validate_ticker(cls, v: str) -> str:
        return v.upper().strip()


# ---------------------------------------------------------------------------
# Tool 1: Cotação atual
# ---------------------------------------------------------------------------

@mcp.tool(
    name="yfinance_get_quote",
    annotations={
        "title": "Cotação Atual da Ação",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def yfinance_get_quote(params: TickerInput) -> str:
    """Retorna cotação atual, variação do dia, volume e valor de mercado da ação.

    Args:
        params (TickerInput): ticker (ex: 'PETR4') e response_format.

    Returns:
        str: Preço atual, variação %, volume, market cap e 52w high/low.

    Exemplos:
        - "Qual o preço de VALE3?" → ticker="VALE3"
        - "Cotação da ITUB4" → ticker="ITUB4"
    """
    sym = _normalize_ticker(params.ticker)
    try:
        info = await _fetch(lambda: yf.Ticker(sym).fast_info)
        full = await _fetch(lambda: yf.Ticker(sym).info)

        price = _safe_float(info.last_price)
        prev_close = _safe_float(info.previous_close)
        change_pct = ((price - prev_close) / prev_close * 100) if price and prev_close else None

        data = {
            "ticker": sym,
            "nome": full.get("longName") or full.get("shortName", "N/D"),
            "preco_atual": price,
            "variacao_dia_pct": round(change_pct, 2) if change_pct is not None else None,
            "abertura": _safe_float(info.open),
            "minimo_dia": _safe_float(info.day_low),
            "maximo_dia": _safe_float(info.day_high),
            "minimo_52s": _safe_float(info.year_low),
            "maximo_52s": _safe_float(info.year_high),
            "volume": info.three_month_average_volume,
            "market_cap": _safe_float(info.market_cap),
            "moeda": full.get("currency", "BRL"),
        }

        if params.response_format == ResponseFormat.JSON:
            return json.dumps(data, ensure_ascii=False, indent=2)

        chg = f"{data['variacao_dia_pct']:+.2f}%" if data["variacao_dia_pct"] is not None else "N/D"
        return (
            f"# {data['nome']} ({sym})\n\n"
            f"| Campo | Valor |\n|---|---|\n"
            f"| Preço Atual | {_fmt_number(data['preco_atual'])} {data['moeda']} |\n"
            f"| Variação Dia | {chg} |\n"
            f"| Abertura | {_fmt_number(data['abertura'])} |\n"
            f"| Mín/Máx Dia | {_fmt_number(data['minimo_dia'])} / {_fmt_number(data['maximo_dia'])} |\n"
            f"| Mín/Máx 52s | {_fmt_number(data['minimo_52s'])} / {_fmt_number(data['maximo_52s'])} |\n"
            f"| Market Cap | {_fmt_number(data['market_cap'])} |\n"
            f"| Vol. Médio 3M | {_fmt_number(data['volume'])} |\n"
        )
    except Exception as e:
        return _error(f"Não foi possível obter cotação para {sym}: {e}")


# ---------------------------------------------------------------------------
# Tool 2: Informações da empresa
# ---------------------------------------------------------------------------

@mcp.tool(
    name="yfinance_get_company_info",
    annotations={
        "title": "Informações da Empresa",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def yfinance_get_company_info(params: TickerInput) -> str:
    """Retorna descrição do negócio, setor, indústria, país, nº de funcionários e website.

    Útil para a análise qualitativa: modelo de negócio, posicionamento e governança.

    Args:
        params (TickerInput): ticker e response_format.

    Returns:
        str: Perfil completo da empresa incluindo descrição do negócio.
    """
    sym = _normalize_ticker(params.ticker)
    try:
        info = await _fetch(lambda: yf.Ticker(sym).info)

        data = {
            "ticker": sym,
            "nome": info.get("longName") or info.get("shortName", "N/D"),
            "setor": info.get("sector", "N/D"),
            "industria": info.get("industry", "N/D"),
            "pais": info.get("country", "N/D"),
            "cidade": info.get("city", "N/D"),
            "funcionarios": info.get("fullTimeEmployees"),
            "website": info.get("website", "N/D"),
            "descricao": info.get("longBusinessSummary", "N/D"),
        }

        if params.response_format == ResponseFormat.JSON:
            return json.dumps(data, ensure_ascii=False, indent=2)

        func = f"{data['funcionarios']:,}" if data["funcionarios"] else "N/D"
        return (
            f"# {data['nome']} ({sym})\n\n"
            f"**Setor:** {data['setor']}  \n"
            f"**Indústria:** {data['industria']}  \n"
            f"**País/Cidade:** {data['pais']} / {data['cidade']}  \n"
            f"**Funcionários:** {func}  \n"
            f"**Website:** {data['website']}\n\n"
            f"## Descrição do Negócio\n\n{data['descricao']}\n"
        )
    except Exception as e:
        return _error(f"Não foi possível obter informações de {sym}: {e}")


# ---------------------------------------------------------------------------
# Tool 3: Indicadores fundamentalistas
# ---------------------------------------------------------------------------

@mcp.tool(
    name="yfinance_get_indicators",
    annotations={
        "title": "Indicadores Fundamentalistas",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def yfinance_get_indicators(params: TickerInput) -> str:
    """Retorna os principais indicadores fundamentalistas para valuation e análise.

    Inclui: P/L, P/VP, EV/EBITDA, Dividend Yield, ROE, margem líquida,
    dívida líquida/EBITDA, beta, PEG ratio e crescimento de lucro.

    Args:
        params (TickerInput): ticker e response_format.

    Returns:
        str: Tabela de múltiplos e indicadores de rentabilidade/endividamento.
    """
    sym = _normalize_ticker(params.ticker)
    try:
        info = await _fetch(lambda: yf.Ticker(sym).info)

        # Calcula Dívida Líquida / EBITDA
        total_debt = _safe_float(info.get("totalDebt"))
        cash = _safe_float(info.get("totalCash"))
        ebitda = _safe_float(info.get("ebitda"))
        net_debt = (total_debt - cash) if total_debt is not None and cash is not None else None
        net_debt_ebitda = (net_debt / ebitda) if net_debt is not None and ebitda and ebitda != 0 else None

        data = {
            "ticker": sym,
            # Múltiplos de valuation
            "p_l": _safe_float(info.get("trailingPE")),
            "p_l_forward": _safe_float(info.get("forwardPE")),
            "p_vp": _safe_float(info.get("priceToBook")),
            "ev_ebitda": _safe_float(info.get("enterpriseToEbitda")),
            "ev_receita": _safe_float(info.get("enterpriseToRevenue")),
            "peg_ratio": _safe_float(info.get("pegRatio")),
            # Rentabilidade
            "dividend_yield": _safe_float(info.get("dividendYield")),
            "dividendo_por_acao": _safe_float(info.get("trailingAnnualDividendRate")),
            "roe": _safe_float(info.get("returnOnEquity")),
            "roa": _safe_float(info.get("returnOnAssets")),
            "margem_bruta": _safe_float(info.get("grossMargins")),
            "margem_operacional": _safe_float(info.get("operatingMargins")),
            "margem_liquida": _safe_float(info.get("profitMargins")),
            # Endividamento
            "divida_liquida_ebitda": round(net_debt_ebitda, 2) if net_debt_ebitda is not None else None,
            "ebitda": ebitda,
            # Crescimento
            "crescimento_receita_yoy": _safe_float(info.get("revenueGrowth")),
            "crescimento_lucro_yoy": _safe_float(info.get("earningsGrowth")),
            # Mercado
            "beta": _safe_float(info.get("beta")),
            "market_cap": _safe_float(info.get("marketCap")),
            "enterprise_value": _safe_float(info.get("enterpriseValue")),
        }

        if params.response_format == ResponseFormat.JSON:
            return json.dumps(data, ensure_ascii=False, indent=2)

        return (
            f"# Indicadores Fundamentalistas — {sym}\n\n"
            f"## Múltiplos de Valuation\n"
            f"| Indicador | Valor |\n|---|---|\n"
            f"| P/L (trailing) | {_fmt_number(data['p_l'])} |\n"
            f"| P/L (forward) | {_fmt_number(data['p_l_forward'])} |\n"
            f"| P/VP | {_fmt_number(data['p_vp'])} |\n"
            f"| EV/EBITDA | {_fmt_number(data['ev_ebitda'])} |\n"
            f"| EV/Receita | {_fmt_number(data['ev_receita'])} |\n"
            f"| PEG Ratio | {_fmt_number(data['peg_ratio'])} |\n\n"
            f"## Rentabilidade\n"
            f"| Indicador | Valor |\n|---|---|\n"
            f"| Dividend Yield | {_fmt_pct(data['dividend_yield'])} |\n"
            f"| DPA (anual) | {_fmt_number(data['dividendo_por_acao'])} |\n"
            f"| ROE | {_fmt_pct(data['roe'])} |\n"
            f"| ROA | {_fmt_pct(data['roa'])} |\n"
            f"| Margem Bruta | {_fmt_pct(data['margem_bruta'])} |\n"
            f"| Margem Operacional | {_fmt_pct(data['margem_operacional'])} |\n"
            f"| Margem Líquida | {_fmt_pct(data['margem_liquida'])} |\n\n"
            f"## Endividamento & Crescimento\n"
            f"| Indicador | Valor |\n|---|---|\n"
            f"| Dívida Líq./EBITDA | {_fmt_number(data['divida_liquida_ebitda'])} |\n"
            f"| EBITDA | {_fmt_number(data['ebitda'])} |\n"
            f"| Cresc. Receita YoY | {_fmt_pct(data['crescimento_receita_yoy'])} |\n"
            f"| Cresc. Lucro YoY | {_fmt_pct(data['crescimento_lucro_yoy'])} |\n"
            f"| Beta | {_fmt_number(data['beta'])} |\n"
        )
    except Exception as e:
        return _error(f"Não foi possível obter indicadores de {sym}: {e}")


# ---------------------------------------------------------------------------
# Tool 4: Demonstração de resultado (DRE)
# ---------------------------------------------------------------------------

class FinancialStatementInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

    ticker: str = Field(..., description="Ticker da ação (ex: 'PETR4', 'VALE3').", min_length=3, max_length=10)
    periodos: int = Field(default=4, description="Nº de períodos anuais a retornar (1–8).", ge=1, le=8)
    response_format: ResponseFormat = Field(default=ResponseFormat.MARKDOWN)

    @field_validator("ticker")
    @classmethod
    def validate_ticker(cls, v: str) -> str:
        return v.upper().strip()


@mcp.tool(
    name="yfinance_get_income_statement",
    annotations={
        "title": "Demonstração de Resultado (DRE)",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def yfinance_get_income_statement(params: FinancialStatementInput) -> str:
    """Retorna a DRE anual: receita, lucro bruto, EBITDA, lucro líquido e margens.

    Útil para calcular CAGR de receita e lucro, analisar evolução de margens e
    identificar tendências de crescimento.

    Args:
        params (FinancialStatementInput): ticker, nº de períodos e response_format.

    Returns:
        str: DRE anual com receita, lucro bruto, EBITDA, lucro líquido e margens.
    """
    sym = _normalize_ticker(params.ticker)
    try:
        ticker_obj = yf.Ticker(sym)
        financials = await _fetch(lambda: ticker_obj.financials)

        if financials is None or financials.empty:
            return _error(f"DRE não disponível para {sym}.")

        cols = financials.columns[:params.periodos]
        rows = []
        for col in cols:
            year = col.year if hasattr(col, "year") else str(col)[:4]
            f = financials[col]

            receita = _safe_float(f.get("Total Revenue"))
            lucro_bruto = _safe_float(f.get("Gross Profit"))
            ebitda = _safe_float(f.get("EBITDA"))
            lucro_liq = _safe_float(f.get("Net Income"))

            rows.append({
                "ano": year,
                "receita": receita,
                "lucro_bruto": lucro_bruto,
                "ebitda": ebitda,
                "lucro_liquido": lucro_liq,
                "margem_bruta_pct": (lucro_bruto / receita * 100) if receita and lucro_bruto else None,
                "margem_liquida_pct": (lucro_liq / receita * 100) if receita and lucro_liq else None,
            })

        if params.response_format == ResponseFormat.JSON:
            return json.dumps({"ticker": sym, "dre": rows}, ensure_ascii=False, indent=2)

        lines = [f"# DRE Anual — {sym}\n"]
        lines.append("| Ano | Receita | Lucro Bruto | EBITDA | Lucro Líq. | Mg.Bruta | Mg.Líq. |")
        lines.append("|---|---|---|---|---|---|---|")
        for r in rows:
            lines.append(
                f"| {r['ano']} "
                f"| {_fmt_number(r['receita'])} "
                f"| {_fmt_number(r['lucro_bruto'])} "
                f"| {_fmt_number(r['ebitda'])} "
                f"| {_fmt_number(r['lucro_liquido'])} "
                f"| {_fmt_number(r['margem_bruta_pct'])}% "
                f"| {_fmt_number(r['margem_liquida_pct'])}% |"
            )
        return "\n".join(lines)
    except Exception as e:
        return _error(f"Erro ao obter DRE de {sym}: {e}")


# ---------------------------------------------------------------------------
# Tool 5: Balanço patrimonial
# ---------------------------------------------------------------------------

@mcp.tool(
    name="yfinance_get_balance_sheet",
    annotations={
        "title": "Balanço Patrimonial",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def yfinance_get_balance_sheet(params: FinancialStatementInput) -> str:
    """Retorna o balanço patrimonial anual: ativos, patrimônio líquido, dívida bruta e líquida.

    Essencial para avaliar alavancagem, solidez financeira e calcular P/VP.

    Args:
        params (FinancialStatementInput): ticker, nº de períodos e response_format.

    Returns:
        str: Balanço com total de ativos, PL, dívida bruta, caixa e dívida líquida.
    """
    sym = _normalize_ticker(params.ticker)
    try:
        ticker_obj = yf.Ticker(sym)
        balance = await _fetch(lambda: ticker_obj.balance_sheet)

        if balance is None or balance.empty:
            return _error(f"Balanço não disponível para {sym}.")

        cols = balance.columns[:params.periodos]
        rows = []
        for col in cols:
            year = col.year if hasattr(col, "year") else str(col)[:4]
            b = balance[col]

            total_assets = _safe_float(b.get("Total Assets"))
            equity = _safe_float(b.get("Stockholders Equity") or b.get("Total Equity Gross Minority Interest"))
            total_debt = _safe_float(b.get("Total Debt") or b.get("Long Term Debt"))
            cash = _safe_float(b.get("Cash And Cash Equivalents") or b.get("Cash Cash Equivalents And Short Term Investments"))
            net_debt = (total_debt - cash) if total_debt is not None and cash is not None else None

            rows.append({
                "ano": year,
                "total_ativos": total_assets,
                "patrimonio_liquido": equity,
                "divida_bruta": total_debt,
                "caixa": cash,
                "divida_liquida": net_debt,
            })

        if params.response_format == ResponseFormat.JSON:
            return json.dumps({"ticker": sym, "balanco": rows}, ensure_ascii=False, indent=2)

        lines = [f"# Balanço Patrimonial — {sym}\n"]
        lines.append("| Ano | Total Ativos | Patrim. Líq. | Dívida Bruta | Caixa | Dívida Líq. |")
        lines.append("|---|---|---|---|---|---|")
        for r in rows:
            lines.append(
                f"| {r['ano']} "
                f"| {_fmt_number(r['total_ativos'])} "
                f"| {_fmt_number(r['patrimonio_liquido'])} "
                f"| {_fmt_number(r['divida_bruta'])} "
                f"| {_fmt_number(r['caixa'])} "
                f"| {_fmt_number(r['divida_liquida'])} |"
            )
        return "\n".join(lines)
    except Exception as e:
        return _error(f"Erro ao obter balanço de {sym}: {e}")


# ---------------------------------------------------------------------------
# Tool 6: Fluxo de caixa
# ---------------------------------------------------------------------------

@mcp.tool(
    name="yfinance_get_cash_flow",
    annotations={
        "title": "Fluxo de Caixa",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def yfinance_get_cash_flow(params: FinancialStatementInput) -> str:
    """Retorna o fluxo de caixa anual: operacional, investimentos, CapEx e FCF (Fluxo de Caixa Livre).

    FCL = Caixa Operacional - CapEx. Fundamental para valuation por DCF.

    Args:
        params (FinancialStatementInput): ticker, nº de períodos e response_format.

    Returns:
        str: DFC com CF operacional, CF investimentos, CapEx e FCL.
    """
    sym = _normalize_ticker(params.ticker)
    try:
        ticker_obj = yf.Ticker(sym)
        cf = await _fetch(lambda: ticker_obj.cashflow)

        if cf is None or cf.empty:
            return _error(f"Fluxo de caixa não disponível para {sym}.")

        cols = cf.columns[:params.periodos]
        rows = []
        for col in cols:
            year = col.year if hasattr(col, "year") else str(col)[:4]
            c = cf[col]

            op_cf = _safe_float(c.get("Operating Cash Flow") or c.get("Cash Flow From Continuing Operating Activities"))
            capex = _safe_float(c.get("Capital Expenditure"))
            inv_cf = _safe_float(c.get("Investing Cash Flow") or c.get("Cash Flow From Continuing Investing Activities"))
            fin_cf = _safe_float(c.get("Financing Cash Flow") or c.get("Cash Flow From Continuing Financing Activities"))
            fcf_raw = _safe_float(c.get("Free Cash Flow"))
            # FCL calculado se não disponível diretamente
            fcf = fcf_raw if fcf_raw is not None else (
                (op_cf + capex) if op_cf is not None and capex is not None else None
            )

            rows.append({
                "ano": year,
                "cf_operacional": op_cf,
                "cf_investimentos": inv_cf,
                "cf_financiamentos": fin_cf,
                "capex": capex,
                "fcl": fcf,
            })

        if params.response_format == ResponseFormat.JSON:
            return json.dumps({"ticker": sym, "fluxo_caixa": rows}, ensure_ascii=False, indent=2)

        lines = [f"# Fluxo de Caixa — {sym}\n"]
        lines.append("| Ano | CF Operacional | CF Investimentos | CF Financiamentos | CapEx | FCL |")
        lines.append("|---|---|---|---|---|---|")
        for r in rows:
            lines.append(
                f"| {r['ano']} "
                f"| {_fmt_number(r['cf_operacional'])} "
                f"| {_fmt_number(r['cf_investimentos'])} "
                f"| {_fmt_number(r['cf_financiamentos'])} "
                f"| {_fmt_number(r['capex'])} "
                f"| {_fmt_number(r['fcl'])} |"
            )
        return "\n".join(lines)
    except Exception as e:
        return _error(f"Erro ao obter fluxo de caixa de {sym}: {e}")


# ---------------------------------------------------------------------------
# Tool 7: Histórico de preços
# ---------------------------------------------------------------------------

class PriceHistoryInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

    ticker: str = Field(..., description="Ticker da ação (ex: 'PETR4').", min_length=3, max_length=10)
    periodo: str = Field(
        default="1y",
        description=(
            "Período: '1d', '5d', '1mo', '3mo', '6mo', '1y', '2y', '5y', '10y', 'ytd', 'max'. "
            "Padrão: '1y'."
        ),
    )
    intervalo: str = Field(
        default="1d",
        description=(
            "Intervalo entre candles: '1m','5m','15m','30m','1h','1d','1wk','1mo'. "
            "Padrão: '1d'."
        ),
    )
    response_format: ResponseFormat = Field(default=ResponseFormat.MARKDOWN)

    @field_validator("ticker")
    @classmethod
    def validate_ticker(cls, v: str) -> str:
        return v.upper().strip()

    @field_validator("periodo")
    @classmethod
    def validate_periodo(cls, v: str) -> str:
        valid = {"1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max"}
        if v not in valid:
            raise ValueError(f"Período inválido. Use um de: {', '.join(sorted(valid))}")
        return v

    @field_validator("intervalo")
    @classmethod
    def validate_intervalo(cls, v: str) -> str:
        valid = {"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h", "1d", "5d", "1wk", "1mo", "3mo"}
        if v not in valid:
            raise ValueError(f"Intervalo inválido. Use um de: {', '.join(sorted(valid))}")
        return v


@mcp.tool(
    name="yfinance_get_price_history",
    annotations={
        "title": "Histórico de Preços",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def yfinance_get_price_history(params: PriceHistoryInput) -> str:
    """Retorna o histórico de preços OHLCV (abertura, máxima, mínima, fechamento, volume).

    Útil para análise técnica, cálculo de retorno no período, volatilidade e
    identificação de tendências de longo prazo.

    Args:
        params (PriceHistoryInput): ticker, período, intervalo e response_format.

    Returns:
        str: Histórico de preços com OHLCV. Para markdown, retorna os 20 candles mais recentes
             + resumo do período. Para JSON, retorna todos os dados.

    Exemplos:
        - "Preço da PETR4 no último ano" → ticker="PETR4", periodo="1y"
        - "Cotação semanal VALE3 em 5 anos" → ticker="VALE3", periodo="5y", intervalo="1wk"
    """
    sym = _normalize_ticker(params.ticker)
    try:
        hist = await _fetch(
            lambda: yf.Ticker(sym).history(period=params.periodo, interval=params.intervalo)
        )

        if hist is None or hist.empty:
            return _error(f"Histórico não disponível para {sym} com período={params.periodo}.")

        # Calcula retorno total do período
        first_close = float(hist["Close"].iloc[0])
        last_close = float(hist["Close"].iloc[-1])
        retorno = (last_close - first_close) / first_close * 100

        if params.response_format == ResponseFormat.JSON:
            records = []
            for idx, row in hist.iterrows():
                records.append({
                    "data": str(idx)[:10],
                    "abertura": round(float(row["Open"]), 2),
                    "maximo": round(float(row["High"]), 2),
                    "minimo": round(float(row["Low"]), 2),
                    "fechamento": round(float(row["Close"]), 2),
                    "volume": int(row["Volume"]),
                })
            return json.dumps({
                "ticker": sym,
                "periodo": params.periodo,
                "intervalo": params.intervalo,
                "retorno_pct": round(retorno, 2),
                "candles": records,
            }, ensure_ascii=False, indent=2)

        # Markdown: resumo + últimos 20 candles
        recent = hist.tail(20)
        lines = [
            f"# Histórico de Preços — {sym}",
            f"**Período:** {params.periodo} | **Intervalo:** {params.intervalo}  ",
            f"**Retorno no período:** {retorno:+.2f}%  ",
            f"**Primeiro fechamento:** {first_close:.2f} | **Último fechamento:** {last_close:.2f}\n",
            "*(Exibindo os 20 candles mais recentes)*\n",
            "| Data | Abertura | Máxima | Mínima | Fechamento | Volume |",
            "|---|---|---|---|---|---|",
        ]
        for idx, row in recent.iterrows():
            lines.append(
                f"| {str(idx)[:10]} "
                f"| {row['Open']:.2f} "
                f"| {row['High']:.2f} "
                f"| {row['Low']:.2f} "
                f"| {row['Close']:.2f} "
                f"| {_fmt_number(row['Volume'])} |"
            )
        return "\n".join(lines)
    except Exception as e:
        return _error(f"Erro ao obter histórico de {sym}: {e}")


# ---------------------------------------------------------------------------
# Tool 8: Comparação entre ações
# ---------------------------------------------------------------------------

class CompareInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

    tickers: str = Field(
        ...,
        description="Tickers separados por vírgula (ex: 'PETR4,VALE3,ITUB4'). Máx. 5 tickers.",
    )
    response_format: ResponseFormat = Field(default=ResponseFormat.MARKDOWN)

    @field_validator("tickers")
    @classmethod
    def validate_tickers(cls, v: str) -> str:
        items = [t.strip().upper() for t in v.split(",") if t.strip()]
        if len(items) < 2:
            raise ValueError("Informe ao menos 2 tickers para comparação.")
        if len(items) > 5:
            raise ValueError("Máximo de 5 tickers por comparação.")
        return ",".join(items)


@mcp.tool(
    name="yfinance_compare_stocks",
    annotations={
        "title": "Comparar Múltiplas Ações",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def yfinance_compare_stocks(params: CompareInput) -> str:
    """Compara indicadores fundamentalistas de múltiplas ações lado a lado.

    Útil para análise por múltiplos comparativos (peer comparison), etapa
    essencial do valuation relativo conforme metodologia fundamentalista.

    Args:
        params (CompareInput): tickers separados por vírgula (ex: 'PETR4,VALE3') e response_format.

    Returns:
        str: Tabela comparativa com P/L, P/VP, EV/EBITDA, DY, ROE, margem líquida e beta.

    Exemplos:
        - "Compare PETR4 com VALE3 e ITUB4" → tickers="PETR4,VALE3,ITUB4"
        - "Análise peer dos bancos: ITUB4, BBDC4, BBAS3" → tickers="ITUB4,BBDC4,BBAS3"
    """
    tickers = [_normalize_ticker(t) for t in params.tickers.split(",")]

    async def _get_info(sym: str) -> dict:
        try:
            info = await _fetch(lambda: yf.Ticker(sym).info)
            return {"ticker": sym, "info": info, "error": None}
        except Exception as e:
            return {"ticker": sym, "info": {}, "error": str(e)}

    results = await asyncio.gather(*[_get_info(t) for t in tickers])

    rows = []
    for r in results:
        if r["error"]:
            rows.append({"ticker": r["ticker"], "erro": r["error"]})
            continue
        info = r["info"]
        rows.append({
            "ticker": r["ticker"],
            "nome": (info.get("shortName") or info.get("longName") or "N/D")[:25],
            "p_l": _safe_float(info.get("trailingPE")),
            "p_vp": _safe_float(info.get("priceToBook")),
            "ev_ebitda": _safe_float(info.get("enterpriseToEbitda")),
            "dy": _safe_float(info.get("dividendYield")),
            "roe": _safe_float(info.get("returnOnEquity")),
            "margem_liq": _safe_float(info.get("profitMargins")),
            "beta": _safe_float(info.get("beta")),
            "market_cap": _safe_float(info.get("marketCap")),
        })

    if params.response_format == ResponseFormat.JSON:
        return json.dumps({"comparacao": rows}, ensure_ascii=False, indent=2)

    lines = ["# Comparação Fundamentalista\n"]
    lines.append("| Ticker | Nome | P/L | P/VP | EV/EBITDA | DY | ROE | Mg.Líq. | Beta | Mkt Cap |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        if "erro" in r:
            lines.append(f"| {r['ticker']} | ERRO: {r['erro'][:30]} | - | - | - | - | - | - | - | - |")
            continue
        lines.append(
            f"| {r['ticker']} "
            f"| {r['nome']} "
            f"| {_fmt_number(r['p_l'])} "
            f"| {_fmt_number(r['p_vp'])} "
            f"| {_fmt_number(r['ev_ebitda'])} "
            f"| {_fmt_pct(r['dy'])} "
            f"| {_fmt_pct(r['roe'])} "
            f"| {_fmt_pct(r['margem_liq'])} "
            f"| {_fmt_number(r['beta'])} "
            f"| {_fmt_number(r['market_cap'])} |"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    mcp.run()
