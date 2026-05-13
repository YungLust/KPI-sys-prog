# Таблиця сторінок процесу — набір PageEntry для кожної віртуальної сторінки.

from page_entry import PageEntry


class AddressSpace:
    """
    Адресний простір процесу.
    Містить масив записів таблиці сторінок для всіх num_pages
    віртуальних сторінок.
    """

    def __init__(self, num_pages: int):
        if num_pages <= 0:
            raise ValueError("num_pages must be positive")
        self._entries: list[PageEntry] = [PageEntry() for _ in range(num_pages)]

    # --- індексація ---

    def __getitem__(self, vpn: int) -> PageEntry:
        return self._entries[vpn]

    def __len__(self) -> int:
        return len(self._entries)

    def __iter__(self):
        return iter(self._entries)

    # --- зручні запити ---

    def resident_entries(self):
        """Ітерує лише завантажені (present) записи."""
        return (e for e in self._entries if e.present)

    def swapped_count(self) -> int:
        """Скільки сторінок хоча б раз потрапляло на диск."""
        return sum(1 for e in self._entries if e.swapped)
