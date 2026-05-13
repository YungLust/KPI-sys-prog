# Планувальник і менеджер пам'яті — серце симулятора.
# Реалізує round-robin планування процесів, обробку сторінкових відмов
# та алгоритми заміщення сторінок: Random і NRU.

import random

from frame import Frame
from translator import Translator, AddressFault
from task import Task
from counters import Counters


class MemoryManager:
    """
    Об'єднує планувальник CPU і менеджер віртуальної пам'яті.

    Параметри:
        num_frames  – розмір фізичної пам'яті у фреймах
        policy      – алгоритм заміщення: "random" або "nru"
        scan_period – кожні скільки звернень виконувати фоновий скан (0 = вимкн.)
        rng         – джерело випадковості
        verbose     – докладний вивід подій
    """

    POLICIES = ("random", "nru")

    def __init__(self, num_frames: int, policy: str,
                 scan_period: int, rng: random.Random,
                 verbose: bool = False):
        if policy not in self.POLICIES:
            raise ValueError(f"Unknown policy {policy!r}. Choose from {self.POLICIES}")

        self.frames: list[Frame] = [Frame(i) for i in range(num_frames)]
        self.policy = policy
        self.scan_period = scan_period
        self.rng = rng
        self.verbose = verbose

        self.counters = Counters()
        self.tasks: list[Task] = []
        self._pid_seq: int = 0

    # ------------------------------------------------------------------ #
    #  Управління процесами                                                #
    # ------------------------------------------------------------------ #

    def _create_task(self, num_pages: int, window: int,
                     shift_interval: int, lifetime: int) -> Task:
        task = Task(
            pid=self._pid_seq,
            num_pages=num_pages,
            window_size=window,
            shift_interval=shift_interval,
            rng=self.rng,
            lifetime=lifetime,
        )
        self._pid_seq += 1
        self.tasks.append(task)
        if self.verbose:
            print(f"[+] create task pid={task.pid}"
                  f" pages={num_pages} window={window}")
        return task

    def _destroy_task(self, idx: int):
        task = self.tasks[idx]
        # звільнити всі фрейми процесу
        for entry in task.address_space:
            if entry.present:
                self.frames[entry.frame_no].release()
        if self.verbose:
            print(f"[-] destroy task pid={task.pid}"
                  f" steps={task.step_count} faults={task.fault_count}")
        self.tasks.pop(idx)

    # ------------------------------------------------------------------ #
    #  Головний цикл                                                       #
    # ------------------------------------------------------------------ #

    def simulate(self, max_tasks: int, num_pages: int, window: int,
                 shift_interval: int, lifetime: int, quantum: int,
                 write_prob: float, total_accesses: int):
        """Запускає симуляцію."""

        # початкове заповнення пулу процесів
        while len(self.tasks) < max_tasks:
            self._create_task(num_pages, window, shift_interval, lifetime)

        cursor = 0
        ticks_in_slot = 0

        while self.counters.accesses < total_accesses:
            if cursor >= len(self.tasks):
                cursor = 0

            current = self.tasks[cursor]
            is_write = self.rng.random() < write_prob

            self._step(current, is_write)
            ticks_in_slot += 1

            # фоновий скан — скидання бітів accessed
            if (self.scan_period > 0
                    and self.counters.accesses % self.scan_period == 0):
                self._clock_sweep()

            # процес вичерпав бюджет
            if current.is_finished():
                self._destroy_task(cursor)
                if cursor >= len(self.tasks):
                    cursor = 0
                self._create_task(num_pages, window, shift_interval, lifetime)
                ticks_in_slot = 0
                continue

            # квант вичерпано → перемикання
            if ticks_in_slot >= quantum:
                cursor = (cursor + 1) % len(self.tasks)
                ticks_in_slot = 0

    # ------------------------------------------------------------------ #
    #  Один крок: звернення до пам'яті                                    #
    # ------------------------------------------------------------------ #

    def _step(self, task: Task, is_write: bool):
        vpn = task.locality.next_page()
        task.locality.advance()
        task.step_count += 1
        self.counters.record_access(is_write)

        try:
            Translator.translate(task, vpn, is_write)
        except AddressFault:
            self._handle_fault(task, vpn, is_write)

    # ------------------------------------------------------------------ #
    #  Обробка сторінкової відмови                                        #
    # ------------------------------------------------------------------ #

    def _handle_fault(self, task: Task, vpn: int, is_write: bool):
        task.fault_count += 1
        self.counters.record_fault()

        # шукаємо вільний фрейм
        free = next((f for f in self.frames if f.is_free()), None)
        if free is not None:
            target_frame = free
        else:
            idx = self._select_victim()
            self._evict_frame(idx)
            target_frame = self.frames[idx]

        # завантажуємо сторінку
        target_frame.assign(task.pid, vpn)
        task.address_space[vpn].load(target_frame.index, is_write)

        if self.verbose:
            print(f"  [fault] pid={task.pid} vpn={vpn}"
                  f" write={is_write} → frame={target_frame.index}")

    # ------------------------------------------------------------------ #
    #  Вибір жертви і виштовхування                                       #
    # ------------------------------------------------------------------ #

    def _select_victim(self) -> int:
        if self.policy == "random":
            return self._victim_random()
        return self._victim_nru()

    def _victim_random(self) -> int:
        occupied = [f.index for f in self.frames if not f.is_free()]
        return self.rng.choice(occupied)

    def _victim_nru(self) -> int:
        """
        NRU: ділимо фрейми на 4 класи за бітами (accessed, dirty).
        Обираємо випадковий з найменшого непорожнього класу.
        Клас 0 (не доступна, чиста) — найкраща жертва.
        """
        buckets: list[list[int]] = [[], [], [], []]
        for frame in self.frames:
            if frame.is_free():
                continue
            owner = self._find_task(frame.owner_pid)
            if owner is None:
                continue
            cls = owner.address_space[frame.mapped_vpn].nru_class()
            buckets[cls].append(frame.index)

        for bucket in buckets:
            if bucket:
                return self.rng.choice(bucket)

        return self._victim_random()  # fallback

    def _evict_frame(self, frame_idx: int):
        frame = self.frames[frame_idx]
        owner = self._find_task(frame.owner_pid)
        if owner is not None:
            entry = owner.address_space[frame.mapped_vpn]
            self.counters.record_eviction(was_dirty=entry.dirty)
            entry.evict()
        if self.verbose:
            print(f"  [evict] frame={frame_idx}"
                  f" pid={frame.owner_pid} vpn={frame.mapped_vpn}")
        frame.release()

    # ------------------------------------------------------------------ #
    #  Фоновий скан (годинниковий алгоритм — скидання бітів A)            #
    # ------------------------------------------------------------------ #

    def _clock_sweep(self):
        for task in self.tasks:
            for entry in task.address_space:
                if entry.present:
                    entry.clear_accessed()
        self.counters.clock_ticks += 1

    # ------------------------------------------------------------------ #
    #  Допоміжні методи                                                   #
    # ------------------------------------------------------------------ #

    def _find_task(self, pid: int) -> Task | None:
        for t in self.tasks:
            if t.pid == pid:
                return t
        return None

    def resident_pages(self) -> int:
        return sum(1 for f in self.frames if not f.is_free())

    def swapped_pages(self) -> int:
        return sum(
            task.address_space.swapped_count()
            for task in self.tasks
        )
