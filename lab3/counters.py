# Глобальні лічильники симуляції.

from dataclasses import dataclass, field


@dataclass
class Counters:
    """Акумулює статистику за весь час роботи симулятора."""

    accesses: int = 0
    reads: int = 0
    writes: int = 0
    faults: int = 0
    clean_evictions: int = 0
    dirty_evictions: int = 0
    clock_ticks: int = 0   # кількість фонових сканувань

    def record_access(self, is_write: bool):
        self.accesses += 1
        if is_write:
            self.writes += 1
        else:
            self.reads += 1

    def record_fault(self):
        self.faults += 1

    def record_eviction(self, was_dirty: bool):
        if was_dirty:
            self.dirty_evictions += 1
        else:
            self.clean_evictions += 1

    def fault_rate(self, per: int = 1000) -> float:
        if self.accesses == 0:
            return 0.0
        return per * self.faults / self.accesses

    def summary_dict(self) -> dict:
        return {
            "accesses": self.accesses,
            "reads": self.reads,
            "writes": self.writes,
            "faults": self.faults,
            "clean_evictions": self.clean_evictions,
            "dirty_evictions": self.dirty_evictions,
            "clock_ticks": self.clock_ticks,
        }
