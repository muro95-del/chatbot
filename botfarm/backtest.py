"""Schneller Backtest einer Strategie auf vergangenen Kursen."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .bot import Account
from .strategies import atr, exit_levels, signal


def backtest(genome: dict, df: pd.DataFrame, fee: float, slippage: float, warmup: int = 0,
             funding_per_bar: float = 0.0, exits: dict | None = None) -> dict:
    """Ergebnis der Strategie, bewertet nur auf den Kerzen ab `warmup`.
    `exits`: Stop-Loss/Take-Profit nach ATR wie im Betrieb (siehe FarmConfig.exits)."""
    close = df["close"].to_numpy(dtype=float)
    pos = signal(genome, df)
    pos[:warmup] = 0.0
    leverage, side = int(genome.get("leverage", 1)), (-1 if genome.get("side") == "short" else 1)
    if leverage > 1 or side < 0 or exits:
        return _backtest_loop(df, pos, fee, slippage, warmup, funding_per_bar, leverage, side, exits)
    held = np.concatenate([[0.0], pos[:-1]])  # Position wirkt erst ab der naechsten Kerze
    price_ret = np.concatenate([[0.0], close[1:] / close[:-1] - 1])
    trades = np.abs(np.diff(np.concatenate([[0.0], pos])))
    returns = held * price_ret - trades * (fee + slippage)
    equity = np.cumprod(1 + returns)
    n_trades = int(trades.sum() // 2)
    return _stats(equity, n_trades)


def _backtest_loop(df, pos, fee, slippage, warmup, funding_per_bar, leverage, side, exits) -> dict:
    """Kerze fuer Kerze mit demselben Konto wie im Betrieb: Liquidation am unguenstigsten Kurs der
    Kerze, Stop-Loss vor Take-Profit (vorsichtig), danach erst wieder einsteigen, wenn das Signal aus war."""
    close = df["close"].to_numpy(dtype=float)
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    adverse, favour = (low, high) if side > 0 else (high, low)
    atr_values = atr(df, exits["period"]) if exits else None
    acct = Account(cash=1.0)
    equity, trades, rearm = [], 0, False
    stop, targets, done = 0.0, [], 0
    for t in range(warmup, len(close)):
        price = close[t]
        if acct.units:
            if acct.liquidated(adverse[t]):
                acct.liquidate()
                equity.append(acct.equity(price))
                break
            acct.funding(price, funding_per_bar)
            if exits:
                if side * (adverse[t] - stop) <= 0:  # Stop-Loss
                    acct.close_part(1.0, stop, fee, slippage)
                    rearm = True
                else:
                    while acct.units and done < len(targets) and side * (favour[t] - targets[done]) >= 0:
                        last = done == len(targets) - 1
                        acct.close_part(1.0 if last else exits["fraction"], targets[done], fee, slippage)
                        stop, done = acct.entry, done + 1  # Rest abgesichert: Stop-Loss auf Einstieg
                        rearm = rearm or last
        target = pos[t]
        if rearm:
            if target < 0.5:
                rearm = False
            target = 0.0 if not acct.units else target
        flat = acct.units == 0
        acct.set_target(target, price, fee, slippage, leverage, side)
        if flat and acct.units:
            trades += 1
            if exits:
                stop, targets = exit_levels(acct.entry, float(atr_values[t]), side, exits)
                done = 0
        equity.append(acct.equity(price))
    return _stats(np.asarray(equity or [1.0]), int(trades))


def _stats(equity: np.ndarray, n_trades: int) -> dict:
    returns = np.diff(np.concatenate([[1.0], equity])) / np.concatenate([[1.0], equity[:-1]]).clip(min=1e-12)
    peak = np.maximum.accumulate(np.concatenate([[1.0], equity]))[1:]
    max_dd = float(np.max(1 - equity / peak)) if len(equity) else 0.0
    total = float(equity[-1] - 1) if len(equity) else 0.0
    std = returns.std()
    sharpe = float(returns.mean() / std * np.sqrt(len(returns))) if std > 0 else 0.0
    return {
        "return": total,
        "max_drawdown": max_dd,
        "trades": n_trades,
        "sharpe": sharpe,
        "score": total - 0.5 * max_dd,  # Gewinn zaehlt, Einbrueche kosten Punkte
    }
