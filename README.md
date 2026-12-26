# Impact Analyzer

Dependency graph of the program code and impact analysis.

The tool works with local projects. It stores the graph in Neo4j and uses an LLM that runs
locally (Ollama) or in the cloud (Google Gemini).

> **Status:** early development. The database, the settings and the basic CLI are in place;
> the analysis itself is not implemented yet.

## Requirements

- Python 3.11 or newer
- Docker with Docker Compose
- [Ollama](https://ollama.com) or a Google API key (not needed until the LLM features exist)

## Setup

The commands are for PowerShell, run from the project root.

1. Create a virtual environment and install the project:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   python -m pip install -e ".[dev]"
   ```

2. Create `.env` (skip this if you already have one, the command overwrites it):

   ```powershell
   Copy-Item .env.example .env
   ```

   Set `NEO4J_PASSWORD` in it, at least 8 characters. Never commit `.env`.

3. Start the database:

   ```powershell
   docker compose up -d --wait
   ```

4. Check that the CLI works:

   ```powershell
   impact-analyzer --version
   ```

## Settings

Settings are read from environment variables or from `.env`.

| Name | Default | Required |
|---|---|---|
| `NEO4J_PASSWORD` | – | always |
| `NEO4J_URI` | `bolt://localhost:7687` | no |
| `NEO4J_USERNAME` | `neo4j` | no |
| `LLM_PROVIDER` | `ollama` (or `google`) | no |
| `LLM_MODEL` | `gemma3:4b` for Ollama, `gemini-3.8-flash` for Google | no |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | no |
| `GOOGLE_API_KEY` | – | when `LLM_PROVIDER=google` |

## Database

Neo4j Community with the Graph Data Science (GDS) plugin runs in Docker.

| Action | Command |
|---|---|
| Start and wait until ready | `docker compose up -d --wait` |
| Stop, keep the data | `docker compose down` |
| Show logs | `docker compose logs neo4j` |

- Browser: http://localhost:7474 (user `neo4j`)
- Bolt: `bolt://localhost:7687`

To check GDS, run `RETURN gds.version()` in the Browser.

> **Note:** The password is only set on the first start. Changing it in `.env` later does not
> change the password of an existing database. To change it, run
> `ALTER CURRENT USER SET PASSWORD FROM 'old' TO 'new'` against the `system` database, then
> update `.env`.
>
> `docker compose down -v` also deletes the volumes, **including all data**.

## Project structure

```
src/impact_analyzer/
  cli.py          command line entry point
  config.py       settings
  models.py       shared data models (planned)
  sources/        reading local projects (planned)
  parser/         code parsing (planned)
  graph/          storing the graph in Neo4j (planned)
  queries/        graph queries (planned)
  simulation/     change impact simulation (planned)
  llm/            Ollama and Google clients (planned)
  tui/            terminal interface (planned)
tests/            tests
docs/             documentation
docker-compose.yml
.env.example      template for .env
```

## Development

```powershell
python -m pytest
ruff check .
ruff format .
```
