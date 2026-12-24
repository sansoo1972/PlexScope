# PlexScope development guidelines

- Build a small, typed, cross-platform application. Version starts at 0.1.0.
- Backend: FastAPI routes → services → external adapters. Frontend: React components → typed API client. Keep PlexAPI calls out of the async event loop.
- All Plex operations are read-only until application authentication, authorization and CSRF protection are implemented and reviewed.
- Keep Plex tokens exclusively server-side. Never log raw exceptions, request URLs, headers, configuration objects or Plex responses. Return allowlisted error messages.
- Read configuration from the project-root .env or environment; never commit secrets, local databases, virtual environments or build output.
- Default to loopback. LAN exposure requires an authenticated reverse proxy; public exposure is out of scope.
- Verify Plex methods and attributes against official PlexAPI documentation. Validate data at adapter boundaries. Never present demo values or local host metrics as Plex measurements.
- Missing data is null or an explicit unavailable state, never a fabricated zero. Preserve offline, unconfigured and authentication-failure states.
- Use original graphite/amber design, accessible controls, responsive layouts and dark/light themes.
- SQLite history belongs behind a repository layer when implemented. No database is necessary for the stateless foundation.
- Run backend pytest and frontend npm test plus npm run build before completing changes. Test security boundaries and error states; keep tests offline.
- Keep README and CHANGELOG accurate. Do not modify files outside this project without explicit user authorization.

- Primary CPU/RAM cards must use `plex_process`, never `host`. Host usage is smaller, explicitly machine-wide context. Keep both API and UI contracts separate.
- Plex resources cover an identified local Plex server root and observed descendants only. Never infer remote process metrics, match arbitrary names containing “Plex”, or inspect process command lines/environments.
- Normalize Plex CPU to 0–100% across logical cores and prime process counters before sampling. Prefer complete USS totals, otherwise complete RSS totals with explicit shared-page disclosure; never mix memory bases or publish partial sums as full totals.
