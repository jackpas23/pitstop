# Security

## What pitstop can do

It types two things into a terminal: `/clear`, and one line naming the next
task. It reads and writes one file, `.pitstop/run.json`, in your project. It
makes no network requests, has no runtime dependencies, and collects nothing.

The interesting part of its attack surface is that it sends keystrokes to a
terminal. Before it sends anything it requires the pane to be an ancestor of
the agent process, the agent to be alive and in the foreground process group,
and the prompt to be verifiably empty. It types the text, confirms that exact
string rendered, and only then sends Enter. A bug in any of those is worth
reporting.

Task prompts come from you and are shown to your agent. pitstop does not
execute them, and treats them as text throughout.

## Reporting

Use GitHub's private vulnerability reporting, under the Security tab of this
repository. That keeps the report between us until there is a fix.

Please include what an attacker would need to be able to do already, since
that is usually what decides whether something is a bug or the tool working.

If you would rather open a public issue because the impact is low, that is
fine too.

## Supported versions

The latest release. This is a young project and there are no backports.
