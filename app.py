import streamlit as st
import ccxt
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime

# ==============================================================================
# 1. MOBILE-FRIENDLY PAGE SETUP
# ==============================================================================
st.set_page_config(page_title="Gann + Wick Rejection Crypto Scanner", layout="wide")
st.title("Gann Anchor + 1H Trend + 5M Wick Rejection Scanner")
st.caption("Live Multi-Exchange Scanner (Binance & Bitget) | Educational & Analytical Research Tool")

# Sidebar Controls
st.sidebar.header("Scanner Settings")
exchange_choice = st.sidebar.selectbox("Select Exchange", ["Binance", "Bitget", "Both (Compare)"])
pairs = st.sidebar.multiselect(
    "Crypto Pairs to Scan",
    ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT", "DOGE/USDT", "ADA/USDT"],
    default=["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT"]
)
gann_lookback = st.sidebar.slider("1H Gann Swing Lookback (Bars)", min_value=20, max_value=100, value=50)
wick_ratio_min = st.sidebar.slider("Min Wick-to-Body Rejection Ratio", min_value=1.5, max_value=4.0, value=2.0, step=0.1)
rr_ratio = st.sidebar.slider("Reward-to-Risk Ratio (TP)", min_value=1.5, max_value=3.5, value=2.0, step=0.1)

# ==============================================================================
# 2. DATA FETCHER & GANN + WICK REJECTION ENGINE
# ==============================================================================
@st.cache_data(ttl=30)
def fetch_ohlcv(exchange_name, symbol, timeframe, limit=120):
    try:
        ex = ccxt.binance({'enableRateLimit': True}) if exchange_name == "Binance" else ccxt.bitget({'enableRateLimit': True})
        bars = ex.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
        df = pd.DataFrame(bars, columns=["timestamp", "open", "high", "low", "close", "volume"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
        return df
    except Exception as e:
        return None

def analyze_pair(exchange_name, symbol, lookback, wick_mult, rr):
    df_1h = fetch_ohlcv(exchange_name, symbol, "1h", limit=lookback + 60)
    df_5m = fetch_ohlcv(exchange_name, symbol, "5m", limit=80)

    if df_1h is None or df_5m is None or len(df_1h) < lookback + 50 or len(df_5m) < 10:
        return None

    # --- STEP A: 1-Hour Trend Identification (EMA 20 vs EMA 50) ---
    df_1h["ema20"] = df_1h["close"].ewm(span=20, adjust=False).mean()
    df_1h["ema50"] = df_1h["close"].ewm(span=50, adjust=False).mean()
    last_1h = df_1h.iloc[-1]

    if last_1h["close"] > last_1h["ema50"] and last_1h["ema20"] > last_1h["ema50"]:
        trend = "UPTREND (BUY ONLY)"
    elif last_1h["close"] < last_1h["ema50"] and last_1h["ema20"] < last_1h["ema50"]:
        trend = "DOWNTREND (SELL ONLY)"
    else:
        trend = "RANGING / NEUTRAL"

    # --- STEP B: W.D. Gann Anchor Levels on 1H ---
    # Lowest tick of the highest bar (Resistance) & Highest tick of the lowest bar (Support)
    recent_1h = df_1h.iloc[-lookback:]
    highest_bar = recent_1h.loc[recent_1h["high"].idxmax()]
    lowest_bar = recent_1h.loc[recent_1h["low"].idxmin()]

    r_gann = float(highest_bar["low"])   # Lowest tick of highest bar
    s_gann = float(lowest_bar["high"])   # Highest tick of lowest bar

    # --- STEP C & D: 5-Minute Wick Rejection Detection (Last Closed Candle) ---
    c = df_5m.iloc[-2]  # Last closed 5m candle (avoids repainting)
    body = max(abs(c["close"] - c["open"]), 1e-8)
    lower_wick = min(c["open"], c["close"]) - c["low"]
    upper_wick = c["high"] - max(c["open"], c["close"])

    bull_rejection = (lower_wick >= wick_mult * body) and (c["low"] <= s_gann * 1.0025) and (c["close"] > s_gann)
    bear_rejection = (upper_wick >= wick_mult * body) and (c["high"] >= r_gann * 0.9975) and (c["close"] < r_gann)

    signal = "WAIT"
    entry, sl, tp = None, None, None

    if trend == "UPTREND (BUY ONLY)" and bull_rejection:
        signal = "BUY SETUP"
        entry = float(c["close"])
        sl = float(c["low"] * 0.999)
        tp = entry + (entry - sl) * rr
    elif trend == "DOWNTREND (SELL ONLY)" and bear_rejection:
        signal = "SELL SETUP"
        entry = float(c["close"])
        sl = float(c["high"] * 1.001)
        tp = entry - (sl - entry) * rr

    return {
        "Exchange": exchange_name,
        "Pair": symbol,
        "1H Trend": trend,
        "Current Price": round(float(df_5m.iloc[-1]["close"]), 5),
        "Gann Support (S)": round(s_gann, 5),
        "Gann Resistance (R)": round(r_gann, 5),
        "5M Wick Ratio": round(max(lower_wick, upper_wick) / body, 2),
        "Signal": signal,
        "Entry": round(entry, 5) if entry else "-",
        "Stop-Loss": round(sl, 5) if sl else "-",
        "Take-Profit": round(tp, 5) if tp else "-",
        "df_5m": df_5m
    }

# ==============================================================================
# 3. RUN MULTI-EXCHANGE SCAN & DISPLAY RESULTS
# ==============================================================================
if st.button("Refresh Live Market Scan"):
    st.cache_data.clear()

exchanges_to_scan = ["Binance", "Bitget"] if exchange_choice == "Both (Compare)" else [exchange_choice]
results = []

with st.spinner("Scanning live 1H and 5M candles across selected exchanges..."):
    for ex_name in exchanges_to_scan:
        for pair in pairs:
            res = analyze_pair(ex_name, pair, gann_lookback, wick_ratio_min, rr_ratio)
            if res:
                results.append(res)

if results:
    summary_df = pd.DataFrame([{k: v for k, v in r.items() if k != "df_5m"} for r in results])
    st.subheader(f"Live Scanner Results ({datetime.utcnow().strftime('%H:%M:%S')} UTC)")
    st.dataframe(summary_df, use_container_width=True)

    # Interactive 5M Candlestick Chart with Gann Support & Resistance Lines
    st.subheader("5-Minute Chart + Gann Anchor Zones")
    selected_idx = st.selectbox(
        "Inspect Chart",
        range(len(results)),
        format_func=lambda i: f"{results[i]['Exchange']} — {results[i]['Pair']} ({results[i]['Signal']})"
    )
    chosen = results[selected_idx]
    df_plot = chosen["df_5m"]

    fig = go.Figure(data=[go.Candlestick(
        x=df_plot["timestamp"],
        open=df_plot["open"],
        high=df_plot["high"],
        low=df_plot["low"],
        close=df_plot["close"],
        name="5M Price"
    )])
    fig.add_hline(y=chosen["Gann Resistance (R)"], line_dash="dash", line_color="red",
                  annotation_text=f"Gann Resistance: {chosen['Gann Resistance (R)']}")
    fig.add_hline(y=chosen["Gann Support (S)"], line_dash="dash", line_color="green",
                  annotation_text=f"Gann Support: {chosen['Gann Support (S)']}")
    fig.update_layout(height=480, xaxis_rangeslider_visible=False, template="plotly_dark",
                      title=f"{chosen['Exchange']} {chosen['Pair']} | {chosen['1H Trend']}")
    st.plotly_chart(fig, use_container_width=True)
else:
    st.warning("No market data returned. Check your internet connection or selected pairs.")
