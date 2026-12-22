# DataRegent™

**Governed, read-only data access for AI agents.** By [AI Runs on Data™](https://airunsondata.com).

DataRegent is an open-source [MCP](https://modelcontextprotocol.io) server that lets AI agents
(Claude, Cursor or any MCP client) explore and read your data without being able to change it.

- **Read-only by design**
- **Guardrails on every request**
- **Full activity history**
- **Works with any MCP client**
- **Open source and self-hosted**

> **Status: pre-alpha (v0.1 in development).** PostgreSQL first; more sources on the roadmap.

## Tools

| Tool | Purpose |
|---|---|
| `show_datasets` | See which datasets are available. |
| `show_schema` | See the fields of a dataset. |
| `read_data` | Read data with a `SELECT` statement. |

## Quick start

Requires Python 3.10+ and a PostgreSQL database. Create a **read-only database user** for the
agent; DataRegent is a second line of defence, not a replacement for database permissions.

```bash
git clone https://github.com/AIRunsOnData/dataregent.git
cd dataregent
pip install -e .
export DATAREGENT_POSTGRES_DSN="postgresql://reader:secret@localhost:5432/mydb"
dataregent
```

### Use it from Claude Desktop

Add this to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "dataregent": {
      "command": "dataregent",
      "env": {
        "DATAREGENT_POSTGRES_DSN": "postgresql://reader:secret@localhost:5432/mydb"
      }
    }
  }
}
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `DATAREGENT_POSTGRES_DSN` | (required) | Connection string for a read-only user. |
| `DATAREGENT_MAX_ROWS` | `1000` | Maximum rows returned per request. |
| `DATAREGENT_QUERY_TIMEOUT_MS` | `30000` | Time limit per request. |
| `DATAREGENT_ACTIVITY_DB` | `dataregent_activity.db` | Where the activity history is stored. |

## Roadmap

- [x] PostgreSQL
- [ ] Multiple data sources from one config file
- [ ] Docker image
- [ ] Data discovery and documentation for agents
- [ ] More sources: object storage and cloud warehouses
- [ ] Access policies per agent

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

## Licence

Apache 2.0. See [LICENSE](LICENSE).

DataRegent™ and AI Runs on Data™ are trademarks of Rakesh Chaudhary.
