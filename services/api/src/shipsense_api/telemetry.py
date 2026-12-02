"""Console diagnostics with caller-owned fields and no exception metadata."""

import logging

logger = logging.getLogger("shipsense")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    logger.addHandler(handler)
logger.propagate = False
