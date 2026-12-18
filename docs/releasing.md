# Releasing

## The distribution name is not the command name

The distribution on PyPI is `pitstop-queue`. The command, the module and the
repository are all `pitstop`. They differ because `pitstop` on PyPI is
registered to someone else with no releases published, which PEP 541 can
eventually transfer and which is not worth blocking a first release on.

## Checking whether a name is free

`https://pypi.org/pypi/<name>/json` is the wrong oracle and will tell you a
taken name is free. It answers "does this project have a release", so a
registered name with nothing published returns 404 and reads as available. It
cost two renames here before the upload error said what the API would not.

Use the simple index, which answers "does this project exist":

    curl -o /dev/null -w '%{http_code}' https://pypi.org/simple/<name>/

404 is free. 200 is taken, released or not. Check every spelling in the
normalisation family, because PyPI folds `a-b`, `a_b` and `a.b` together.

## Versions

`pyproject.toml` and `src/pitstop/__init__.py` both carry the version and must
agree. `pitstop --version` reads the second, PyPI reads the first, and a
mismatch means a user's bug report names a version that was never released.

## Cutting one

1. Update `CHANGELOG.md`: move the unreleased section under the new number and
   date it.
2. Bump both version strings.
3. `python -m pytest` must pass, including the tmux suites. A release that
   skipped them is a release nobody tested on the thing it drives.
4. Merge a pull request after checks pass. Tag the merged commit on
   `main` as `vX.Y.Z` and push the tag.

The `Release` workflow then tests again on a clean runner, builds, checks the
artifacts the way PyPI will, and publishes.

Only a tag publishes. Running the workflow by hand builds and checks whatever
is on `main`, which is already on PyPI once it has been released, so a manual
run exists to verify a build rather than to ship one.

## Publishing credentials

The workflow uses PyPI Trusted Publishing, so no token is stored in the
repository or in Actions secrets. PyPI verifies the workflow's OIDC identity
instead. It needs configuring once, per project, at:

    https://pypi.org/manage/project/pitstop-queue/settings/publishing/

Owner `jackpas23`, repository `pitstop`, workflow `release.yml`,
environment `pypi`.

Then set the repository variable `PYPI_TRUSTED_PUBLISHING` to `true`, under
Settings, Secrets and variables, Actions, Variables.

The publish job is gated on that variable rather than always running. Until
the publisher is registered on PyPI, publishing fails with
`invalid-publisher`, and that red cross looks exactly like the red cross that
means a release is broken. Two different things should not look the same, so
an unconfigured repository builds, checks, and says in the run summary that it
published nothing and why.

A token in Actions secrets would also work and is worse: it is long lived, it
is copyable, and it grants upload rights to anyone who can run a workflow.

## Publishing by hand

Only for the first release, before the trusted publisher exists.

```bash
python -m build
twine check dist/*
twine upload dist/*
```

With `~/.pypirc` holding `username = __token__` and the token as the password.
Keep that file at mode 600 and never in the repository.

## After publishing

Check the install path a new user actually takes, in a clean environment:

```bash
python -m venv /tmp/check && /tmp/check/bin/pip install pitstop-queue
/tmp/check/bin/pitstop --version
/tmp/check/bin/pip list     # pip and pitstop, nothing else
```

The last line is the zero-dependency claim. It is in the README, so it gets
checked on every release rather than assumed.

## Moving the repository

Use the [distribution register](distribution.csv) before changing owners.
Each row includes a public URL, the last UTC check, what it relies on and
how to update it. Filter by `repo`, `pages`, `raw`, `marketplace`, `package`
or `gist` in `depends_on`. Keep edit credentials, private links, contact
details and submission receipts outside the repository.

- `owned` covers the project, releases and directly maintained publications.
- `mirror` means a third party renders or indexes an existing publication.
- `live` means a public directory entry was observed on the recorded date.
  Some entries expire or opt out of search indexing.
- `open-pr` means a proposed catalog entry still needs review. On acceptance,
  replace its URL with the actual entry and confirm the install path before
  marking it live. Record closed proposals as `closed`.

1. Save a private baseline with `python3 tools/traffic.py`. Export the current
   register and inventory of pending requests. Give the new maintainers
   access to the project accounts through the relevant services.
2. Run `git grep -n -e jackpas23 -e github.io -e raw.githubusercontent.com`.
   Update install commands, badge and raw URLs, `hatch_build.py`, package
   metadata, both plugin manifests, tests and the traffic tool. Preserve
   the marketplace ID `jackpas23-pitstop` for existing installs unless
   publishing a migration plan for a new ID.
3. Update the repository guard and base URL in `.github/workflows/pages.yml`.
   Update the canonical URLs, social cards, structured data, sitemap and
   `llms.txt`. [GitHub redirects repository links after a transfer](https://docs.github.com/en/repositories/creating-and-managing-repositories/transferring-a-repository),
   but the old Pages address needs separate handling. Avoid reusing the old
   repository path. Verify the new deployment before updating external links.
4. Check branch rules, Actions environments and the
   [PyPI trusted publisher](https://docs.pypi.org/trusted-publishers/adding-a-publisher/)
   for the new owner, repository, workflow and environment. Remove obsolete
   publisher access. Build and test before tagging a new CLI or plugin release.
5. Test a clean marketplace install, a PyPI install and the demo archive.
   Update each directory, open PR, discussion and notebook separately.
   For Claude Mods, check the pinned revision and regenerate the marketplace
   using the catalog's sync and build scripts. Verify public destinations
   without signing in, then update the register and take a new snapshot.

## Check discovery after a release

From a trusted checkout with GitHub CLI signed in, run `python3 -m tools.dashboard`.
It writes a private snapshot and an offline report in
`~/.local/state/pitstop/traffic/dashboard.html`. Use `--directory` to change the
output location. Keep these files outside the repository. The dashboard is a
maintainer tool and never runs when someone installs or uses Pitstop.

- Compare the current search positions with the last sample on an earlier UTC
  date. A missing response appears as unavailable. GitHub returns the first
  20 public repositories by relevance. Other search engines rank independently.
- Check the latest reported UTC dates for visits and clones. A missing day
  has no published data yet. GitHub deduplicates visitors and cloners across
  the whole 14-day window. Keep those totals separate from daily counts.
- The website row counts visits to the repository referred by the GitHub
  Pages domain. It covers every project on that domain. The site itself
  collects no page views. GitHub only supplies its top referrers.
- Downloads across published releases include the latest release and repeat
  requests. The totals cover uploaded files, excluding automatic source
  archives. Check the sample ZIP link on both the homepage and the video page
  when the examples change.
- [PyPI Stats](https://pypistats.org/faqs) excludes known mirrors in rolling
  totals. The daily breakdown uses counts for the same UTC date. Automated
  installs and tests can still contribute to those counts.
- Review catalog PR states. For a merged submission, verify its public listing
  before replacing the PR in the register. Other destinations use the most
  recent manual check. Keep private submission receipts out of source control.

To collect history, run the command hourly or daily from a trusted copy of the two
tools and `docs/distribution.csv` with their directory layout intact.
Refreshing the report only reads from GitHub and PyPI Stats. The local
PyPI cache expires at 01:30 UTC, after the scheduled daily update.
