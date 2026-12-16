"""Request-local evidence for empty feeds. No extra reads or user identifiers."""
from dataclasses import dataclass


@dataclass
class FeedDiagnostics:
    price_conflict: bool = False
    size_rejected: bool = False
    size_passed: bool = False
    filters_rejected: bool = False
    context_rejected: bool = False
    duplicate: bool = False

    def empty_reason(self):
        if self.price_conflict:
            return 'price_conflict'
        if self.duplicate:
            return 'no_new_items'
        if self.context_rejected:
            return 'occasion'
        if self.filters_rejected:
            return 'filters'
        if self.size_rejected and not self.size_passed:
            return 'size_unconfirmed'
        return 'constraints'
