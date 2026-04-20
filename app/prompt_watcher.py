import time
import logging
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import asyncio

logger = logging.getLogger(__name__)

class PromptChangeHandler(FileSystemEventHandler):
    def __init__(self, callback, loop):
        self.callback = callback
        self.loop = loop
        self.last_triggered = 0

    def on_modified(self, event):
        if event.is_directory:
            return
        if event.src_path.endswith((".md")):
            # Debounce: avoid multiple triggers for a single save
            current_time = time.time()
            if current_time - self.last_triggered > 1.0:
                logger.info(f"PromptWatcher: Detected change in {event.src_path}")
                self.last_triggered = current_time
                # Use the provided event loop to run the async callback
                asyncio.run_coroutine_threadsafe(self.callback(), self.loop)

class PromptWatcher:
    """
    Watches the prompts directory and triggers a callback on change.
    """
    def __init__(self, prompts_dir, callback):
        self.prompts_dir = prompts_dir
        self.callback = callback
        self.observer = Observer()
        self.loop = asyncio.get_event_loop()

    def start(self):
        event_handler = PromptChangeHandler(self.callback, self.loop)
        self.observer.schedule(event_handler, self.prompts_dir, recursive=False)
        self.observer.start()
        logger.info(f"PromptWatcher: Monitoring {self.prompts_dir} for changes.")

    def stop(self):
        self.observer.stop()
        self.observer.join()
        logger.info("PromptWatcher: Stopped.")

# Example usage (will be initialized in main.py)
