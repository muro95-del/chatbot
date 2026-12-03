"""Dashboard fuer die Bot-Farm.  Start:  streamlit run dashboard.py"""

from __future__ import annotations

import json
import os

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from botfarm import Farm, FarmConfig, data, strategies
from botfarm.cli import STATE_DIR
from botfarm.farm import WARMUP

STATE_FILE = os.path.join(STATE_DIR, "state.json")
LIVE_FILE = os.path.join(STATE_DIR, "live.json")
NEWS_FILE = os.path.join(STATE_DIR, "news.json")
CHART_FILE = os.path.join(STATE_DIR, "chart.json")
LEVEL_COLORS = {"tp": "#0ca30c", "secure": "#199e70", "trail": "#c98500", "sl": "#ec835a", "botstop": "#a0522d",
                "liq": "#d03b3b"}
BLUE, ORANGE = "#2a78d6", "#eb6834"
STATUS = {"active": "🟢 aktiv", "probation": "🟡 Probezeit", "dead": "⚫ gestorben"}
EVENT = {"stop": "🛑 Stop-Loss", "tp": "🎯 Take-Profit", "news": "📰 Nachricht", "birth": "🐣 Geburt", "activate": "✅ Start", "secure": "🔒 Sicherung", "death": "💀 Tod",
         "halt": "⛔ Halt", "wait": "⏳ Warten", "llm_error": "⚠️ Claude"}

st.set_page_config(page_title="Bot-Farm", page_icon="🤖", layout="wide")


@st.cache_data(show_spinner="Simulation läuft …")
def demo_state(seed: int, capital: float) -> dict:
    symbols = ("BTC/USDT", "ETH/USDT", "SOL/USDT")
    frames = data.synthetic_frames(symbols, 8000, seed=seed)
    first = WARMUP + 1000
    config = FarmConfig(start_capital=capital, seed=seed, symbols=symbols, max_leverage=3, allow_short=True, start_bots=3)
    farm = Farm.start(config, frames, first - 1)
    for i in range(first, 8000):
        farm.step(frames, i)
    state = farm.to_dict()
    state["events"] = farm.events
    return state


def render_news(farm: Farm) -> None:
    st.subheader("Nachrichten")
    if not os.path.exists(NEWS_FILE):
        st.write("Noch keine Nachrichten gelesen.")
        return
    with open(NEWS_FILE) as fh:
        feed = json.load(fh)
    note = f"Zuletzt gelesen: {feed['updated']} · Bewertung: {feed['method']}"
    if feed.get("errors"):
        note += " · nicht erreichbar: " + ", ".join(feed["errors"])
    st.caption(note)
    if feed["method"] != "Claude":
        st.caption("Ohne ANTHROPIC_API_KEY werden nur Stichwörter gezählt. Das ist grob und erkennt keinen Zusammenhang.")
    rows = [
        {"Zeit": _local(pd.to_datetime(item["published"], unit="s")).strftime("%d.%m. %H:%M"),
         "Quelle": item["source"],
         "Nachricht": item["title"],
         "Wirkung": ", ".join(f"{c} {v:+.1f}" for c, v in (item.get("coins") or {}).items()) or "–",
         "Wichtigkeit": item.get("importance", 0.0),
         "Begründung": item.get("reason", "")}
        for item in feed["items"][:40]
    ]
    if not rows:
        st.write("Noch keine Nachrichten gelesen.")
        return
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
        "Wichtigkeit": st.column_config.ProgressColumn(min_value=0.0, max_value=1.0, format="%.1f")})
    st.caption(f"Ein Bot steigt nicht ein und schließt seine Position, wenn die Stimmung für seinen Coin "
               f"stärker als {farm.config.news_block:.1f} gegen seine Richtung steht. Zeiten in deutscher Zeit.")


def _side(trade: dict) -> str:
    text = "Short" if trade["side"] == "short" else "Long"
    return text + (f" {trade['leverage']}x" if trade["leverage"] > 1 else "")


def _price(value) -> str:
    return "–" if value is None else f"{value:,.6g}"


TZ = "Europe/Berlin"  # der Bot rechnet in UTC, angezeigt wird deutsche Zeit


def _local(values):
    """UTC-Zeit(en) in deutsche Zeit umrechnen (ohne Zeitzonen-Angabe, fuer Tabellen und Diagramme)."""
    ts = pd.to_datetime(values)
    if isinstance(ts, pd.Timestamp):
        return ts.tz_localize("UTC").tz_convert(TZ).tz_localize(None)
    return ts.dt.tz_localize("UTC").dt.tz_convert(TZ).dt.tz_localize(None)


def _when(ts) -> str:
    return _local(ts).strftime("%d.%m. %H:%M:%S") if ts else "–"


def render_positions(farm: Farm) -> None:
    st.subheader("Offene Positionen")
    rows = []
    for b in farm.alive:
        trade = b.open_trade
        if not trade:
            continue
        price = farm.price_of(b)
        acct = b.shadow if b.status == "probation" else b.account
        value = max(acct.margin + acct.units * (price - acct.entry), 0.0)
        pnl = value + trade["proceeds"] - trade["invested"]
        levels = {lv["name"]: _price(lv["price"]) for lv in farm.levels(b)}
        rows.append({
            "Bot": b.id, "Coin": trade["symbol"].split("/")[0],
            "Richtung": _side(trade) + (" (Spielgeld)" if trade["paper"] else ""),
            "Eingestiegen": _when(trade["entry_ts"]), "Einstieg": trade["entry_price"], "Aktuell": price,
            "Einsatz": trade["invested"], "Ergebnis": pnl, "Ergebnis %": pnl / trade["invested"] * 100,
            "Stop-Loss": levels.get("Stop-Loss", "–"),
            "Take-Profit 1": levels.get("Take-Profit 1", "✓" if trade.get("tp_done") else "–"),
            "Take-Profit 2": levels.get("Take-Profit 2", "–"),
            "Gewinn-Stufe": levels.get("Gewinn-Stufe", "–"), "Bot-Stopp": levels.get("Bot-Stopp", "–"),
            "Liquidation": levels.get("Liquidation", "–"), "Teilverkäufe": len(trade["partials"]),
        })
    waiting = [b for b in farm.alive if not b.open_trade]
    if not rows:
        st.write("Gerade ist kein Bot investiert. Alle warten auf ein Einstiegssignal.")
    else:
        price = st.column_config.NumberColumn(format="%.6g")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
            **{k: price for k in ("Einstieg", "Aktuell")},
            "Einsatz": st.column_config.NumberColumn(format="%.2f"),
            "Ergebnis": st.column_config.NumberColumn(format="%+.2f"),
            "Ergebnis %": st.column_config.NumberColumn(format="%+.2f %%"),
        })
    if waiting:
        st.caption("Ohne Position, warten auf ein Signal: " + ", ".join(
            f"Bot {b.id} ({farm.symbol_of(b).split('/')[0]})" for b in waiting))
    st.caption("Stop-Loss und Take-Profit gelten je Trade und richten sich nach der normalen Schwankung des Coins "
               "(ATR). Bei Take-Profit 1 wird die Hälfte verkauft und der Stop-Loss auf den Einstieg gezogen, bei "
               "Take-Profit 2 der Rest. Gewinn-Stufe: dort legt der Bot Gewinn in den Tresor. Bot-Stopp: verliert "
               "das Bot-Konto 30 % vom Höchststand, stirbt der Bot. Sonst steigt der Bot nach dem Signal der "
               "Strategie aus. Zeiten in deutscher Zeit.")


def render_chart(farm: Farm) -> None:
    if not os.path.exists(CHART_FILE) or not farm.bots:
        return
    with open(CHART_FILE) as fh:
        chart = json.load(fh)
    st.subheader("Chart je Bot")
    bots = sorted(farm.bots, key=lambda b: (not b.alive, b.open_trade is None, b.id))
    labels = {f"Bot {b.id} · {farm.symbol_of(b)} · " + ("investiert" if b.open_trade else "wartet" if b.alive else "tot"): b
              for b in bots}
    bot = labels[st.selectbox("Bot auswählen", list(labels), key="chart_bot")]
    data = chart.get(farm.symbol_of(bot))
    if not data or not data.get("candles"):
        st.write("Für diesen Coin liegen noch keine Kurse vor.")
        return
    candles = pd.DataFrame(data["candles"][-60:], columns=["Zeit", "Open", "High", "Low", "Close"])
    candles["Zeit"] = _local(candles["Zeit"])
    ticks = pd.DataFrame(data.get("ticks") or [], columns=["Zeit", "Kurs"])
    ticks["Zeit"] = _local(ticks["Zeit"])
    ticks = ticks[ticks["Zeit"] >= candles["Zeit"].iloc[-1]]
    start = candles["Zeit"].iloc[0]

    layers = []
    wick = alt.Chart(candles).mark_rule(color="#8a8a86").encode(
        x=alt.X("Zeit:T", title=None), y=alt.Y("Low:Q", title=None, scale=alt.Scale(zero=False)), y2="High:Q")
    body = alt.Chart(candles).mark_bar(size=5).encode(
        x="Zeit:T", y="Open:Q", y2="Close:Q",
        color=alt.condition("datum.Close >= datum.Open", alt.value(BLUE), alt.value(ORANGE)),
        tooltip=[alt.Tooltip("Zeit:T", format="%d.%m. %H:%M"), alt.Tooltip("Open:Q", format=".6g"),
                 alt.Tooltip("High:Q", format=".6g"), alt.Tooltip("Low:Q", format=".6g"),
                 alt.Tooltip("Close:Q", format=".6g")])
    layers += [wick, body]
    if len(ticks):
        layers.append(alt.Chart(ticks).mark_line(color=BLUE, strokeWidth=2).encode(
            x="Zeit:T", y="Kurs:Q", tooltip=[alt.Tooltip("Zeit:T", format="%H:%M:%S"), alt.Tooltip("Kurs:Q", format=".6g")]))

    lo = min(candles["Low"].min(), ticks["Kurs"].min() if len(ticks) else np.inf)
    hi = max(candles["High"].max(), ticks["Kurs"].max() if len(ticks) else -np.inf)
    pad = (hi - lo) * 0.6 or hi * 0.01
    all_levels = farm.levels(bot)
    near = [lv for lv in all_levels if lo - pad <= lv["price"] <= hi + pad]
    far = [lv for lv in all_levels if lv not in near]
    domain = [min([lo] + [lv["price"] for lv in near]) * 0.999, max([hi] + [lv["price"] for lv in near]) * 1.001]
    layers[0] = layers[0].encode(y=alt.Y("Low:Q", title=None, scale=alt.Scale(domain=domain, clamp=True)))
    levels = pd.DataFrame(near)
    if len(levels):
        levels["Farbe"] = levels["kind"].map(LEVEL_COLORS)
        rule = alt.Chart(levels).mark_rule(strokeDash=[6, 4], strokeWidth=2).encode(
            y="price:Q", color=alt.Color("Farbe:N", scale=None),
            tooltip=["name:N", alt.Tooltip("price:Q", format=".6g"), "note:N"])
        text = alt.Chart(levels).mark_text(align="left", dx=4, dy=-7, fontWeight="bold").encode(
            x=alt.value(0), y="price:Q", text="name:N", color=alt.Color("Farbe:N", scale=None))
        layers += [rule, text]

    marks = []
    for t in bot.trades:
        if _local(t["entry_ts"]) >= start:
            marks.append({"Zeit": t["entry_ts"], "Kurs": t["entry_price"], "Art": "Einstieg " + _side(t), "Form": "triangle-up"})
        for part in t["partials"]:
            if _local(part["ts"]) >= start:
                marks.append({"Zeit": part["ts"], "Kurs": part["price"], "Art": "Teilverkauf: " + part["reason"], "Form": "diamond"})
        if t["exit_ts"] and _local(t["exit_ts"]) >= start:
            marks.append({"Zeit": t["exit_ts"], "Kurs": t["exit_price"],
                          "Art": f"Ausstieg ({t['pnl']:+.2f}): {t['reason']}", "Form": "triangle-down"})
    if marks:
        marks = pd.DataFrame(marks)
        marks["Zeit"] = _local(marks["Zeit"])
        layers.append(alt.Chart(marks).mark_point(size=160, filled=True, color="#0b0b0b", stroke="white", strokeWidth=2).encode(
            x="Zeit:T", y="Kurs:Q", shape=alt.Shape("Form:N", scale=None),
            tooltip=[alt.Tooltip("Zeit:T", format="%d.%m. %H:%M:%S"), alt.Tooltip("Kurs:Q", format=".6g"), "Art:N"]))
    st.altair_chart(alt.layer(*layers).properties(height=420), width="stretch")
    if far:
        st.caption("Außerhalb des Bildausschnitts: " + " · ".join(f"{lv['name']} bei {_price(lv['price'])}" for lv in far))
    st.caption(f"{strategies.describe(bot.genome)} · ▲ Einstieg · ◆ Teilverkauf (Gewinn gesichert) · ▼ Ausstieg · "
               "gestrichelt: Take-Profit und Gewinn-Stufe (grün), Gewinn-Sicherung (gelb), Stop-Loss (orange), "
               "Bot-Stopp (braun), Liquidation (rot). "
               "Zeiten in deutscher Zeit.")


def render_trades(farm: Farm) -> None:
    st.subheader("Trades")
    rows = []
    for b in farm.bots:
        for t in b.trades:
            rows.append({
                "Bot": b.id, "Coin": t["symbol"].split("/")[0],
                "Richtung": _side(t) + (" (Spielgeld)" if t["paper"] else ""),
                "Eingestiegen": _when(t["entry_ts"]), "Einstieg": t["entry_price"],
                "Teilverkäufe": " · ".join(f"{_when(p['ts'])} zu {p['price']:.6g}" for p in t["partials"]) or "–",
                "Ausgestiegen": _when(t["exit_ts"]) if t["exit_ts"] else "läuft noch",
                "Ausstieg": _price(t["exit_price"]), "Ergebnis": "–" if t["pnl"] is None else f"{t['pnl']:+.2f}",
                "Grund": t["reason"] or "–",
                "_sort": t["exit_ts"] or "9999",
            })
    if not rows:
        st.write("Noch keine Trades.")
        return
    table = pd.DataFrame(rows).sort_values(["_sort", "Eingestiegen"], ascending=False).drop(columns="_sort")
    price = st.column_config.NumberColumn(format="%.6g")
    st.dataframe(table, hide_index=True, width="stretch", column_config={"Einstieg": price})


def render(farm: Farm, demo: bool, real: dict | None = None) -> None:
    start = farm.config.start_capital
    total = farm.total_wealth()
    in_bots = sum(farm.equity_of(b) for b in farm.alive)

    if demo:
        st.info("Demo mit künstlichen Zufallskursen. Sie zeigt nur die Mechanik und sagt nichts über echte Gewinne aus.")
    if farm.halted:
        st.error(f"Farm angehalten: {farm.halted}")
    if not demo:
        kurse = " · ".join(f"{sym.split('/')[0]} **{_price(p)}**" for sym, p in farm.prices.items())
        st.caption(f"Kurse: {kurse} · zuletzt aktualisiert: {_when(getattr(farm, 'tick_ts', None) or farm.last_ts)}")
    st.caption(f"Letzte Kerze: {_when(farm.last_ts) if not demo else farm.last_ts} · {farm.bar_count} Kerzen verarbeitet"
               + ("" if real else " · nur Spielgeld"))

    if real and real.get("account"):
        acct = real["account"]
        coins = acct.get("coins") or {acct.get("base", ""): acct.get("base_total", 0.0)}
        by_coin = {s.split("/")[0]: p for s, p in farm.prices.items()}
        worth = acct["quote_total"] + sum(v * by_coin.get(c, 0.0) for c, v in coins.items())
        st.subheader("Dein Bitget-Konto")
        a = st.columns(4)
        a[0].metric(f"Gesamtwert ({acct['quote']})", f"{worth:,.2f}")
        a[1].metric(f"{acct['quote']} gesamt", f"{acct['quote_total']:,.2f}")
        a[2].metric(f"{acct['quote']} frei", f"{acct['quote_free']:,.2f}")
        held = ", ".join(f"{v:.6f} {c}" for c, v in coins.items() if v) or "keine"
        a[3].metric("Coins im Konto", held if len(held) < 24 else f"{sum(1 for v in coins.values() if v)} Coins")
        st.caption(f"Direkt von Bitget gelesen um {acct['ts']} (Handelskonto, nur die Coins des Bots: {held}). "
                   "Der Bot nutzt davon nur sein Budget.")
    elif real:
        st.warning("Der echte Kontostand konnte noch nicht von Bitget gelesen werden. Schau ins Bot-Fenster.")
    if real:
        units = real["units"] if isinstance(real["units"], dict) else {real.get("symbol", ""): real["units"]}
        value = real["cash"] + sum(u * farm.prices.get(sym, 0.0) for sym, u in units.items())
        armed = bool(real["orders"]) and real["orders"][-1]["real"]
        st.success(
            f"**Anteil des Bots** · Wert {value:,.2f} bei Budget {real['budget']:,.2f} "
            f"({value / real['budget'] - 1:+.1%}) · Gebühren {real['fees']:,.2f} · {len(real['orders'])} Orders"
            + ("" if armed or not real["orders"] else " · Probelauf, es wurde nichts abgeschickt")
        )
        st.caption("Die Zahlen darunter sind die Buchführung der Farm. Sie weicht leicht vom echten Konto ab, "
                   "weil echte Ausführungen nie genau zum Schlusskurs passieren.")

    cols = st.columns(5)
    cols[0].metric("Gesamtvermögen", f"{total:,.2f}", f"{total / start - 1:+.1%} seit Start")
    cols[1].metric("Gesichert (Tresor)", f"{farm.vault:,.2f}")
    cols[2].metric("In Bots", f"{in_bots:,.2f}")
    cols[3].metric("Freie Reserve", f"{farm.treasury:,.2f}")
    cols[4].metric("Bots am Leben", len(farm.alive), f"{len(farm.bots) - len(farm.alive)} gestorben", delta_color="off", delta_arrow="off")

    render_positions(farm)
    if not demo:
        render_chart(farm)
    render_trades(farm)

    st.subheader("Vermögen im Zeitverlauf")
    log = farm.wealth_log + [{"ts": farm.last_ts, "total": total, "vault": farm.vault}]
    history = pd.DataFrame(log).drop_duplicates("ts", keep="last")
    if len(history) < 2:
        st.write("Noch zu wenig Verlauf. Der erste Punkt kommt nach einer Woche Laufzeit.")
    else:
        history["Zeit"] = _local(history["ts"])
        long = history.rename(columns={"total": "Gesamtvermögen", "vault": "Gesichert"}).melt(
            "Zeit", ["Gesamtvermögen", "Gesichert"], "Reihe", "Betrag")
        chart = (
            alt.Chart(long)
            .mark_line(strokeWidth=2)
            .encode(
                x=alt.X("Zeit:T", title=None),
                y=alt.Y("Betrag:Q", title=None),
                color=alt.Color("Reihe:N", title=None,
                                scale=alt.Scale(domain=["Gesamtvermögen", "Gesichert"], range=[BLUE, ORANGE]),
                                legend=alt.Legend(orient="top")),
                tooltip=[alt.Tooltip("Zeit:T", format="%d.%m.%Y %H:%M"), "Reihe:N", alt.Tooltip("Betrag:Q", format=",.2f")],
            )
            .properties(height=320)
        )
        st.altair_chart(chart, width="stretch")

    if farm.bots:
        st.subheader("Gewinn je Bot")
        profit = pd.DataFrame([
            {"Bot": f"Bot {b.id} · {farm.symbol_of(b).split('/')[0]}"
                    + (" Short" if b.side < 0 else "") + (f" {b.leverage}x" if b.leverage > 1 else "")
                    + ("" if b.alive else " †"),
             "Gewinn": round(farm.profit_of(b), 2),
             "Ergebnis": "Gewinn" if farm.profit_of(b) >= 0 else "Verlust",
             "Strategie": strategies.describe(b.genome)}
            for b in farm.bots
        ]).sort_values("Gewinn", ascending=False)
        lo, hi = min(0.0, profit["Gewinn"].min()), max(0.0, profit["Gewinn"].max())
        span = (hi - lo) or 1.0  # Platz links und rechts, damit die Zahlen nicht an die Achse stossen
        base = alt.Chart(profit).encode(
            y=alt.Y("Bot:N", sort=list(profit["Bot"]), title=None, axis=alt.Axis(labelLimit=260)),
            x=alt.X("Gewinn:Q", title=None, scale=alt.Scale(domain=[lo - span * 0.15, hi + span * 0.15])),
            tooltip=["Bot:N", alt.Tooltip("Gewinn:Q", format="+,.2f"), "Strategie:N"],
        )
        bars = base.mark_bar(cornerRadiusEnd=4, size=16).encode(
            color=alt.Color("Ergebnis:N", title=None, legend=alt.Legend(orient="top"),
                            scale=alt.Scale(domain=["Gewinn", "Verlust"], range=[BLUE, ORANGE])))
        text = alt.Text("Gewinn:Q", format="+,.2f")
        plus = base.transform_filter("datum.Gewinn >= 0").mark_text(align="left", dx=5).encode(text=text)
        minus = base.transform_filter("datum.Gewinn < 0").mark_text(align="right", dx=-5).encode(text=text)
        st.altair_chart((bars + plus + minus).properties(height=alt.Step(30)), width="stretch")
        st.caption("Gewinn = Konto + bereits Gesichertes + an Kinder Gegebenes − Startgeld. † = gestorben.")

    if not demo and farm.market:
        st.subheader("Markt live")
        rows = [
            {"Coin": sym.split("/")[0],
             "Kurs": farm.prices.get(sym, m["price"]),
             "24 h": m["change_24h"] * 100,
             "Trend": {"aufwärts": "↗ aufwärts", "abwärts": "↘ abwärts"}.get(m["trend"], "→ seitwärts"),
             "RSI": m["rsi"],
             "Schwankung/Tag": m["volatility_day"] * 100,
             "Nachrichten": farm.news.get(sym.split("/")[0], 0.0),
             "Bots": sum(1 for b in farm.alive if farm.symbol_of(b) == sym)}
            for sym, m in farm.market.items()
        ]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
            "Kurs": st.column_config.NumberColumn(format="%.4g"),
            "24 h": st.column_config.NumberColumn(format="%+.2f %%"),
            "Schwankung/Tag": st.column_config.NumberColumn(format="%.1f %%"),
            "Nachrichten": st.column_config.NumberColumn(format="%+.2f", help="Stimmung von −1 (sehr schlecht) bis +1 (sehr gut)"),
        })
        st.caption("RSI über 70 gilt als überkauft, unter 30 als überverkauft. Trend aus den gleitenden "
                   "Durchschnitten über 50 und 200 Kerzen.")

    if not demo:
        render_news(farm)

    st.subheader("Bots")
    if not farm.bots:
        st.write("Noch kein Bot. Bisher hat keine Strategie den Backtest bestanden.")
    else:
        only_alive = st.toggle("Nur lebende Bots zeigen", value=False)
        rows = [
            {
                "Bot": b.id,
                "Eltern": str(b.parent_id) if b.parent_id else "–",
                "Generation": b.generation,
                "Status": STATUS[b.status],
                "Coin": farm.symbol_of(b).split("/")[0],
                "Richtung": ("Short" if b.side < 0 else "Long") + (f" {b.leverage}x" if b.leverage > 1 else ""),
                "Position": "–" if not b.alive else ("📈 investiert" if (b.shadow or b.account).units != 0 else "💤 wartet"),
                "Startgeld": b.start_capital,
                "Konto": farm.equity_of(b),
                "Gesichert": b.secured,
                "An Kinder": b.given,
                "Gewinn": farm.profit_of(b),
                "Strategie": strategies.describe(b.genome),
                "Todesursache": b.death_reason,
            }
            for b in farm.bots if b.alive or not only_alive
        ]
        money = st.column_config.NumberColumn(format="%.2f")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                     column_config={k: money for k in ("Startgeld", "Konto", "Gesichert", "An Kinder", "Gewinn")})

    st.subheader("Letzte Ereignisse")
    events = [
        {"Zeit": _when(e["ts"]), "Art": EVENT.get(e["type"], e["type"]), "Bot": str(e["bot"]) if e["bot"] else "–", "Was ist passiert": e["message"]}
        for e in reversed(farm.events[-40:])
    ]
    if events:
        st.dataframe(pd.DataFrame(events), hide_index=True, width="stretch")
    else:
        st.write("Noch keine Ereignisse.")


st.title("🤖 Bot-Farm")
has_state = os.path.exists(STATE_FILE)
with st.sidebar:
    st.header("Datenquelle")
    source = st.radio("Was anzeigen?", ["Laufende Farm", "Demo-Simulation"], index=0 if has_state else 1)
    if source == "Demo-Simulation":
        seed = st.number_input("Zufalls-Startwert", min_value=1, max_value=999, value=2)
        capital = st.number_input("Startgeld", min_value=10.0, value=100.0, step=10.0)
    else:
        auto = st.toggle("Live aktualisieren (alle 5 Sekunden)", value=True)
        st.button("Jetzt neu laden")

if source == "Demo-Simulation":
    render(Farm.from_dict(demo_state(int(seed), float(capital))), demo=True)
elif not has_state:
    st.warning("Es läuft noch keine Farm. Starte sie in einem Terminal und lade dann neu:")
    st.code("python -m botfarm paper --exchange bitget --symbols BTC/USDT,ETH/USDT,SOL/USDT --capital 100 --start-bots 3", language="bash")
else:
    @st.fragment(run_every=5 if auto else None)
    def live() -> None:
        real = None
        if os.path.exists(LIVE_FILE):
            with open(LIVE_FILE) as fh:
                real = json.load(fh)
        render(Farm.load(STATE_FILE), demo=False, real=real)

    live()
