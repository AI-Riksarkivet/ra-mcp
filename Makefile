.PHONY: install serve serve-http inspect format lint typecheck check test ci changelog release clean compose-up compose-test

# Install dependencies
install:
	uv sync

# Build the MCP App UIs (Svelte → single HTML file each): viewer, pdf, sbl, archive
build-ui:
	npm install --prefix packages/mcps/viewer-mcp
	npm run build --prefix packages/mcps/viewer-mcp
	npm install --prefix packages/mcps/pdf-mcp
	npm run build --prefix packages/mcps/pdf-mcp
	npm install --prefix packages/mcps/sbl-mcp
	npm run build --prefix packages/mcps/sbl-mcp
	npm install --prefix packages/mcps/archive-mcp
	npm run build --prefix packages/mcps/archive-mcp

# Run MCP server (stdio transport)
serve: build-ui
	uv run ra serve

# Run MCP server (HTTP/SSE transport)
serve-http: build-ui
	uv run ra serve --port 7860

# Open MCP Inspector
inspect:
	npx @modelcontextprotocol/inspector uv run ra serve

# Format code
format:
	uv run ruff format .

# Lint and auto-fix
lint:
	uv run ruff check --fix .

# Type check
typecheck:
	uvx ty check

# Local code quality checks (format + lint + typecheck)
check: format lint typecheck

# Run tests
test:
	uv run pytest

# Run full CI pipeline via Dagger (same as GitHub Actions)
ci:
	dagger call checks
	dagger call test

# Generate changelog from conventional commits
changelog:
	uvx git-cliff --output CHANGELOG.md

# Cut a release: make release VERSION=0.5.0
release:
ifndef VERSION
	$(error VERSION is required. Usage: make release VERSION=0.5.0)
endif
	@echo "Releasing v$(VERSION)..."
	sed -i 's/^version = ".*"/version = "$(VERSION)"/' pyproject.toml
	uv lock              # keep uv.lock's root version in sync, else the tag ships a stale lock
	git add pyproject.toml uv.lock
	git commit -m "chore: bump version to $(VERSION)"
	git tag "v$(VERSION)"
	git push && git push --tags
	@echo "Done. release.yml will create the GitHub Release."

# Start ra-mcp via docker-compose on Dagger (no Docker daemon required)
compose-up:
	dagger call compose-up up --ports 7860:7860

# Test compose service health check
compose-test:
	dagger call compose-test

# Clean build artifacts
clean:
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type d -name .ruff_cache -exec rm -rf {} +
	rm -rf dist/ build/ *.egg-info

# Expose local server to the internet using Cloudflare Tunnel, then add: <tunnel_url>/mcp
tunnel:
	npx cloudflared tunnel --url http://localhost:7860

# Expose local server to the internet using ngrok, then add: <ngrok_url>/mcp
ngrok:
	npx ngrok http 7860