# angel

> **AI agents propose. A human signs. Then it runs.**

angel puts a human signature between an AI agent and your infrastructure. The agent can ask for two actions:

- **merge** a Subversion branch into `trunk`
- **run** a [Semaphore UI](https://semaphoreui.com) task

Nothing happens until a human reviews the exact action and signs it with a FIDO2 key or passkey.

> [!WARNING]
> **Status: specification stage.** There is no usable release yet. This README describes the target design.

## How it works

```text
agent ──MCP──▶ angel-mcp ──▶ angel-service ──▶ Subversion / Semaphore UI
                                   ▲
                                   │ review + WebAuthn signature
                                 human
```

1. The agent submits a request through MCP.
2. The service builds the exact action itself: the full diff, or the template, hosts and variables.
3. The human reviews it on the approval page and signs.
4. The service checks that nothing has changed, then executes the action once.
5. The agent reads the result.

## Security model

The agent is treated as untrusted: it may be mistaken or manipulated. Three properties must hold, even if the MCP server is compromised:

1. No action without a valid signature made for that exact action.
2. One signature leads to at most one execution.
3. What runs is what was displayed.

The agent never holds the credentials used to merge or run. If the outcome of an action is uncertain, the service stops and asks a human. It never retries.

These properties assume that the agent has no root access to the service host, and no other credentials that can write to `trunk` or start tasks.

## Components

| Directory | Component | Role |
|---|---|---|
| `service/` | `angel-service` | stores requests, verifies signatures, executes actions |
| `mcp/` | `angel-mcp` | MCP server used by agents, without write credentials |
| `extension/` | code-server extension | shows pending requests and opens the approval page; never signs |
| `cli/` | `angel` CLI | manages work items, branches and local updates; holds no secrets |

## MCP tools

| Tool | Purpose |
|---|---|
| `svn_merge` | request a merge |
| `sema_run` | request a task run |
| `angel_status` | read the state of a request |
| `angel_output` | read the task log |
| `angel_cancel` | cancel a pending request |

## Requirements

- Python 3.12 or later
- Subversion 1.14 or later
- Semaphore UI
- an HTTPS reverse proxy, such as nginx
- a FIDO2 security key or passkey

Production target: FreeBSD 15. CI also runs on Linux, and on macOS for the CLI.

## Documentation

The specifications are in French:

- [Installation, configuration and key enrollment](doc/installation.md)
- [Requirements and their tests](doc/traceability.md)
- [Publishing a release](doc/release.md)
- [Service](doc/specification-service.md) (start here)
- [MCP server](doc/specification-mcp.md)
- [code-server extension](doc/specification-extension.md)
- [Command-line tool](doc/specification-cli.md)
- [Quality rules](doc/quality.md)

## Contributing

Read the specification first. If something is unclear or touches security, open an issue before writing code.

Every pull request must pass all quality checks:

```sh
./scripts/publish.sh --quality
```

To run them before every push, enable the hook once per working copy:

```sh
git config core.hooksPath scripts/hooks
```

Never include real hostnames, credentials, logs or configuration in issues, tests or commits. Use `example.org`.

## Reporting a vulnerability

Do not open a public issue. Use **Security → Report a vulnerability** in this repository.

## License

[MIT](LICENSE)