Before signing, `sign-ingest-manifest` checks the destination and makes a best-effort check of recorded commands and other manifest keys and values.
It checks argument starts, redirect targets (`<`, `>`, `>>`, `2>`), `NAME=` and `--option=` values, `PYTHONPATH` entries, and paths attached to `@`, `-o`, curl bundles ending in `o` after flags from `46fsSL`, or tar `-xf`.
It flags `/Users`, `/home`, `/root`, `/private`, `/tmp`, `/var`, `/Volumes`, `/mnt`, `/media`, `/System/Volumes/Data`, `~/`, `~name`, `$HOME`, `$TMPDIR`, `file:/`, `git+file:/`, Windows drive paths and UNC shares.
Shell escapes, percent encoding, other roots, ambiguous options, quoted prose and the `<scratch>/` directory convention can hide paths.
So can a `PYTHONPATH` value that contains `://` or a Windows drive, `curl` or `tar` run by full path or through `env`, and a path written directly after a placeholder that starts with a directory.
