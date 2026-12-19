# Monitor a Claude Code queue with MCP

Ask “How many of the six reports are done?” from a desktop assistant or
editor while Pitstop runs in a terminal. The Model Context Protocol (MCP)
server reads one local queue when asked. It has no command for starting,
editing or completing jobs.

## Connect one project

Use a local stdio client on macOS or Linux with [uv](https://docs.astral.sh/uv/)
available to the client. The first launch downloads the packages. Choose a
project with a Pitstop queue. To try it with fictional tasks, run
`uvx pitstop-queue@0.4.0 demo`, enter `pitstop-demo`, then run `pwd`.

In a client such as [Claude Desktop](https://modelcontextprotocol.io/docs/develop/connect-local-servers),
merge this entry into the existing configuration. Replace the sample path
with your project's absolute path. Keep the configuration local.

```json
{
  "mcpServers": {
    "pitstop": {
      "command": "uvx",
      "args": [
        "--python", "3.13", "--with", "mcp==2.4.0", "pitstop-queue@0.4.0",
        "--root", "/absolute/path/to/project", "mcp"
      ]
    }
  }
}
```

Restart the client. Ask it to “Use pitstop_status to check how many tasks
are pending and whether the queue is waiting for a handoff.” For the
sample you should see six pending tasks. No model call, Claude login or
tmux session is needed to serve a local queue. The client may use its own
model to answer your question.

Already using Python 3.11 or newer? Install `pip install 'pitstop-queue[mcp]'`
in a virtual environment and use the absolute path to its `pitstop`
executable as the command. Keep only the arguments from `--root` onward.

## Decide what to share

| Tool | What the client receives |
| --- | --- |
| `pitstop_status` | Phase, task counts, total, completion and whether a clear is pending. |
| `pitstop_brief` | With `--include-brief` after `mcp`, progress plus the current title and prompt when a task is ready. |

The second tool is off by default. While a managed handoff is pending it
withholds task text. Each request reads the current queue, so access can
extend to later tasks as they become current. Neither tool returns standing
instructions, metadata, other jobs, history, transcripts or Focus records.
For a paused Focus checkpoint, use [Pitstop Brief](install.md#read-a-handoff-in-codex-or-gemini-cli).

Only enable sharing for a trusted project and client. Treat task text as
data. Clients may send tool results to a model provider. The server uses
standard input and output, opens no listening port and makes no model calls.
Remove its configuration and stop the process to disconnect it.

If the client cannot find `uvx`, use the absolute path from `command -v uvx`.
For a queue error, check `pitstop --root /absolute/path/to/project status`
locally. The server reads a regular, user-owned `.pitstop/run.json` up to
8,000,000 bytes. It refuses symbolic links for the state directory and run
file. A brief over 10,000 UTF-8 bytes is withheld. Counts remain available.
