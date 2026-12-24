"""The oracles of this repo: what correct means for the behaviors in docs/testing-strategy.md.

Each test runs the real commands in a temp repo. The folder uses no helper from outside it, so that a change to a
helper cannot weaken an oracle without the owner's yes. Keep this file: without it, unittest does not find the folder.
"""
