# Releasing Worth Your Read

Publishing a GitHub Release uploads the package to PyPI and lists the version in
the official MCP Registry (`.github/workflows/publish.yml`). PyPI uses Trusted
Publishing (OIDC), so no token is stored in the repository.

## One-time setup

1. On PyPI: **Your account → Publishing → Add a new pending publisher** with
   PyPI project name `worth-your-read`, owner `fedor-i`, repository `WorthTheRead`,
   workflow `publish.yml`, environment `pypi`.
2. On GitHub: **Settings → Environments → New environment** named `pypi`.

## Each release

1. Set the same version in `pyproject.toml` and in both `version` fields of
   `server.json` (a test checks they match).
2. Commit, then **Releases → Draft a new release**, create the tag `vX.Y.Z` on
   `main`, write the notes and **Publish**.
3. The workflow builds, checks and uploads the package, waits for PyPI to serve
   it, then signs in to the MCP Registry with GitHub OIDC and publishes
   `server.json`. The registry checks ownership through the `mcp-name:` line at
   the top of `README.md`, so keep it. A version can be listed only once.
