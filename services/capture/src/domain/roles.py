class Databag:
    """Base class for ad-hoc domain data containers."""


class ValueObject:
    """Represents a value with value-based equality, validation, and calculations."""


class DomainState:
    """Represents a lifecycle phase and the operations valid in that phase."""


class Entity:
    """Preserves domain identity across changes in state."""


class AggregateRoot(Entity):
    """Protects invariants within a domain consistency boundary."""


class DomainEvent:
    """Describes a domain fact that has happened."""


class DomainPolicy:
    """Makes a focused business decision from domain facts."""


class DomainService:
    """Owns a domain operation with no natural entity or value-object owner."""


class Command:
    """Requests an operation without representing its outcome."""
