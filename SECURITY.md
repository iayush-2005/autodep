# Security

## Report a problem

Please do not open a public issue. Use
[private vulnerability reporting](https://github.com/iayush-2005/autodep/security/advisories/new).
Include the version (`autodep --version`), your system, and the smallest example that shows the
problem. You can expect a first answer within a week.

Only the newest version receives fixes.

## What autodep promises

1. **It never runs the scanned project.** Code, notebooks and `setup.py` are parsed as text.
   Installed packages are found by reading files in `.venv`, without starting its Python.
2. **It changes nothing without a plan and a yes.** `--yes` gives that yes in advance. `--check`,
   `--check-only` and `--dry-run` never change anything.
3. **It installs only checked names.** Flags, URLs, paths and shell characters cannot reach the
   installer. Packages that do not exist, are too new, quarantined, lookalikes, or do not contain
   the import are stopped.
4. **It installs wheels only**, because building a package runs its code.
5. **The project cannot lower its own safety.** `require_venv`, `allow`, `force` and lower age
   limits in project files are ignored, and you are told. `ignore` and `accepted_risks` only change
   the report, so installing still needs `--allow`.
6. **It stays inside the project.** Links that lead out are neither read nor written.
7. **It sends package names, nothing else.** See "What leaves the computer" in
   [docs/DESIGN.md](docs/DESIGN.md).

## What it cannot promise

- **A confirmed install starts the project's `.venv`.** Python runs `.pth` files in an environment
  when it starts. If a stranger's project came with a ready-made `.venv`, delete it and use
  `--create-venv`.
- **An installed package runs once you import it.** The guard lowers the risk. It cannot prove that
  a package is harmless.
- **A name can be fake and old.** The age check only stops new ones.
- **Indirect dependencies are not vetted.** uv and pip choose them. A `cooldown_days` setting
  covers them too.
- **Private names have to be listed.** autodep cannot know that `mycompany-tools` is private until
  you add it to `private`.

## For maintainers

CI runs with read-only permissions, actions are pinned to full commit hashes, `uv.lock` pins the
development tools with hashes, and every dependency's licence is checked.
