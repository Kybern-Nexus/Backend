from datetime import datetime
import logging

# Set up the logger
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("ApplicationLogger")

def log_application_event(user_id: str, event: str, data: dict = None):
    """
    Logs application-level events.
    """
    logger.info({
        "timestamp": datetime.now().isoformat(),
        "user_id": user_id,
        "event": event,
        "data": data
    })

def log_audit_event(user_id: str, action: str, status: str, reason: str = None, data: dict = None):
    """
    Logs audit-level events for critical actions.
    """
    logger.info({
        "timestamp": datetime.now().isoformat(),
        "user_id": user_id,
        "action": action,
        "status": status,
        "reason": reason,
        "data": data
    })
