# Contributing

The first priority is trustworthy completion evidence. Keep bug reports minimal
and synthetic; never attach secrets, customer information, private logs or
proprietary source. Include Python/OS version, a tiny reproducible script, the
expected verdict, and observed verdict.

Run `PYTHONPATH=src python3 -m unittest discover -s tests -v` and the demo
before proposing changes. Add one regression test for each false-progress or
false-completion bug. Favor the small, framework-agnostic API over unrelated
agent features. Runtime dependencies require an explicit maintenance and
security review. Do not describe a verdict as a guarantee of correctness.

For a proposed change, open an issue or a focused pull request in the repository.
Submit only code and materials you are entitled to contribute under the MIT license.
