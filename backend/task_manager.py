"""
Module for managing the global task manager instance.
This helps avoid circular imports by centralizing the task manager instance.
"""
import logging
from typing import Optional

from tasks import (
    TaskManager,
)
from tasks import (
    get_task_manager as _tasks_get_task_manager,
)
from tasks import (
    init_task_manager as _tasks_init_task_manager,
)

logger = logging.getLogger(__name__)

# Global task manager instance
# NOTE: We now delegate singleton to tasks module to avoid duplicate instances.
# Keeping a module-level variable only for backward compatibility (not strictly needed)
_task_manager: Optional[TaskManager] = None

def init_task_manager(output_dir: str, model_name: str = "medium") -> TaskManager:
    """Initialize or retrieve the global TaskManager via the canonical implementation in tasks.py."""
    return _tasks_init_task_manager(output_dir=output_dir, model_name=model_name)


def get_task_manager() -> TaskManager:
    """
    Get the global task manager instance.
    
    Returns:
        TaskManager instance
        
    Raises:
        RuntimeError: If task manager is not initialized
    """
    # Always delegate to the canonical implementation in tasks.py
    return _tasks_get_task_manager()
