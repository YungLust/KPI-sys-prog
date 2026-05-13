# Запис таблиці сторінок (Page Table Entry).
# Зберігає стан однієї віртуальної сторінки процесу.


class PageEntry:
    """
    Запис таблиці сторінок.

    Поля:
        present  – сторінка зараз у фізичній пам'яті
        accessed – до сторінки зверталися з моменту останнього скидання біта
        dirty    – сторінка була записана (брудна)
        frame_no – номер фізичного фрейму (-1 якщо не в пам'яті)
        swapped  – сторінка хоча б раз виштовхувалась на диск
    """

    __slots__ = ("present", "accessed", "dirty", "frame_no", "swapped")

    def __init__(self):
        self.present: bool = False
        self.accessed: bool = False
        self.dirty: bool = False
        self.frame_no: int = -1
        self.swapped: bool = False

    def load(self, frame_no: int, is_write: bool = False):
        """Завантажити сторінку у фрейм frame_no."""
        self.present = True
        self.accessed = True
        self.dirty = is_write
        self.frame_no = frame_no

    def evict(self):
        """Виштовхнути сторінку з пам'яті."""
        if self.dirty:
            self.swapped = True
        self.present = False
        self.accessed = False
        self.dirty = False
        self.frame_no = -1

    def touch(self, is_write: bool = False):
        """Зафіксувати звернення до вже завантаженої сторінки."""
        self.accessed = True
        if is_write:
            self.dirty = True

    def clear_accessed(self):
        """Скинути біт звернення (використовується фоновим сканером)."""
        self.accessed = False

    def nru_class(self) -> int:
        """
        Клас NRU: 0..3.
          0 = not accessed, not dirty
          1 = not accessed, dirty
          2 = accessed, not dirty
          3 = accessed, dirty
        """
        return (int(self.accessed) << 1) | int(self.dirty)

    def __repr__(self):
        flags = ("P" if self.present else "-") + \
                ("A" if self.accessed else "-") + \
                ("D" if self.dirty else "-")
        return f"PageEntry({flags}, frm={self.frame_no})"
