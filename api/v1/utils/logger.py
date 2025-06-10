import logging
# from logging_loki import LokiHandler
from pythonjsonlogger import jsonlogger

# handler = LokiHandler(
#     url="http://localhost:3100/loki/api/v1/push",
#     tags={"application": "martplaza"}
# )

log_formatter = jsonlogger.JsonFormatter()
# handler.setFormatter(log_formatter)

logger = logging.getLogger("martplaza")
logger.setLevel(logging.INFO)
# logger.addHandler(handler)
