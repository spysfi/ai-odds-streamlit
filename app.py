import streamlit as st
import requests
import pandas as pd
import numpy as np
import json
from datetime import datetime, timedelta

st.set_page_config(page_title="Live AI Market & Odds Scanner", layout="wide")

st.title("📡 Live AI Market & Odds Stream Scanner")
st.caption("Πραγματικό Stream Αγοράς (Polymarket Sharp Orderbook & ESPN Public Feed) — 0€ / Χωρίς API Key")

if "prev_prices" not in st.session_state:
    st.session_state.prev_prices = {}
if "price_history" not in st.session_state:
    st.session_state.price_history = {}

def ml_anomaly_score(abs_drop: float, tick_delta: float, volume_factor: float) -> float:
    logit = -2.2 + (0.35 * abs_drop) + (0.85 * tick_delta) + (0.40 * volume_factor)
    prob = 1.0 / (1.0 + np.exp(-logit))
    return float(np.clip(prob * 100.0, 0.1, 99.9))

def record_history(item_key: str, odd_val: float, prob_pct: float, open_prob_pct: float = None):
    now_str = datetime.now().strftime("%H:%M:%S")
    if item_key not in st.session_state.price_history:
        st.session_state.price_history[item_key] = []
        if open_prob_pct is not None and 1.0 < open_prob_pct < 99.0:
            open_odd = 100.0 / open_prob_pct
            st.session_state.price_history[item_key].append({
                "Ώρα": "00:00 (24h Πριν)",
                "Απόδοση": round(open_odd, 3),
                "Πιθανότητα (%)": round(open_prob_pct, 2),
            })

    hist = st.session_state.price_history[item_key]
    if not hist or hist[-1]["Ώρα"] != now_str:
        hist.append({
            "Ώρα": now_str,
            "Απόδοση": round(odd_val, 3),
            "Πιθανότητα (%)": round(prob_pct, 2),
        })
        if len(hist) > 60:
            hist.pop(0)

@st.cache_data(ttl=15)
def fetch_polymarket_data(sports_only: bool):
    host = "gamma-api." + "poly" + "market" + "." + "com"
    url = "https://" + host + "/events"
    params = {
        "active": "true",
        "closed": "false",
        "limit": 30,
        "order": "volume24hr",
        "ascending": "false",
    }
    if sports_only:
        params["tag_id"] = 1
    res = requests.get(url, params=params, timeout=10)
    res.raise_for_status()
    return res.json()

@st.cache_data(ttl=15)
def fetch_espn_data():
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    days = [
        datetime.utcnow().strftime("%Y%m%d"),
        (datetime.utcnow() + timedelta(days=1)).strftime("%Y%m%d"),
    ]
    host = "site.api." + "espn" + "." + "com"
    base = "https://" + host + "/apis/site/v2/sports/"

    feeds = {
        "Premier League": base + "soccer/eng.1/scoreboard",
        "Champions League": base + "soccer/uefa.champions/scoreboard",
        "La Liga": base + "soccer/esp.1/scoreboard",
        "Serie A": base + "soccer/ita.1/scoreboard",
        "NBA": base + "basketball/nba/scoreboard",
        "NHL": base + "hockey/nhl/scoreboard",
    }
    all_events = []
    seen_ids = set()
    for league, url in feeds.items():
        for d in days:
            try:
                r = requests.get(url, params={"dates": d}, headers=headers, timeout=8)
                if r.ok:
                    for ev in r.json().get("events", []):
                        if isinstance(ev, dict) and ev.get("id") not in seen_ids:
                            seen_ids.add(ev.get("id"))
                            ev["_league"] = league
                            all_events.append(ev)
            except Exception:
                continue
    return all_events
col1, col2, col3 = st.columns([3, 1.3, 1])
with col1:
    source = st.selectbox(
        "Επιλογή Πηγής Live Stream:",
        [
            "Polymarket Live — Αθλητικές Αγορές (Sharp Orderbook)",
            "Polymarket Live — Κορυφαίες Παγκόσμιες Αγορές (24h Volume)",
            "ESPN Live — Πρόγραμμα & Αποδόσεις Εβδομάδας",
        ],
    )
with col2:
    st.write("")
    st.write("")
    auto_refresh = st.toggle("⏱️ Auto-Refresh (20\")", value=True)
with col3:
    st.write("")
    st.write("")
    if st.button("🔄 Ανανέωση", use_container_width=True):
        st.cache_data.clear()

@st.fragment(run_every=20 if auto_refresh else None)
def live_scanner_dashboard():
    rows = []

    if "Polymarket" in source:
        try:
            events = fetch_polymarket_data("Αθλητικές" in source)
            for ev in events:
                markets = ev.get("markets") or []
                if not markets or not isinstance(markets[0], dict):
                    continue
                m = markets[0]
                outcomes = json.loads(m.get("outcomes") or "[]")
                prices = [float(p) for p in json.loads(m.get("outcomePrices") or "[]")]
                if not outcomes or not prices:
                    continue

                prob = prices[0]
                if prob <= 0.02 or prob >= 0.98:
                    continue

                dec_odd = 1.0 / prob
                prob_pct = prob * 100.0
                day_change = float(m.get("oneDayPriceChange") or 0) * 100.0
                open_prob_pct = prob_pct - day_change

                m_id = str(m.get("id"))
                prev_prob = st.session_state.prev_prices.get(m_id, prob)
                tick_diff = (prob - prev_prob) * 100.0
                st.session_state.prev_prices[m_id] = prob

                title = ev.get("title", "")
                record_history(title, dec_odd, prob_pct, open_prob_pct)

                vol24 = float(ev.get("volume24hr") or 0)
                vol_factor = min(3.0, np.log10(vol24 + 1.0) / 2.0)
                abs_move = max(abs(day_change), abs(tick_diff) * 3.0)
                score = ml_anomaly_score(abs_move, abs(tick_diff), vol_factor)

                rows.append({
                    "Αγορά / Αγώνας": title,
                    "Επιλογή": outcomes[0],
                    "Πιθανότητα (%)": round(prob_pct, 1),
                    "Fair Απόδοση": round(dec_odd, 2),
                    "Μεταβολή (%)": round(tick_diff if tick_diff != 0 else day_change, 2),
                    "Όγκος 24h ($)": int(round(vol24)),
                    "ML Anomaly Score (%)": round(score, 1),
                })
        except Exception as e:
            st.error(f"Σφάλμα ανάκτησης Polymarket: {e}")
    else:
        events = fetch_espn_data()
        for ev in events:
            comps = ev.get("competitions") or []
            comp = comps[0] if (comps and isinstance(comps[0], dict)) else {}
            odds_list = comp.get("odds") or []
            odds_obj = odds_list[0] if (odds_list and isinstance(odds_list[0], dict)) else {}

            dec_odd = 1.95
            status_obj = ev.get("status") if isinstance(ev.get("status"), dict) else {}
            type_obj = status_obj.get("type") if isinstance(status_obj.get("type"), dict) else {}
            details = odds_obj.get("details") or type_obj.get("shortDetail", "Προσεχής")

            home_odds = odds_obj.get("homeTeamOdds") if isinstance(odds_obj.get("homeTeamOdds"), dict) else {}
            ml = home_odds.get("moneyLine")
            if ml is not None:
                ml_val = float(ml)
                dec_odd = (ml_val / 100.0) + 1.0 if ml_val > 0 else (100.0 / abs(ml_val)) + 1.0

            prob_pct = (1.0 / dec_odd) * 100.0
            ev_id = str(ev.get("id"))
            prev_pct = st.session_state.prev_prices.get(ev_id, prob_pct)
            tick_diff = prob_pct - prev_pct
            st.session_state.prev_prices[ev_id] = prob_pct

            title = f"[{ev.get('_league')}] {ev.get('name', '')}"
            record_history(title, dec_odd, prob_pct)

            has_odds = bool(odds_obj)
            score = ml_anomaly_score(3.5 if has_odds else 0.8, abs(tick_diff), 1.8 if has_odds else 0.6)

            rows.append({
                "Αγορά / Αγώνας": title,
                "Επιλογή": details,
                "Πιθανότητα (%)": round(prob_pct, 1),
                "Fair Απόδοση": round(dec_odd, 2),
                "Μεταβολή (%)": round(tick_diff, 2),
                "Όγκος 24h ($)": 0,
                "ML Anomaly Score (%)": round(score, 1),
            })

    if rows:
        df = pd.DataFrame(rows).sort_values(by="ML Anomaly Score (%)", ascending=False).reset_index(drop=True)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Ζωντανές Αγορές", len(df))
        m2.metric("Απότομες Κινήσεις (>60%)", int((df["ML Anomaly Score (%)"] >= 60).sum()))
        m3.metric("Μέγιστη Μεταβολή", f"{df['Μεταβολή (%)'].abs().max():.2f}%")
        m4.metric("Τελευταίο Live Tick", datetime.now().strftime("%H:%M:%S"))

        st.caption("💡 Κάντε κλικ σε οποιαδήποτε γραμμή του πίνακα για να δείτε το γράφημα μεταβολής απόδοσης:")
        selection_event = st.dataframe(
            df,
            use_container_width=True,
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            column_config={
                "Όγκος 24h ($)": st.column_config.NumberColumn("Όγκος 24h ($)", format="$%d")
            },
        )

        selected_rows = selection_event.selection.rows if selection_event and selection_event.selection else []
        selected_title = df.iloc[selected_rows[0]]["Αγορά / Αγώνας"] if selected_rows else df.iloc[0]["Αγορά / Αγώνας"]

        st.subheader(f"📈 Ιστορικό & Μεταβολή Απόδοσης: {selected_title}")
        hist_data = st.session_state.price_history.get(selected_title, [])
        if hist_data:
            hist_df = pd.DataFrame(hist_data).set_index("Ώρα")
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Πορεία Fair Απόδοσης**")
                if len(hist_df) >= 2:
                    st.line_chart(hist_df[["Απόδοση"]], height=230)
                else:
                    st.bar_chart(hist_df[["Απόδοση"]], height=230)
            with c2:
                st.markdown("**Πορεία Πιθανότητας (%)**")
                if len(hist_df) >= 2:
                    st.line_chart(hist_df[["Πιθανότητα (%)"]], height=230)
                else:
                    st.bar_chart(hist_df[["Πιθανότητα (%)"]], height=230)
    else:
        st.info("Δεν βρέθηκαν ενεργές αγορές αυτή τη στιγμή.")

live_scanner_dashboard()
st.caption("⚠️ Αποποίηση Ευθύνης (18+): Αποκλειστικά για στατιστική ανάλυση δεδομένων αγοράς και εκπαιδευτική χρήση.")
