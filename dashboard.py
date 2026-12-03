"""Dashboard fuer die Bot-Farm.  Start:  streamlit run dashboard.py"""

from __future__ import annotations

import json
import os

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from botfarm import Farm, FarmConfig, control, data, strategies
from botfarm.farm import WARMUP

P: dict[str, str] = {}  # Dateien der gerade angezeigten Betriebsart


def use_mode(mode: str) -> None:
    folder = control.state_dir(mode)
    P.update({name: os.path.join(folder, f"{name}.json") for name in ("state", "live", "news", "chart")})


LEVEL_COLORS = {"tp": "#0ca30c", "secure": "#199e70", "trail": "#c98500", "sl": "#ec835a", "botstop": "#a0522d",
                "liq": "#d03b3b"}
BLUE, ORANGE = "#3987e5", "#d95926"
STATUS = {"active": "🟢 aktiv", "probation": "🟡 Probezeit", "dead": "⚫ gestorben"}
EVENT = {"stop": "🛑 Stop-Loss", "tp": "🎯 Take-Profit", "news": "📰 Nachricht", "birth": "🐣 Geburt", "activate": "✅ Start",
         "secure": "🔒 Sicherung", "death": "💀 Tod", "halt": "⛔ Halt", "wait": "⏳ Warten", "llm_error": "⚠️ Claude"}
PAGES = ["Übersicht", "Bots & Charts", "Trades", "Markt & News", "Protokoll", "Einstellungen"]
COINS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "BNB/USDT", "DOGE/USDT", "ADA/USDT", "LINK/USDT",
         "AVAX/USDT", "TRX/USDT", "LTC/USDT", "DOT/USDT", "SUI/USDT", "TON/USDT"]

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
    if not os.path.exists(P["news"]):
        st.write("Noch keine Nachrichten gelesen.")
        return
    with open(P["news"]) as fh:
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
    st.subheader("Alle offenen Positionen")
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
    if not os.path.exists(P["chart"]) or not farm.bots:
        return
    with open(P["chart"]) as fh:
        chart = json.load(fh)
    bots = sorted(farm.bots, key=lambda b: (not b.alive, b.open_trade is None, b.id))
    labels = {f"Bot {b.id} · {farm.symbol_of(b)} · " + ("investiert" if b.open_trade else "wartet" if b.alive else "tot"): b
              for b in bots}
    wanted = st.session_state.pop("show_bot", None)
    if wanted is not None:
        st.session_state["chart_bot"] = next((k for k, b in labels.items() if b.id == wanted), list(labels)[0])
    if st.session_state.get("chart_bot") not in labels:
        st.session_state["chart_bot"] = list(labels)[0]
    bot = labels[st.selectbox("Bot auswählen", list(labels), key="chart_bot")]
    render_bot_detail(farm, bot)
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
    wick = alt.Chart(candles).mark_rule(color="#6b6b66").encode(
        x=alt.X("Zeit:T", title=None, axis=alt.Axis(format="%H:%M", labelColor="#a9a8a2")),
        y=alt.Y("Low:Q", title=None, scale=alt.Scale(zero=False)), y2="High:Q")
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
            marks.append({"Zeit": t["entry_ts"], "Kurs": t["entry_price"], "Art": "Einstieg " + _side(t),
                          "Form": "triangle-down" if t["side"] == "short" else "triangle-up"})
        for part in t["partials"]:
            if _local(part["ts"]) >= start:
                marks.append({"Zeit": part["ts"], "Kurs": part["price"], "Art": "Teilverkauf: " + part["reason"], "Form": "diamond"})
        if t["exit_ts"] and _local(t["exit_ts"]) >= start:
            marks.append({"Zeit": t["exit_ts"], "Kurs": t["exit_price"],
                          "Art": f"Ausstieg ({t['pnl']:+.2f}): {t['reason']}", "Form": "cross"})
    if marks:
        marks = pd.DataFrame(marks)
        marks["Zeit"] = _local(marks["Zeit"])
        layers.append(alt.Chart(marks).mark_point(size=180, filled=True, color="#f0efec", stroke="#0f1116", strokeWidth=2).encode(
            x="Zeit:T", y="Kurs:Q", shape=alt.Shape("Form:N", scale=None),
            tooltip=[alt.Tooltip("Zeit:T", format="%d.%m. %H:%M:%S"), alt.Tooltip("Kurs:Q", format=".6g"), "Art:N"]))
    st.altair_chart(alt.layer(*layers).properties(height=440).configure_view(strokeWidth=0)
                    .configure_axis(gridColor="#2a2e38", domainColor="#3a3e48", labelColor="#a9a8a2"), width="stretch")
    if far:
        st.caption("Außerhalb des Bildausschnitts: " + " · ".join(f"{lv['name']} bei {_price(lv['price'])}" for lv in far))
    st.caption(f"{strategies.describe(bot.genome)} · ▲ Einstieg · ◆ Teilverkauf (Gewinn gesichert) · ▼ Ausstieg · "
               "gestrichelt: Take-Profit und Gewinn-Stufe (grün), Gewinn-Sicherung (gelb), Stop-Loss (orange), "
               "Bot-Stopp (braun), Liquidation (rot). "
               "Zeiten in deutscher Zeit.")


def render_trades(farm: Farm) -> None:
    st.subheader("Alle Trades")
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


# ====================================================================== Bausteine
CSS = """<style>
.block-container {padding-top: 1.4rem; max-width: 1440px;}
.kpi {background: #1a1d25; border: 1px solid #2a2e38; border-radius: 12px; padding: 14px 16px; height: 100%;}
.kpi .l {color: #a9a8a2; font-size: .82rem; margin-bottom: 2px;}
.kpi .v {font-size: 1.65rem; font-weight: 700; color: #e9e8e4; line-height: 1.25;}
.kpi .s {font-size: .82rem; color: #a9a8a2;}
.pill {display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .78rem; font-weight: 600;
       border: 1px solid #3a3e48; color: #e9e8e4; margin-left: 6px;}
.run {background: #12351f; border-color: #1f7a3f;} .off {background: #2a2e38;} .real {background: #4a1c1c; border-color: #a33;}
.up {color: #4cc27a !important;} .down {color: #ef6a55 !important;} .muted {color: #a9a8a2; font-size: .85rem;}
.big {font-size: 1.45rem; font-weight: 700;}
</style>"""


def kpi(col, label: str, value: str, sub: str = "", cls: str = "") -> None:
    col.markdown(f'<div class="kpi"><div class="l">{label}</div><div class="v {cls}">{value}</div>'
                 f'<div class="s">{sub}</div></div>', unsafe_allow_html=True)


def tone(x: float) -> str:
    return "up" if x > 0 else "down" if x < 0 else ""


def open_result(farm: Farm, b) -> tuple[float, float]:
    """Offenes Ergebnis des laufenden Trades in USDT und Prozent."""
    trade = b.open_trade
    acct = b.shadow if b.status == "probation" else b.account
    price = farm.price_of(b)
    value = max(acct.margin + acct.units * (price - acct.entry), 0.0)
    pnl = value + trade["proceeds"] - trade["invested"]
    return pnl, pnl / trade["invested"] * 100 if trade["invested"] else 0.0


def render_bot_detail(farm: Farm, bot) -> None:
    trade = bot.open_trade
    c = st.columns(4)
    profit = farm.profit_of(bot)
    kpi(c[0], "Gewinn des Bots", f"{profit:+.2f}", f"Startgeld {bot.start_capital:.2f}", tone(profit))
    if trade:
        pnl, pct = open_result(farm, bot)
        kpi(c[1], "Offene Position", _side(trade), f"seit {_when(trade['entry_ts'])} zu {_price(trade['entry_price'])}")
        kpi(c[2], "Offenes Ergebnis", f"{pnl:+.2f}", f"{pct:+.2f} % · Kurs {_price(farm.price_of(bot))}", tone(pnl))
    else:
        kpi(c[1], "Position", "keine", "wartet auf ein Signal" if bot.alive else bot.death_reason)
        kpi(c[2], "Kurs", _price(farm.price_of(bot)), farm.symbol_of(bot))
    kpi(c[3], "Trades", str(len(bot.trades)), f"gesichert {bot.secured:.2f}")
    levels = farm.levels(bot)
    if levels:
        st.markdown(" · ".join(f"**{lv['name']}** {_price(lv['price'])}" for lv in levels))


# ====================================================================== Seiten
def page_overview(farm: Farm, real: dict | None, demo: bool = False) -> None:
    start, total = farm.config.start_capital, farm.total_wealth()
    gain = total - start
    open_bots = [b for b in farm.alive if b.open_trade]
    c = st.columns(5)
    kpi(c[0], "Gesamtvermögen", f"{total:,.2f}", f"Start {start:,.2f}")
    kpi(c[1], "Gewinn seit Start", f"{gain:+,.2f}", f"{gain / start:+.2%}", tone(gain))
    kpi(c[2], "Gesichert (Tresor)", f"{farm.vault:,.2f}", "wird nicht mehr gehandelt")
    kpi(c[3], "Offene Positionen", str(len(open_bots)), f"{sum(open_result(farm, b)[0] for b in open_bots):+.2f} offen")
    kpi(c[4], "Bots", f"{len(farm.alive)} aktiv", f"{len(farm.bots) - len(farm.alive)} gestorben")
    if farm.halted:
        st.error(f"Angehalten: {farm.halted}")

    if real:
        st.write("")
        acct = real.get("account")
        units = real["units"] if isinstance(real["units"], dict) else {real.get("symbol", ""): real["units"]}
        share = real["cash"] + sum(u * farm.prices.get(sym, 0.0) for sym, u in units.items())
        c = st.columns(4)
        if acct:
            coins = acct.get("coins") or {}
            by_coin = {s.split("/")[0]: p for s, p in farm.prices.items()}
            worth = acct["quote_total"] + sum(v * by_coin.get(k, 0.0) for k, v in coins.items())
            kpi(c[0], "Bitget-Konto gesamt", f"{worth:,.2f} {acct['quote']}", f"gelesen {acct['ts']}")
            kpi(c[1], f"{acct['quote']} frei", f"{acct['quote_free']:,.2f}", f"gesamt {acct['quote_total']:,.2f}")
        else:
            kpi(c[0], "Bitget-Konto", "–", "noch nicht gelesen")
        kpi(c[2], "Anteil des Bots", f"{share:,.2f}", f"Budget {real['budget']:,.2f} ({share / real['budget'] - 1:+.1%})",
            tone(share - real["budget"]))
        armed = real.get("real_orders")
        kpi(c[3], "Orders", str(len(real["orders"])), "echt" if armed else "Probelauf, nichts abgeschickt")

    st.subheader("Bots")
    alive = sorted(farm.alive, key=lambda b: (b.open_trade is None, -farm.profit_of(b)))
    if not alive:
        st.info("Gerade lebt kein Bot. Der Bot sucht regelmäßig nach einer neuen Strategie.")
    cols = st.columns(3)
    for k, b in enumerate(alive):
        with cols[k % 3].container(border=True):
            coin = farm.symbol_of(b).split("/")[0]
            side = ("Short" if b.side < 0 else "Long") + (f" {b.leverage}x" if b.leverage > 1 else "")
            probe = " · Probezeit" if b.status == "probation" else ""
            st.markdown(f'**Bot {b.id} · {coin}** <span class="pill">{side}</span>'
                        f'<span class="muted">{probe}</span>', unsafe_allow_html=True)
            profit = farm.profit_of(b)
            st.markdown(f'<div class="big {tone(profit)}">{profit:+.2f} USDT</div>', unsafe_allow_html=True)
            if b.open_trade:
                pnl, pct = open_result(farm, b)
                t = b.open_trade
                icon = "📉" if t["side"] == "short" else "📈"
                st.markdown(f"{icon} im Markt seit {_when(t['entry_ts'])[7:]} zu {_price(t['entry_price'])}  \n"
                            f'offen <span class="{tone(pnl)}">{pnl:+.2f} ({pct:+.2f} %)</span>', unsafe_allow_html=True)
                lv = {x["name"]: x["price"] for x in farm.levels(b)}
                marks = [f"{n} {_price(lv[n])}" for n in ("Stop-Loss", "Take-Profit 1", "Take-Profit 2") if n in lv]
                st.markdown(f'<span class="muted">{" · ".join(marks) or "kein Stop-Loss gesetzt"}</span>',
                            unsafe_allow_html=True)
            else:
                st.markdown("💤 wartet auf ein Einstiegssignal  \n&nbsp;")
                st.markdown('<span class="muted">&nbsp;</span>', unsafe_allow_html=True)
            st.markdown(f'<span class="muted">{strategies.describe(b.genome)[:60]}</span>', unsafe_allow_html=True)
            if not demo and st.button("📊 Chart ansehen", key=f"chart_{b.id}", width="stretch",
                                      on_click=goto, args=("Bots & Charts", b.id)):
                st.rerun(scope="app")
    dead = [b for b in farm.bots if not b.alive]
    if dead:
        with st.expander(f"Gestorbene Bots ({len(dead)})"):
            st.dataframe(pd.DataFrame([{"Bot": b.id, "Coin": farm.symbol_of(b).split("/")[0], "Gewinn": round(farm.profit_of(b), 2),
                                        "Grund": b.death_reason, "Strategie": strategies.describe(b.genome)} for b in dead]),
                         hide_index=True, width="stretch")

    left, right = st.columns(2)
    with left:
        st.subheader("Vermögen")
        log = farm.wealth_log + [{"ts": farm.last_ts, "total": total, "vault": farm.vault}]
        history = pd.DataFrame(log).drop_duplicates("ts", keep="last")
        if len(history) < 2:
            st.caption("Der Verlauf füllt sich mit der Zeit (ein Punkt je Bilanz-Runde).")
        else:
            history["Zeit"] = _local(history["ts"])
            long = history.rename(columns={"total": "Gesamtvermögen", "vault": "Gesichert"}).melt(
                "Zeit", ["Gesamtvermögen", "Gesichert"], "Reihe", "Betrag")
            st.altair_chart(alt.Chart(long).mark_line(strokeWidth=2).encode(
                x=alt.X("Zeit:T", title=None, axis=alt.Axis(format="%d.%m. %H:%M")), y=alt.Y("Betrag:Q", title=None),
                color=alt.Color("Reihe:N", title=None, legend=alt.Legend(orient="top"),
                                scale=alt.Scale(domain=["Gesamtvermögen", "Gesichert"], range=[BLUE, "#c98500"])),
                tooltip=[alt.Tooltip("Zeit:T", format="%d.%m. %H:%M"), "Reihe:N", alt.Tooltip("Betrag:Q", format=",.2f")],
            ).properties(height=260).configure_view(strokeWidth=0).configure_axis(gridColor="#2a2e38"), width="stretch")
    with right:
        st.subheader("Gewinn je Bot")
        if farm.bots:
            profit = pd.DataFrame([{"Bot": f"Bot {b.id} · {farm.symbol_of(b).split('/')[0]}" + ("" if b.alive else " †"),
                                    "Gewinn": round(farm.profit_of(b), 2)} for b in farm.bots]).sort_values("Gewinn", ascending=False)
            lo, hi = min(0.0, profit["Gewinn"].min()), max(0.0, profit["Gewinn"].max())
            span = (hi - lo) or 1.0
            base = alt.Chart(profit).encode(
                y=alt.Y("Bot:N", sort=list(profit["Bot"]), title=None),
                x=alt.X("Gewinn:Q", title=None, scale=alt.Scale(domain=[lo - span * .2, hi + span * .2])),
                tooltip=["Bot:N", alt.Tooltip("Gewinn:Q", format="+,.2f")])
            bars = base.mark_bar(cornerRadiusEnd=4, size=14).encode(
                color=alt.condition("datum.Gewinn >= 0", alt.value(BLUE), alt.value(ORANGE)))
            text = alt.Text("Gewinn:Q", format="+,.2f")
            labels = (base.transform_filter("datum.Gewinn >= 0").mark_text(align="left", dx=5, color="#e9e8e4").encode(text=text)
                      + base.transform_filter("datum.Gewinn < 0").mark_text(align="right", dx=-5, color="#e9e8e4").encode(text=text))
            st.altair_chart((bars + labels).properties(height=alt.Step(26)).configure_view(strokeWidth=0)
                            .configure_axis(gridColor="#2a2e38"), width="stretch")


def page_charts(farm: Farm) -> None:
    render_chart(farm)
    render_positions(farm)


def page_trades(farm: Farm) -> None:
    render_trades(farm)


def page_market(farm: Farm) -> None:
    st.subheader("Markt live")
    if not farm.market:
        st.write("Noch keine Marktdaten.")
    else:
        rows = [{"Coin": sym.split("/")[0], "Kurs": farm.prices.get(sym, m["price"]), "24 h": m["change_24h"] * 100,
                 "Trend": {"aufwärts": "↗ aufwärts", "abwärts": "↘ abwärts"}.get(m["trend"], "→ seitwärts"),
                 "RSI": m["rsi"], "Schwankung/Tag": m["volatility_day"] * 100,
                 "Nachrichten": farm.news.get(sym.split("/")[0], 0.0),
                 "Bots": sum(1 for b in farm.alive if farm.symbol_of(b) == sym)} for sym, m in farm.market.items()]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
            "Kurs": st.column_config.NumberColumn(format="%.6g"),
            "24 h": st.column_config.NumberColumn(format="%+.2f %%"),
            "Schwankung/Tag": st.column_config.NumberColumn(format="%.1f %%"),
            "Nachrichten": st.column_config.NumberColumn(format="%+.2f", help="−1 sehr schlecht bis +1 sehr gut")})
    render_news(farm)


def page_log(farm: Farm | None, mode: str) -> None:
    st.subheader("Bot-Fenster")
    tail = control.log_tail(mode, 60)
    st.code(tail or "Noch keine Ausgabe.", language=None)
    if farm:
        st.subheader("Ereignisse")
        events = [{"Zeit": _when(e["ts"]), "Art": EVENT.get(e["type"], e["type"]),
                   "Bot": str(e["bot"]) if e["bot"] else "–", "Was ist passiert": e["message"]}
                  for e in reversed(farm.events[-80:])]
        st.dataframe(pd.DataFrame(events), hide_index=True, width="stretch") if events else st.write("Noch keine.")


def page_settings() -> None:
    cfg = control.load_settings()
    st.subheader("Einstellungen")
    st.caption("Gelten beim nächsten Start. Ein laufender Bot behält seine Einstellungen, bis du ihn neu startest.")
    with st.form("settings"):
        c = st.columns(3)
        capital = c[0].number_input("Startgeld (USDT)", min_value=10.0, value=float(cfg["capital"]), step=10.0)
        start_bots = c[1].slider("Start-Bots", 1, 6, int(cfg["start_bots"]), help="Auf so viele Bots wird das Startgeld verteilt")
        timeframe = c[2].selectbox("Kerzen", ["5m", "15m", "1h", "4h"], index=["5m", "15m", "1h", "4h"].index(cfg["timeframe"]),
                                   help="Kürzer = mehr Trades, aber mehr Gebühren")
        symbols = st.multiselect("Coins", sorted(set(COINS) | set(cfg["symbols"])), default=cfg["symbols"])
        c = st.columns(3)
        leverage = c[0].slider("Höchster Hebel (nur Spielgeld)", 1, 5, int(cfg["max_leverage"]))
        short = c[1].toggle("Short erlauben (nur Spielgeld)", value=bool(cfg["short"]))
        news = c[2].toggle("Nachrichten auswerten", value=bool(cfg["news"]))
        if st.form_submit_button("💾 Speichern", type="primary"):
            if not symbols:
                st.error("Mindestens einen Coin auswählen.")
            else:
                control.save_settings({"capital": capital, "symbols": symbols, "timeframe": timeframe,
                                       "start_bots": start_bots, "max_leverage": leverage, "short": short, "news": news})
                st.success("Gespeichert. Gilt beim nächsten Start.")
    st.caption("Stop-Loss 2× und Take-Profits 2× / 4× der normalen Schwankung (ATR). Mit echtem Geld handelt der Bot "
               "ohne Hebel und ohne Short.")

    st.subheader("Bitget-Zugang")
    st.write("✅ Schlüssel sind eingetragen." if control.keys_present() else
             "Noch keine Schlüssel. Nötig für Probelauf und Echtgeld, nicht für Spielgeld.")
    with st.form("keys"):
        key = st.text_input("API-Key", type="password")
        secret = st.text_input("Secret Key", type="password")
        phrase = st.text_input("Passphrase", type="password")
        if st.form_submit_button("🔑 Schlüssel speichern"):
            control.store_keys({"BOTFARM_API_KEY": key, "BOTFARM_API_SECRET": secret, "BOTFARM_API_PASSPHRASE": phrase})
            st.success("Gespeichert (nur auf diesem Rechner, im Windows-Benutzerkonto).")
    st.caption("Lege den Schlüssel bei Bitget nur mit Handels-Rechten an, ohne Auszahlung.")


def goto(page: str, bot_id: int | None = None) -> None:
    st.session_state["goto"] = page
    if bot_id is not None:
        st.session_state["show_bot"] = bot_id


# ====================================================================== Steuerung
@st.dialog("Mit echtem Geld starten")
def confirm_real() -> None:
    cfg = control.load_settings()
    st.warning(f"Der Bot kauft und verkauft auf Bitget mit bis zu **{cfg['capital']:.2f} USDT** echtem Geld. "
               "Verluste sind möglich.")
    ok = st.text_input("Zum Starten **JA** eintippen")
    if st.button("Echtgeld starten", type="primary", disabled=ok.strip().upper() != "JA"):
        control.start("echtgeld", cfg)
        st.rerun(scope="app")


@st.dialog("Not-Aus")
def confirm_emergency(mode: str) -> None:
    st.write("Der Bot verkauft **alle Positionen** und handelt danach nicht mehr. Weiter geht es erst mit "
             "„Neu anfangen“.")
    if st.button("⛔ Jetzt alles verkaufen", type="primary"):
        control.emergency(mode)
        st.rerun()


@st.dialog("Neu anfangen")
def confirm_reset(mode: str) -> None:
    st.write("Der bisherige Stand dieser Betriebsart wird zur Seite gelegt (nicht gelöscht). Beim nächsten Start "
             "beginnt der Bot mit dem eingestellten Startgeld von vorn.")
    if st.button("Neu anfangen", type="primary"):
        control.reset(mode)
        st.rerun()


def control_bar(mode: str) -> None:
    running = control.running_mode()
    here = running == mode or (running == "echtgeld" and mode == "probelauf") or (running == "probelauf" and mode == "echtgeld")
    c = st.columns([1.6, 1, 1, 1, 1.2], vertical_alignment="center")
    if running:
        cls = "real" if running == "echtgeld" else "run"
        c[0].markdown(f'<span class="pill {cls}">● läuft: {control.MODES[running]["label"]}</span>', unsafe_allow_html=True)
    else:
        c[0].markdown('<span class="pill off">○ gestoppt</span>', unsafe_allow_html=True)
    if c[1].button("▶ Starten", type="primary", width="stretch", disabled=bool(running)):
        if mode != "spielgeld" and not control.keys_present():
            st.session_state["flash"] = "Für diese Betriebsart braucht der Bot deine Bitget-Schlüssel. Trag sie unten ein."
            st.session_state["goto"] = "Einstellungen"
            st.rerun(scope="app")
        elif mode == "echtgeld":
            confirm_real()
        else:
            control.start(mode, control.load_settings())
            st.rerun(scope="app")
    if c[2].button("■ Beenden", width="stretch", disabled=not here,
                   help="Bot stoppen, Positionen bleiben stehen (bei Echtgeld auch auf Bitget)"):
        control.stop(running)
        st.rerun(scope="app")
    if c[3].button("⛔ Not-Aus", width="stretch", disabled=not here, help="Alles verkaufen und anhalten"):
        confirm_emergency(running)
    if c[4].button("↺ Neu anfangen", width="stretch", disabled=bool(here),
                   help="Stand zur Seite legen und beim nächsten Start von vorn beginnen"):
        confirm_reset(mode)


# ====================================================================== Seite aufbauen
st.markdown(CSS, unsafe_allow_html=True)
running = control.running_mode()
st.markdown("## 🤖 Bot-Farm")
if "mode" not in st.session_state:
    st.session_state["mode"] = running or "spielgeld"
row = st.columns([1.25, 2.75], vertical_alignment="center")
with row[0]:
    mode = st.segmented_control("Betriebsart", list(control.MODES), key="mode", label_visibility="collapsed",
                                format_func=lambda m: {"spielgeld": "🎮 Spielgeld", "probelauf": "🧪 Probelauf",
                                                       "echtgeld": "💶 Echtgeld"}[m]) or "spielgeld"
use_mode(mode)


@st.fragment(run_every=5)
def live_bar() -> None:
    control_bar(mode)


with row[1]:
    live_bar()
if "goto" in st.session_state:  # Seitenwechsel aus einem Button (vor dem Anlegen der Navigation)
    st.session_state["page"] = st.session_state.pop("goto")
if "page" not in st.session_state:
    st.session_state["page"] = "Übersicht"
page = st.segmented_control("Seite", PAGES, key="page", label_visibility="collapsed") or "Übersicht"
if flash := st.session_state.pop("flash", None):
    st.warning(flash)
st.divider()


def load() -> tuple[Farm | None, dict | None]:
    if not os.path.exists(P["state"]):
        return None, None
    real = None
    if mode != "spielgeld" and os.path.exists(P["live"]):
        with open(P["live"]) as fh:
            real = json.load(fh)
    return Farm.load(P["state"]), real


if page == "Einstellungen":
    page_settings()
else:
    @st.fragment(run_every=5)
    def live_page() -> None:
        farm, real = load()
        if farm is None:
            if page == "Protokoll":
                page_log(None, mode)
                return
            st.info("Noch kein Stand für diese Betriebsart. Klick oben auf **▶ Starten**. Der Bot sucht dann eine "
                    "Minute lang nach Strategien, danach erscheint hier alles live.")
            if st.toggle("Bis dahin eine Demo mit Zufallskursen ansehen"):
                st.caption("Nur zur Anschauung: künstliche Kurse, sagt nichts über echte Gewinne aus.")
                page_overview(Farm.from_dict(demo_state(2, 100.0)), None, demo=True)
            return
        kurse = " · ".join(f"{sym.split('/')[0]} {_price(p)}" for sym, p in farm.prices.items())
        st.caption(f"Stand {_when(getattr(farm, 'tick_ts', None) or farm.last_ts)} · {kurse}")
        {"Übersicht": lambda: page_overview(farm, real), "Bots & Charts": lambda: page_charts(farm),
         "Trades": lambda: page_trades(farm), "Markt & News": lambda: page_market(farm),
         "Protokoll": lambda: page_log(farm, mode)}[page]()

    live_page()
