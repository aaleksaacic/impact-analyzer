# Dependency graph of the program code and impact analysis

## Database

Neo4j Community with the Graph Data Science (GDS) plugin runs in Docker.

Before the first start, set a password (at least 8 characters) in `.env` in the project root:

```
NEO4J_PASSWORD='your-password'
```

Start the database and wait until it is ready:

```
docker compose up -d --wait
```

- Browser: http://localhost:7474 (user `neo4j`)
- Bolt: `bolt://localhost:7687`

To check GDS, run `RETURN gds.version()` in the Browser.

Stop the database (the data is kept):

```
docker compose down
```

> **Note:** The password is only set on the first start. Changing it in `.env` later does not
> change the password of an existing database. To change it, run
> `ALTER CURRENT USER SET PASSWORD FROM 'old' TO 'new'` against the `system` database, then
> update `.env`.
>
> `docker compose down -v` also deletes the volumes, **including all data**.
