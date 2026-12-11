"""Public states used by BARBUDDY operational entities."""

from enum import StrEnum


class DrinkState(StrEnum):
    NOT_STARTED = "NOT_STARTED"
    STARTED = "STARTED"
    READY = "READY"


class TicketState(StrEnum):
    NOT_STARTED = "NOT_STARTED"
    STARTED = "STARTED"
    READY = "READY"


class InstructionState(StrEnum):
    NOT_STARTED = "NOT_STARTED"
    STARTED = "STARTED"
    DONE = "DONE"
    SKIPPED = "SKIPPED"


class ZoneState(StrEnum):
    AVAILABLE = "AVAILABLE"
    ASSIGNED = "ASSIGNED"
    READY = "READY"


class EquipmentJobState(StrEnum):
    NOT_STARTED = "NOT_STARTED"
    STARTED = "STARTED"
    DONE = "DONE"
