"""Small HTTP client for the API. The Streamlit UI uses only this, never the agents directly."""

from __future__ import annotations

from typing import Any

import httpx


class ApiError(RuntimeError):
    """The API said no, or could not be reached. The message is safe to show."""


class ApiClient:
    def __init__(
        self, base_url: str, api_key: str | None = None, client: httpx.Client | None = None
    ) -> None:
        headers = {"X-API-Key": api_key} if api_key else {}
        self._client = client or httpx.Client(base_url=base_url, headers=headers, timeout=120)

    def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ApiError("Could not reach the API. Is `stockagent serve` running?") from exc
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", "")
            except ValueError:
                detail = ""
            raise ApiError(f"API error {response.status_code}: {detail or 'no detail'}")
        return dict(response.json())

    def ask(self, question: str) -> dict[str, Any]:
        return self._call("POST", "/ask", json={"question": question})

    def account(self) -> dict[str, Any]:
        return self._call("GET", "/account")

    def propose_trade(self, instruction: str) -> dict[str, Any]:
        return self._call("POST", "/trade", json={"instruction": instruction})

    def approve(self, proposal_id: str) -> dict[str, Any]:
        return self._call("POST", f"/trade/{proposal_id}/approve")

    def decline(self, proposal_id: str) -> dict[str, Any]:
        return self._call("POST", f"/trade/{proposal_id}/decline")
