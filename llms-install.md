# Check a Pitstop queue from Cline

Pitstop can answer “How many reports are finished?” while Claude Code
works through a queue. The local MCP server exposes one read-only tool,
`pitstop_status`. It reports progress and handoff state without sending
prompts, job titles or conversation history to Cline.

## Connect one queue

On macOS or Linux, make sure [uv](https://docs.astral.sh/uv/) and Cline CLI
are on your PATH. Choose a trusted project with a `.pitstop/run.json` file.
For a trial, run `uvx pitstop-queue@0.4.0 demo` in an empty folder and
enter the new `pitstop-demo` directory.

Run this from the queue directory. Check `pwd` first. The server stays
pointed at this project even when you change folders. Check `cline mcp`
for an existing entry named `pitstop` before adding one.

```sh
cline mcp add pitstop --yes -- uvx --python 3.13 --with mcp==2.4.0 pitstop-queue@0.4.0 --root "$PWD" mcp
```

For the editor extension or a client using JSON, follow the
[stdio configuration](docs/mcp.md#connect-one-project). Choose one setup
method. Keep your other servers and tool approval settings intact.

## Verify and remove

Open a new session and ask Cline to call `pitstop_status` with no arguments.
An untouched demo reports six pending jobs. If the tool reports a missing
queue, check the configured project path. The first connection downloads
the packages. Cline may send tool results to your model provider.

To remove the CLI entry, run `cline mcp remove pitstop`. For a JSON
installation, remove only the `pitstop` entry. Your local queue stays
in place.
