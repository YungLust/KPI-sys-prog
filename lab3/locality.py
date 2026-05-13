# Модель локальності доступу до пам'яті.
# Симулює «гаряче вікно» сторінок, до яких процес звертається найчастіше,
# та час від часу зміщує це вікно (емуляція фази переключення).

import random


class LocalityModel:
    """
    Генерує послідовність звернень до віртуальних сторінок
    відповідно до моделі просторової локальності.

    З імовірністю HOT_PROB звернення йде до однієї з hot_window сторінок,
    що починаються від _window_start. Інакше — випадкова сторінка.
    """

    HOT_PROB = 0.9  # ймовірність звернення до «гарячого» вікна

    def __init__(self, total_pages: int, window_size: int,
                 shift_interval: int, rng: random.Random):
        self.total_pages = total_pages
        self.window_size = min(window_size, total_pages)
        self.shift_interval = shift_interval
        self.rng = rng
        self._window_start: int = 0
        self._counter: int = 0

    def next_page(self) -> int:
        """Повертає номер наступної сторінки для звернення."""
        if self.rng.random() < self.HOT_PROB:
            offset = self.rng.randrange(self.window_size)
            return (self._window_start + offset) % self.total_pages
        return self.rng.randrange(self.total_pages)

    def advance(self) -> bool:
        """
        Просуває лічильник. Якщо досягнуто shift_interval —
        зміщує гаряче вікно. Повертає True при зсуві.
        """
        self._counter += 1
        if self._counter % self.shift_interval == 0:
            self._window_start = self.rng.randrange(self.total_pages)
            return True
        return False
