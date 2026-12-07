# BarBuddy proprietary source excerpt. For evaluation only. See NOTICE.md.
# ApplicationService method excerpt. The private controller, receipt store, error types,
# publication and planner lifecycle are omitted. The callback is a synchronous mutation.
from __future__ import annotations


class ApplicationService:
    async def execute(
        self, session_id: str, key: str, fingerprint: str, change: Callable[[], object]
    ) -> Snapshot:
        """Commit and record the receipt before yielding to planning or another command."""
        # Session identity and idempotency keys guard duplicate and stale commands.
        if session_id != self.snapshot.session_id:
            if (session_id, key, fingerprint) == self._last_reset:
                return self.snapshot
            raise CommandError(409, "stale_session", "Refresh the operational session")
        previous = self._receipts.get(key)
        if previous is not None and previous != fingerprint:
            raise CommandError(409, "idempotency_conflict", "Key was used for a different command")
        if previous is None:
            before = self.controller.state
            try:
                change()
            except KeyError as error:
                raise CommandError(404, "not_found", str(error.args[0])) from error
            except ValueError as error:
                raise CommandError(409, "transition_conflict", str(error)) from error
            if self.snapshot.session_id != session_id:
                self._last_reset = (session_id, key, fingerprint)
            else:
                self._receipts[key] = fingerprint
                if before is not self.controller.state:
                    self._publish()
            self.kick()
        if self._dispatch_task is not None:
            await asyncio.shield(self._dispatch_task)
        return self.snapshot
