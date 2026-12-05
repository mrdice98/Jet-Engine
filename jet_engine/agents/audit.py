"""Delegation Audit - Audit trail for agent delegation."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from ..telemetry import trace_event


class AuditEventType(Enum):
    """Types of audit events."""
    DELEGATION_STARTED = "delegation_started"
    DELEGATION_COMPLETED = "delegation_completed"
    DELEGATION_FAILED = "delegation_failed"
    DELEGATION_CANCELLED = "delegation_cancelled"
    PERMISSION_CHECK = "permission_check"
    PERMISSION_GRANTED = "permission_granted"
    PERMISSION_DENIED = "permission_denied"
    LOOP_DETECTED = "loop_detected"
    COOLDOWN_APPLIED = "cooldown_applied"
    APPROVAL_REQUESTED = "approval_requested"
    APPROVAL_GRANTED = "approval_granted"
    APPROVAL_DENIED = "approval_denied"


@dataclass
class AuditEntry:
    """An audit log entry."""
    entry_id: str
    event_type: AuditEventType
    timestamp: datetime
    source_agent: str
    target_agent: Optional[str] = None
    task_id: Optional[str] = None
    task_type: Optional[str] = None
    details: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "event_type": self.event_type.value,
            "timestamp": self.timestamp.isoformat(),
            "source_agent": self.source_agent,
            "target_agent": self.target_agent,
            "task_id": self.task_id,
            "task_type": self.task_type,
            "details": self.details,
            "metadata": self.metadata,
        }
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuditEntry:
        return cls(
            entry_id=data["entry_id"],
            event_type=AuditEventType(data["event_type"]),
            timestamp=datetime.fromisoformat(data["timestamp"]),
            source_agent=data["source_agent"],
            target_agent=data.get("target_agent"),
            task_id=data.get("task_id"),
            task_type=data.get("task_type"),
            details=data.get("details", {}),
            metadata=data.get("metadata", {}),
        )


class DelegationAudit:
    """Audit trail for agent delegation."""
    
    def __init__(
        self,
        log_file: Optional[str] = None,
        max_entries: int = 100000,
    ):
        self.log_file = Path(log_file) if log_file else None
        self.max_entries = max_entries
        self._entries: list[AuditEntry] = []
        self._lock = asyncio.Lock()
        self._file_lock = asyncio.Lock()
    
    async def log(
        self,
        event_type: AuditEventType,
        source_agent: str,
        target_agent: Optional[str] = None,
        task_id: Optional[str] = None,
        task_type: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> AuditEntry:
        """Log an audit event."""
        entry = AuditEntry(
            entry_id=f"audit_{len(self._entries)}_{int(datetime.utcnow().timestamp() * 1000)}",
            event_type=event_type,
            timestamp=datetime.utcnow(),
            source_agent=source_agent,
            target_agent=target_agent,
            task_id=task_id,
            task_type=task_type,
            details=details or {},
            metadata=metadata or {},
        )
        
        async with self._lock:
            self._entries.append(entry)
            
            # Trim if over limit
            if len(self._entries) > self.max_entries:
                self._entries = self._entries[-self.max_entries:]
        
        # Write to file if configured
        if self.log_file:
            await self._write_entry(entry)
        
        trace_event("audit_logged",
                   event_type=event_type.value,
                   source=source_agent,
                   target=target_agent,
                   task_id=task_id)
        
        return entry
    
    async def _write_entry(self, entry: AuditEntry) -> None:
        """Write entry to log file."""
        async with self._file_lock:
            try:
                self.log_file.parent.mkdir(parents=True, exist_ok=True)
                with open(self.log_file, 'a') as f:
                    f.write(json.dumps(entry.to_dict()) + '\n')
            except Exception as e:
                trace_event("audit_write_error", error=str(e))
    
    async def query(
        self,
        event_type: Optional[AuditEventType] = None,
        source_agent: Optional[str] = None,
        target_agent: Optional[str] = None,
        task_id: Optional[str] = None,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
        limit: int = 1000,
    ) -> list[AuditEntry]:
        """Query audit entries."""
        async with self._lock:
            entries = self._entries
            
            if event_type:
                entries = [e for e in entries if e.event_type == event_type]
            if source_agent:
                entries = [e for e in entries if e.source_agent == source_agent]
            if target_agent:
                entries = [e for e in entries if e.target_agent == target_agent]
            if task_id:
                entries = [e for e in entries if e.task_id == task_id]
            if since:
                entries = [e for e in entries if e.timestamp >= since]
            if until:
                entries = [e for e in entries if e.timestamp <= until]
            
            return entries[-limit:]
    
    async def get_delegation_trail(self, task_id: str) -> list[AuditEntry]:
        """Get complete audit trail for a delegation task."""
        return await self.query(task_id=task_id)
    
    async def get_agent_activity(
        self,
        agent_id: str,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
    ) -> list[AuditEntry]:
        """Get all activity for an agent."""
        return await self.query(
            source_agent=agent_id,
            since=since,
            until=until,
        )
    
    async def get_statistics(
        self,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
    ) -> dict[str, Any]:
        """Get audit statistics."""
        entries = await self.query(since=since, until=until, limit=self.max_entries)
        
        by_type = {}
        by_source = {}
        by_target = {}
        
        for entry in entries:
            by_type[entry.event_type.value] = by_type.get(entry.event_type.value, 0) + 1
            by_source[entry.source_agent] = by_source.get(entry.source_agent, 0) + 1
            if entry.target_agent:
                by_target[entry.target_agent] = by_target.get(entry.target_agent, 0) + 1
        
        return {
            "total_entries": len(entries),
            "by_event_type": by_type,
            "by_source_agent": by_source,
            "by_target_agent": by_target,
            "period": {
                "since": since.isoformat() if since else None,
                "until": until.isoformat() if until else None,
            },
        }
    
    async def export(self, filepath: str) -> int:
        """Export audit log to JSON file."""
        import json
        
        async with self._lock:
            data = [e.to_dict() for e in self._entries]
            with open(filepath, 'w') as f:
                json.dump(data, f, indent=2)
            return len(data)
    
    async def import_log(self, filepath: str) -> int:
        """Import audit log from JSON file."""
        import json
        
        with open(filepath, 'r') as f:
            data = json.load(f)
        
        count = 0
        async with self._lock:
            for item in data:
                entry = AuditEntry.from_dict(item)
                self._entries.append(entry)
                count += 1
            
            # Trim if over limit
            if len(self._entries) > self.max_entries:
                self._entries = self._entries[-self.max_entries:]
        
        return count
    
    def get_stats(self) -> dict[str, Any]:
        """Get audit log statistics."""
        return {
            "total_entries": len(self._entries),
            "max_entries": self.max_entries,
            "log_file": str(self.log_file) if self.log_file else None,
        }


async def create_delegation_audit(
    log_file: Optional[str] = None,
    max_entries: int = 100000,
) -> DelegationAudit:
    """Factory to create delegation audit."""
    return DelegationAudit(log_file, max_entries)