---
description: Review a finished change in a fresh session. Report defects, weak tests, and scope drift. Use after the check passes and before the merge. Changes no file.
mode: all
permissions:
  - action: "*"
    resource: "*"
    effect: deny
  - action: read
    resource: "*"
    effect: allow
  - action: grep
    resource: "*"
    effect: allow
  - action: glob
    resource: "*"
    effect: allow
  - action: shell
    resource: "*"
    effect: allow
---
