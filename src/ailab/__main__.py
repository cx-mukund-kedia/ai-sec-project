"""Allow ``python -m ailab`` as an alternative to the ``ailab`` script."""

from ailab.cli import main

raise SystemExit(main())
