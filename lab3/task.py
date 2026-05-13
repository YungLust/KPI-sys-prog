# Процес (задача) у симуляторі.
# Містить адресний простір, модель локальності та лічильники.

import random
from address_space import AddressSpace
from locality import LocalityModel


class Task:
    """
    Симульований процес.

    Атрибути:
        pid         – унікальний ідентифікатор процесу
        lifetime    – максимальна кількість звернень до пам'яті (бюджет)
        step_count  – скільки звернень вже виконано
        fault_count – скільки сторінкових відмов виникло
    """

    def __init__(self, pid: int, num_pages: int, window_size: int,
                 shift_interval: int, rng: random.Random, lifetime: int = 0):
        self.pid = pid
        self.lifetime = lifetime
        self.step_count: int = 0
        self.fault_count: int = 0

        self.address_space = AddressSpace(num_pages)
        self.locality = LocalityModel(num_pages, window_size,
                                      shift_interval, rng)

    def is_finished(self) -> bool:
        return self.lifetime > 0 and self.step_count >= self.lifetime

    def __repr__(self):
        return (f"Task(pid={self.pid}, steps={self.step_count},"
                f" faults={self.fault_count})")
