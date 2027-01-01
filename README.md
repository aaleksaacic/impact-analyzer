# Impact Analyzer

Dependency graph of the program code and impact analysis.

The tool works with local projects. It stores the graph in Neo4j and uses an LLM that runs
locally (Ollama) or in the cloud (Google Gemini).

> **Status:** early development. The tool can scan a project and store its graph in Neo4j; the
> impact analysis is not implemented yet.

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
| Check the connection | `impact-analyzer check-db` |

- Browser: http://localhost:7474 (user `neo4j`)
- Bolt: `bolt://localhost:7687`

To check GDS, run `RETURN gds.version()` in the Browser.

> **Note:** The password is only set on the first start. Changing it in `.env` later does not
> change the password of an existing database. To change it, run
> `ALTER CURRENT USER SET PASSWORD FROM 'old' TO 'new'` against the `system` database, then
> update `.env`.
>
> `docker compose down -v` also deletes the volumes, **including all data**.

## Scanning a project

```powershell
impact-analyzer scan tests/demo_project
```

This writes the graph of the project to the database, **instead of the graph that is there**. If
the writing fails, the old graph stays as it was.

To see the graph, open http://localhost:7474, log in as `neo4j` with the password from `.env` and
run:

```cypher
MATCH (n) OPTIONAL MATCH (n)-[r]->(m) RETURN n, r, m LIMIT 300
```

## Parser

`scan_project` reads all Python files of a project, without running them, and returns its code
graph:

```python
from pathlib import Path

from impact_analyzer.parser import scan_project

result = scan_project(Path("tests/demo_project"))

for relation in result.relations:
    print(relation.type.value, relation.source, "->", relation.target, relation.lines)
```

The result contains the files, classes and functions, the relations between them, the unresolved
calls and the files that could not be parsed.

| Relation | Meaning |
|---|---|
| `CONTAINS` | a file contains a class or a function, a class contains a method or a class |
| `IMPORTS` | a file imports another file of the project |
| `INHERITS` | a class inherits another class of the project |
| `CALLS` | a function calls another function, with the lines of all calls |

The ID of a class or a function is its full name, e.g. `shop.repo.OrderRepo.save`. If the same name
is defined more than once, such as a property and its setter, the first definition keeps the name
and the next ones get a number: `shop.Order.price#2`. Calls lead to the first definition.
Signatures marked with `@overload` are skipped.

Types are taken from annotations and from the places where objects are created. If the target of
a call cannot be determined, it is not guessed. Every call inside a function that is not connected
to a project function is listed in `unresolved_calls` with a reason:

| Reason | Meaning |
|---|---|
| `BUILTIN` | built into Python, e.g. `print(x)` |
| `EXTERNAL` | from outside the project, including the standard library |
| `NO_INIT` | creates an object of a project class that does not define `__init__` itself |
| `UNKNOWN` | the target cannot be determined |

Known limits:

- Calls outside functions are not recorded.
- Return types of functions are not followed, so in `get_repo().save()` the call of `save` stays
  unresolved.
- An inherited `__init__` is not connected when an object is created.
- Names from star imports are not resolved.

## Project structure

```
src/impact_analyzer/
  cli.py          command line entry point
  config.py       settings
  models.py       shared data models
  sources/        reading local projects (planned)
  parser/         code parsing
  graph/          connection to Neo4j, graph schema and storing the graph
  queries/        graph queries (planned)
  simulation/     change impact simulation (planned)
  llm/            Ollama and Google clients (planned)
  tui/            terminal interface (planned)
tests/            tests and the demo project they use
docs/             documentation
docker-compose.yml
.env.example      template for .env
```

## Development

```powershell
python -m pytest
python -m pytest -m database
ruff check .
ruff format .
```

The first command skips the tests that need the database. The second one runs only those, so
start the database before it.
