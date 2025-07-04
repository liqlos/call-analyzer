"""
Module for managing the global task manager instance.
This helps avoid circular imports by centralizing the task manager instance.
"""
from typing import Optional
from tasks import TaskManager
import logging
logger = logging.getLogger(__name__)

# Global task manager instance
_task_manager: Optional[TaskManager] = None

def init_task_manager(output_dir: str, model_name: str = "medium") -> TaskManager:
    """
    Initialize the global task manager.
    
    Args:
        output_dir: Directory to store task outputs
        model_name: Name of the Whisper model to use
        
    Returns:
        Initialized TaskManager instance
    """
    global _task_manager
    if _task_manager is not None:
        if _task_manager.model_name != model_name:
            logger.info("Re-initializing TaskManager with new Whisper model '%s'", model_name)
            try:
                _task_manager.update_model(model_name)
            except AttributeError:
                # Older instances without update_model – recreate
                logger.warning("update_model not found on TaskManager, creating a new instance")
                from importlib import reload
                reload(tasks)  # type: ignore
                _task_manager = TaskManager(output_dir=output_dir, model_name=model_name)
        return _task_manager
        
    _task_manager = TaskManager(output_dir=output_dir, model_name=model_name)
    return _task_manager

def get_task_manager() -> TaskManager:
    """
    Get the global task manager instance.
    
    Returns:
        TaskManager instance
        
    Raises:
        RuntimeError: If task manager is not initialized
    """
    if _task_manager is None:
        raise RuntimeError(
            "Task manager not initialized. "
            "Call init_task_manager() first."
        )
    return _task_manager
