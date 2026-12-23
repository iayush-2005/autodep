# Contributing

Thank you for helping. Small, focused pull requests are the easiest to review.

## Set up

You need Python 3.11 or newer. [uv](https://docs.astral.sh/uv/) is used when present, otherwise pip.

```bash
git clone https://github.com/iayush-2005/autodep.git
cd autodep
make install
```

## Work

```bash
git switch -c my-change
make format   # tidy the code
make check    # everything that GitHub checks
make pr       # check, push and open the pull request
make merge    # maintainers: wait for the checks, merge and update main
```

`make check` stops at the first step that fails: lint, types, tests, licences, and autodep on
itself. `make help` lists all commands.

## Rules for the code

- **Never run or import scanned code**, and never start a program except through
  `safe_subprocess_run` in `core/policy.py`.
- Changes to a project need a plan that the user sees first.
- Print text from a project only through `escape()` in `ui/console.py`.
- Tests may not use the network. `tests/conftest.py` has a pretend PyPI, and real connections fail.
- Every fix and feature comes with a test. For a safety rule, check that the test fails when you
  remove the rule.
- New dependencies need a permissive licence and a good reason.
- Do not copy code from GPL or AGPL projects.

The structure is explained in [docs/DESIGN.md](docs/DESIGN.md).

## Update the package list

`autodep/data/packages.txt` is generated. With `top-pypi-packages.min.json` from
[hugovk.dev/top-pypi-packages](https://hugovk.dev/top-pypi-packages/):

```bash
.venv/bin/python scripts/update_package_data.py top-pypi-packages.min.json
```

Hand-picked corrections belong in `PACKAGE_MAPPINGS` in `autodep/packages.py`.

## Release

1. Update `__version__` in `autodep/__init__.py` and add a dated entry to `CHANGELOG.md`.
2. Merge the pull request and wait until the checks on main are green.
3. Run `git switch main && git pull && make release`.
4. Approve the `pypi` step on GitHub. A published version can never be replaced, only followed by
   a new one.
