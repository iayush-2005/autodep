# Project description

Ready-made texts for a profile, CV or interview.

## GitHub description

Finds the packages your Python project really needs, and stops fake, misspelled and vulnerable ones
before they are installed.

## CV line

Built **autodep**, a Python command-line tool that matches imports to packages by static analysis,
verifies unfamiliar names by reading wheel indexes on PyPI with partial downloads, and blocks
typosquatted or AI-invented packages before installation. Tested offline on Python 3.11 to 3.15.

## In an interview

- **Problem:** forgotten dependencies break projects, and simple auto-installers trust any name.
  AI tools invent package names, and attackers register them.
- **Interesting part:** a wheel is a zip file, and a zip keeps its list of files at the end. autodep
  downloads only that end, so it can see what a package provides without downloading or running it.
- **Hardest bug:** `python -m pip` searches the current folder first, so a `pip.py` in a scanned
  project was executed. The fix is Python's isolated mode and a different working folder, with a
  test that installs a real package next to hostile files.
- **A decision with numbers:** rewriting the scanner in Rust was measured and postponed. See
  [DESIGN.md](DESIGN.md#rust-not-now).
