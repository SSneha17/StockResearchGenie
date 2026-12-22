# ADR 007: FastAPI service, thin Streamlit UI, one container image

Status: accepted (v1.0)

## Decision

- **The package is the product; the API is a door to it.** `stockagent.api` calls the same
  orchestrator and trade service as the CLI. No logic is duplicated in the web layer.
- **The UI only calls the API.** Streamlit imports `ApiClient` and nothing else from the
  package, so it holds no keys and can be replaced by any front end.
- **Approval is a second request.** `POST /trade` prepares and checks an order and returns an id.
  Only `POST /trade/{id}/approve` creates the `Approval` the broker requires. Ids are random,
  single use and expire after 10 minutes. Blocked orders get no id.
- **Auth is one optional shared key** (`X-API-Key`, constant-time compare). Enough for a demo on
  localhost; a real deployment would put OAuth or a gateway in front.
- **MCP server starts once per process** in the API lifespan, not per request.
- **One image, two commands.** The Dockerfile installs from `uv.lock`, runs as a non-root user and
  keeps data in a volume. Compose binds ports to 127.0.0.1 and reads keys from `.env` at run time,
  never into the image.

## Consequences

- Pending approvals live in memory: a restart drops them, which fails safe.
- A single API process is assumed. Several workers would need a shared store for pending trades.
- No rate limiting yet; every `/ask` costs model tokens, so do not expose this publicly as is.
- The Docker files were written and linted but not built in the authoring environment.
