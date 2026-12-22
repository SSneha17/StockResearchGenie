"""Streamlit front end. It only calls the HTTP API, so it holds no keys and no agent code.

Run the API first (`uv run stockagent serve`), then:
    uv run streamlit run ui/streamlit_app.py
"""

from __future__ import annotations

import os

import streamlit as st

from stockagent.api.client import ApiClient, ApiError

st.set_page_config(page_title="StockResearGenie", page_icon="📈", layout="centered")


@st.cache_resource
def get_client() -> ApiClient:
    return ApiClient(
        os.environ.get("STOCKAGENT_API_URL", "http://localhost:8000"),
        os.environ.get("STOCKAGENT_API_KEY") or None,
    )


client = get_client()
st.title("📈 StockResearGenie")
st.caption("Research, live prices and paper trading. Paper money only. Not financial advice.")

ask_tab, trade_tab, account_tab = st.tabs(["Ask", "Trade (paper)", "Account"])

with ask_tab:
    question = st.text_input("Ask about your watchlist", placeholder="Why did NVDA move?")
    if st.button("Ask", disabled=not question):
        try:
            with st.spinner("Thinking..."):
                result = client.ask(question)
            st.markdown(result["answer"])
            route = result["route"]
            cost = result["cost_usd"]
            st.caption(
                f"Agents: {', '.join(route['agents']) or 'none'} · {route['reason']} · "
                f"cost {'unknown' if cost is None else f'${cost:.4f}'}"
            )
            for name, error in result["agent_errors"].items():
                st.warning(f"The {name} agent could not answer: {error}")
        except ApiError as exc:
            st.error(str(exc))

with trade_tab:
    st.info("Orders are checked by code, then need your click on Approve. Nothing is sent before.")
    instruction = st.text_input("Order", placeholder="buy 2 shares of NVDA")
    if st.button("Prepare order", disabled=not instruction):
        st.session_state.pop("proposal", None)
        try:
            with st.spinner("Checking..."):
                st.session_state["proposal"] = client.propose_trade(instruction)
        except ApiError as exc:
            st.error(str(exc))

    proposal = st.session_state.get("proposal")
    if proposal:
        if proposal["status"] == "pending_approval":
            st.warning(proposal["summary"])
            approve_col, decline_col = st.columns(2)
            if approve_col.button("Approve", type="primary"):
                try:
                    done = client.approve(proposal["proposal_id"])
                    st.session_state.pop("proposal")
                    st.success(done["message"])
                except ApiError as exc:
                    st.error(str(exc))
            if decline_col.button("Decline"):
                try:
                    client.decline(proposal["proposal_id"])
                except ApiError as exc:
                    st.error(str(exc))
                st.session_state.pop("proposal", None)
                st.info("Declined. Nothing was sent.")
        else:
            st.error(proposal["message"])
            for problem in proposal["problems"]:
                st.write(f"- {problem}")

with account_tab:
    if st.button("Refresh account"):
        try:
            info = client.account()
            st.write(f"Broker: **{info['broker']}** (paper)")
            st.metric("Cash", f"${info['cash']}")
            st.metric("Buying power", f"${info['buying_power']}")
            st.table(
                [{"Ticker": t, "Shares": q} for t, q in info["positions"].items()]
                or [{"Ticker": "-", "Shares": 0}]
            )
        except ApiError as exc:
            st.error(str(exc))
