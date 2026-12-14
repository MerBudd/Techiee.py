"""
Fire-and-forget background tasks.

asyncio only keeps a weak reference to tasks, so a task started with a bare
asyncio.create_task() can be garbage-collected before it finishes. spawn() keeps a strong
reference until the task is done and logs any exception it raised.
"""
import asyncio

_background_tasks = set()


def _on_done(task):
    _background_tasks.discard(task)
    if not task.cancelled() and task.exception() is not None:
        print(f"⚠️ Background task {task.get_name()} failed: {task.exception()!r}", flush=True)


def spawn(coro, name=None):
    """Start a coroutine in the background and keep it alive until it finishes."""
    task = asyncio.create_task(coro, name=name)
    _background_tasks.add(task)
    task.add_done_callback(_on_done)
    return task
