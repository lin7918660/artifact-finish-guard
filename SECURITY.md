# Security

This tool is **not a permission or security sandbox**. It runs only commands
explicitly supplied by its operator, without shell evaluation, and attempts
to stop its direct child at a stall or deadline. It does not guarantee
termination of detached descendants. Use a dedicated output directory and
trusted commands/adapters; do not use it to control production processes.

Artifact evidence is limited to named, bounded regular files; traversal and
visible symlinks are refused. The current implementation does not defend
against hostile concurrent filesystem replacement, malicious adapters,
hard-link tricks, or fraudulent artifact content. No file content, API keys,
or customer records are sent by this package; the child is not isolated and
may do otherwise. The CLI does not expose file contents in verdicts.

Report reproducible, non-sensitive security concerns using the repository's
reporting options. For sensitive findings, use private vulnerability reporting
if available; otherwise request a private channel from the maintainer before
disclosing details. Never post credentials, personal data, or proprietary files.
