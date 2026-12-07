"""JET ENGINE - Task System Tests"""

import asyncio
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from jet_engine.tasks import (
    TaskManager,
    WorkerConfig,
    TaskRecord,
    TaskState,
    TaskPriority,
    CheckpointManager,
    CheckpointConfig,
    FileCheckpointStore,
    create_checkpoint_manager,
    IdempotencyKeyManager,
    MemoryIdempotencyStore,
    TaskHistory,
    create_task_history,
    get_task_manager,
)


# Module-level functions that can be loaded by the task manager
def simple_task_sync(x: int, y: int, checkpoint=None) -> int:
    return x + y


def simple_task_multiply(x: int, y: int, checkpoint=None) -> int:
    return x * y


async def simple_task_async(x: int, y: int, checkpoint=None) -> int:
    await asyncio.sleep(0.01)
    return x + y


def failing_task(checkpoint=None) -> str:
    raise ValueError("Task failed!")


flaky_attempt = [0]


async def flaky_task(checkpoint=None) -> str:
    global flaky_attempt
    flaky_attempt[0] += 1
    if flaky_attempt[0] < 3:
        raise ValueError("Temporary failure")
    return "success"


async def long_task(checkpoint=None) -> str:
    await asyncio.sleep(10)
    return "done"


async def idempotent_task(checkpoint=None) -> str:
    return "executed"


async def simple_task(checkpoint=None) -> str:
    return "done"


async def simple_task_global(checkpoint=None) -> str:
    return "global test"


class TestTaskRecord:
    """Test TaskRecord dataclass."""

    def test_task_record_creation(self):
        """Test creating a task record."""
        record = TaskRecord(
            task_id="test-1",
            name="test_task",
            agent_id="test-agent",
            session_id="test-session",
            function="module:function",
            args=(1, 2),
            kwargs={"key": "value"},
            priority=TaskPriority.HIGH,
        )
        assert record.task_id == "test-1"
        assert record.name == "test_task"
        assert record.state == TaskState.CREATED
        assert record.priority == TaskPriority.HIGH

    def test_task_record_to_dict(self):
        """Test task record serialization."""
        record = TaskRecord(
            task_id="test-1",
            name="test_task",
            agent_id="test-agent",
            session_id="test-session",
            function="module:function",
        )
        data = record.to_dict()
        assert data["task_id"] == "test-1"
        assert data["state"] == "created"
        assert data["priority"] == 50  # NORMAL

    def test_task_record_from_dict(self):
        """Test task record deserialization."""
        data = {
            "task_id": "test-1",
            "name": "test_task",
            "agent_id": "test-agent",
            "session_id": "test-session",
            "function": "module:function",
            "args": [1, 2],
            "kwargs": {"key": "value"},
            "state": "running",
            "priority": 100,
            "progress": 0.5,
            "progress_message": "halfway",
            "result": None,
            "error": None,
            "error_traceback": None,
            "max_retries": 3,
            "retry_count": 0,
            "retry_delay": 1.0,
            "retry_backoff": 2.0,
            "checkpoint_data": {},
            "last_checkpoint": None,
            "checkpoint_interval": 30.0,
            "idempotency_key": None,
            "created_at": "2024-01-01T00:00:00",
            "started_at": None,
            "completed_at": None,
            "updated_at": "2024-01-01T00:00:00",
            "metadata": {},
            "tags": [],
        }
        record = TaskRecord.from_dict(data)
        assert record.task_id == "test-1"
        assert record.state == TaskState.RUNNING
        assert record.priority == TaskPriority.HIGH
        assert record.progress == 0.5

    def test_task_can_retry(self):
        """Test retry eligibility."""
        record = TaskRecord(
            task_id="test-1",
            name="test_task",
            agent_id="test-agent",
            session_id="test-session",
            function="module:function",
            max_retries=3,
            retry_count=1,
            state=TaskState.FAILED,
        )
        assert record.can_retry() is True

        record.retry_count = 3
        assert record.can_retry() is False

        record.state = TaskState.COMPLETED
        assert record.can_retry() is False

    def test_task_is_terminal(self):
        """Test terminal state check."""
        record = TaskRecord(
            task_id="test-1",
            name="test_task",
            agent_id="test-agent",
            session_id="test-session",
            function="module:function",
        )
        record.state = TaskState.COMPLETED
        assert record.is_terminal() is True

        record.state = TaskState.RUNNING
        assert record.is_terminal() is False

    def test_task_get_next_retry_delay(self):
        """Test retry delay calculation."""
        record = TaskRecord(
            task_id="test-1",
            name="test_task",
            agent_id="test-agent",
            session_id="test-session",
            function="module:function",
            retry_delay=1.0,
            retry_backoff=2.0,
            retry_count=0,
        )
        assert record.get_next_retry_delay() == 1.0

        record.retry_count = 1
        assert record.get_next_retry_delay() == 2.0

        record.retry_count = 2
        assert record.get_next_retry_delay() == 4.0


class TestTaskManager:
    """Test TaskManager functionality."""

    @pytest.fixture
    async def task_manager(self):
        """Create a task manager for testing."""
        config = WorkerConfig(max_concurrent=2, default_timeout=10.0)
        manager = TaskManager(config)
        await manager.start()
        yield manager
        await manager.stop(wait=True)

    @pytest.mark.asyncio
    async def test_task_manager_start_stop(self):
        """Test task manager can start and stop."""
        config = WorkerConfig(max_concurrent=1)
        manager = TaskManager(config)
        await manager.start()
        assert manager._running is True
        await manager.stop(wait=True)
        assert manager._running is False

    @pytest.mark.asyncio
    async def test_submit_sync_task(self, task_manager):
        """Test submitting a synchronous task."""
        task = task_manager.submit_task(
            "add_numbers",
            "test-agent",
            "test-session",
            simple_task_sync,
            1, 2,
            priority=TaskPriority.NORMAL,
        )

        assert task.task_id is not None
        assert task.name == "add_numbers"
        assert task.agent_id == "test-agent"
        assert task.priority == TaskPriority.NORMAL
        assert task.state in (TaskState.CREATED, TaskState.QUEUED)

    @pytest.mark.asyncio
    async def test_submit_async_task(self, task_manager):
        """Test submitting an async task."""
        task = task_manager.submit_task(
            "multiply_numbers",
            "test-agent",
            "test-session",
            simple_task_async,
            6, 7,
        )

        assert task is not None
        assert task.name == "multiply_numbers"

    @pytest.mark.asyncio
    async def test_task_execution(self, task_manager):
        """Test task execution completes."""
        task = task_manager.submit_task(
            "add_async",
            "test-agent",
            "test-session",
            simple_task_async,
            10, 20,
        )

        # Wait for task to complete
        for _ in range(100):
            await asyncio.sleep(0.01)
            updated = task_manager.get_task(task.task_id)
            if updated.state == TaskState.COMPLETED:
                break

        assert updated.state == TaskState.COMPLETED
        assert updated.result == 30

    @pytest.mark.asyncio
    async def test_task_failure_handling(self, task_manager):
        """Test task failure handling."""
        task = task_manager.submit_task(
            "failing_task",
            "test-agent",
            "test-session",
            failing_task,
        )

        # Wait for task to fail
        for _ in range(100):
            await asyncio.sleep(0.01)
            updated = task_manager.get_task(task.task_id)
            if updated.state in (TaskState.FAILED, TaskState.RETRYING):
                break

        # Should be in RETRYING or FAILED state
        assert updated.state in (TaskState.FAILED, TaskState.RETRYING)
        assert updated.error is not None
        assert "Task failed!" in updated.error

    @pytest.mark.asyncio
    async def test_task_retry(self, task_manager):
        """Test task retry mechanism."""
        global flaky_attempt
        flaky_attempt = [0]

        task = task_manager.submit_task(
            "flaky_task",
            "test-agent",
            "test-session",
            flaky_task,
            max_retries=5,
            retry_delay=0.01,
            retry_backoff=1.0,
        )

        # Wait for task to complete
        for _ in range(200):
            await asyncio.sleep(0.01)
            updated = task_manager.get_task(task.task_id)
            if updated.state == TaskState.COMPLETED:
                break

        assert updated.state == TaskState.COMPLETED
        assert updated.result == "success"
        assert updated.retry_count == 2

    @pytest.mark.asyncio
    async def test_task_cancel(self, task_manager):
        """Test task cancellation."""
        task = task_manager.submit_task(
            "long_task",
            "test-agent",
            "test-session",
            long_task,
        )

        # Cancel immediately
        success = await task_manager.cancel_task(task.task_id)
        assert success is True

        updated = task_manager.get_task(task.task_id)
        assert updated.state == TaskState.CANCELLED

    @pytest.mark.asyncio
    async def test_task_retry_manual(self, task_manager):
        """Test manual task retry."""
        task = task_manager.submit_task(
            "fail_once",
            "test-agent",
            "test-session",
            failing_task,
            max_retries=0,  # Disable auto-retry
        )

        # Wait for failure
        for _ in range(100):
            await asyncio.sleep(0.01)
            updated = task_manager.get_task(task.task_id)
            if updated.state == TaskState.FAILED:
                break

        # Retry manually
        success = await task_manager.retry_task(task.task_id)
        assert success is True

        updated = task_manager.get_task(task.task_id)
        assert updated.state == TaskState.QUEUED
        assert updated.retry_count == 0

    @pytest.mark.asyncio
    async def test_task_idempotency(self, task_manager):
        """Test idempotency key prevents duplicate execution."""
        task1 = task_manager.submit_task(
            "idempotent",
            "test-agent",
            "test-session",
            idempotent_task,
            idempotency_key="unique-key-1",
        )

        task2 = task_manager.submit_task(
            "idempotent",
            "test-agent",
            "test-session",
            idempotent_task,
            idempotency_key="unique-key-1",
        )

        # Should return the same task
        assert task1.task_id == task2.task_id

    @pytest.mark.asyncio
    async def test_task_priority_queues(self, task_manager):
        """Test tasks are queued by priority."""
        task_low = task_manager.submit_task(
            "low",
            "test-agent",
            "test-session",
            simple_task_multiply,
            "low",
            priority=TaskPriority.LOW,
        )

        task_high = task_manager.submit_task(
            "high",
            "test-agent",
            "test-session",
            simple_task_multiply,
            "high",
            priority=TaskPriority.HIGH,
        )

        # Both should be submitted
        assert task_low.priority == TaskPriority.LOW
        assert task_high.priority == TaskPriority.HIGH

    @pytest.mark.asyncio
    async def test_list_tasks(self, task_manager):
        """Test listing tasks with filters."""
        # Submit multiple tasks
        task1 = task_manager.submit_task(
            "task1",
            "agent-a",
            "session-1",
            simple_task,
        )
        task2 = task_manager.submit_task(
            "task2",
            "agent-b",
            "session-2",
            simple_task,
        )

        # Wait for tasks to complete
        for _ in range(100):
            await asyncio.sleep(0.01)
            t1 = task_manager.get_task(task1.task_id)
            t2 = task_manager.get_task(task2.task_id)
            if t1.state == TaskState.COMPLETED and t2.state == TaskState.COMPLETED:
                break

        # Filter by agent
        agent_a_tasks = task_manager.list_tasks(agent_id="agent-a")
        assert len(agent_a_tasks) >= 1
        assert all(t.agent_id == "agent-a" for t in agent_a_tasks)

        # Filter by state - check completed tasks
        completed_tasks = task_manager.list_tasks(state=TaskState.COMPLETED)
        assert len(completed_tasks) >= 2

    @pytest.mark.asyncio
    async def test_task_manager_stats(self, task_manager):
        """Test task manager statistics."""
        task_manager.submit_task(
            "stats_task",
            "test-agent",
            "test-session",
            simple_task,
        )

        stats = task_manager.get_stats()
        assert "total_tasks" in stats
        assert "by_state" in stats
        assert "running_tasks" in stats
        assert "queue_sizes" in stats
        assert "workers" in stats
        assert stats["total_tasks"] >= 1


class TestCheckpointManager:
    """Test CheckpointManager functionality."""

    def test_checkpoint_manager_creation(self):
        """Test creating a checkpoint manager."""
        config = CheckpointConfig(
            store=FileCheckpointStore("./test_checkpoints"),
            interval_seconds=10.0,
        )
        manager = CheckpointManager(config)
        assert manager is not None
        assert manager.config.interval_seconds == 10.0

    @pytest.mark.asyncio
    async def test_checkpoint_save_load(self):
        """Test saving and loading checkpoints."""
        config = CheckpointConfig(
            store=FileCheckpointStore("./test_checkpoints"),
        )
        manager = CheckpointManager(config)
        task_id = "test-task-1"

        await manager.save_checkpoint(task_id, {"step": 1, "data": "checkpoint1"})
        await manager.save_checkpoint(task_id, {"step": 2, "data": "checkpoint2"})

        checkpoint = await manager.load_checkpoint(task_id)
        assert checkpoint is not None
        assert checkpoint["step"] == 2
        assert checkpoint["data"] == "checkpoint2"

    @pytest.mark.asyncio
    async def test_checkpoint_list(self):
        """Test listing checkpoints."""
        config = CheckpointConfig(
            store=FileCheckpointStore("./test_checkpoints"),
        )
        manager = CheckpointManager(config)

        await manager.save_checkpoint("task-1", {"data": "a"})
        await manager.save_checkpoint("task-2", {"data": "b"})
        await manager.save_checkpoint("task-1", {"data": "c"})

        checkpoints = await manager.config.store.list_checkpoints()
        assert "task-1" in checkpoints
        assert "task-2" in checkpoints


class TestIdempotencyKeyManager:
    """Test IdempotencyKeyManager functionality."""

    def test_idempotency_manager_creation(self):
        """Test creating idempotency key manager."""
        manager = IdempotencyKeyManager()
        assert manager is not None

    def test_generate_key(self):
        """Test generating idempotency keys."""
        manager = IdempotencyKeyManager()
        key1 = manager.generate_key("task_name", {"arg1": "value1"})
        key2 = manager.generate_key("task_name", {"arg1": "value1"})
        key3 = manager.generate_key("task_name", {"arg1": "value2"})

        assert key1 == key2  # Same inputs = same key
        assert key1 != key3  # Different inputs = different key

    @pytest.mark.asyncio
    async def test_check_and_reserve(self):
        """Test checking and reserving keys."""
        manager = IdempotencyKeyManager(store=MemoryIdempotencyStore())
        key = "test-key-123"

        # First check should reserve
        is_new, result = await manager.check_and_reserve(key, "test_operation", {"arg": "value"})
        assert is_new is True
        assert result is None

        # Second check should return cached result (not new)
        is_new2, result2 = await manager.check_and_reserve(key, "test_operation", {"arg": "value"})
        assert is_new2 is False

    @pytest.mark.asyncio
    async def test_complete_and_get_result(self):
        """Test completing and getting results."""
        manager = IdempotencyKeyManager(store=MemoryIdempotencyStore())
        key = "test-key-456"

        await manager.check_and_reserve(key, "test_operation", {"arg": "value"})
        await manager.complete(key, result="success")

        result = await manager.get_result(key)
        assert result == "success"

    @pytest.mark.asyncio
    async def test_invalidate(self):
        """Test invalidating keys."""
        manager = IdempotencyKeyManager(store=MemoryIdempotencyStore())
        key = "test-key-789"

        await manager.check_and_reserve(key, "test_operation", {"arg": "value"})
        await manager.invalidate(key)

        # Should be able to reserve again
        is_new, _ = await manager.check_and_reserve(key, "test_operation", {"arg": "value"})
        assert is_new is True


class TestTaskHistory:
    """Test TaskHistory functionality."""

    def test_task_history_creation(self):
        """Test creating task history."""
        history = TaskHistory()
        assert history is not None

    @pytest.mark.asyncio
    async def test_record_task_event(self):
        """Test recording task events."""
        history = TaskHistory()
        task_id = "test-task-1"

        await history.record_event(task_id, "started", {"agent": "test"})
        await history.record_event(task_id, "progress", {"progress": 0.5})
        await history.record_event(task_id, "completed", {"result": "success"})

        events = await history.get_task_history(task_id)
        assert len(events) == 3
        assert events[0].event_type == "started"
        assert events[1].event_type == "progress"
        assert events[2].event_type == "completed"

    @pytest.mark.asyncio
    async def test_get_task_stats(self):
        """Test getting task statistics."""
        history = TaskHistory()
        task_id = "summary-task-1"

        await history.record_event(task_id, "started", {})
        await history.record_event(task_id, "completed", {"result": "done"})

        stats = await history.get_task_stats(task_id)
        assert stats["task_id"] == task_id
        assert stats["total_events"] == 2
        assert stats["final_state"] == "completed"

    @pytest.mark.asyncio
    async def test_get_analytics(self):
        """Test getting analytics."""
        history = TaskHistory()
        task_id = "analytics-task-1"

        await history.record_event(task_id, "started", {})
        await history.record_event(task_id, "completed", {"result": "done"})

        analytics = await history.get_analytics()
        assert "total_events" in analytics
        assert "by_type" in analytics
        assert analytics["total_events"] >= 2


class TestGlobalTaskManager:
    """Test global task manager access."""

    def test_get_task_manager(self):
        """Test getting global task manager."""
        manager = get_task_manager()
        assert manager is not None
        assert isinstance(manager, TaskManager)

    @pytest.mark.asyncio
    async def test_global_manager_operations(self):
        """Test global manager basic operations."""
        manager = get_task_manager()

        task = manager.submit_task(
            "global_test",
            "global-agent",
            "global-session",
            simple_task_global,
        )

        assert task is not None
        assert task.name == "global_test"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
