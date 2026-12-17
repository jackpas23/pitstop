# Releasing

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
4. Commit, tag `vX.Y.Z`, push the tag.

The `Release` workflow then tests again on a clean runner, builds, checks the
artifacts the way PyPI will, and publishes.

## Publishing credentials

The workflow uses PyPI Trusted Publishing, so no token is stored in the
repository or in Actions secrets. PyPI verifies the workflow's OIDC identity
instead. It needs configuring once, per project, at:

    https://pypi.org/manage/project/pitstop-cli/settings/publishing/

Owner `recursor-srt`, repository `pitstop`, workflow `release.yml`,
environment `pypi`.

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
python -m venv /tmp/check && /tmp/check/bin/pip install pitstop-cli
/tmp/check/bin/pitstop --version
/tmp/check/bin/pip list     # pip and pitstop-cli, nothing else
```

The last line is the zero-dependency claim. It is in the README, so it gets
checked on every release rather than assumed.
