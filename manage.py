#!/usr/bin/env python
"""Django management for the merchandiser workbench.

`migrate` and `collectstatic` are the two deployment steps the workbench adds.
It adds no systemd unit: it is mounted inside the existing FastAPI process
(spec D3).
"""

import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "csearch.workbench.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
