# Блок трансляції адрес (аналог MMU).
# Перевіряє біт присутності та генерує виняток при сторінковій відмові.


class AddressFault(Exception):
    """Виникає, коли потрібна сторінка відсутня у фізичній пам'яті."""

    def __init__(self, pid: int, vpn: int):
        super().__init__(f"Page fault: pid={pid}, vpn={vpn}")
        self.pid = pid
        self.vpn = vpn


class Translator:
    """
    Емулює роботу MMU: транслює (pid, vpn) → фізичний фрейм.
    При успішному доступі оновлює біти A/D у записі таблиці сторінок.
    """

    @staticmethod
    def translate(task, vpn: int, is_write: bool = False) -> int:
        """
        Виконує трансляцію адреси.
        Повертає номер фізичного фрейму або кидає AddressFault.
        """
        entry = task.address_space[vpn]
        if not entry.present:
            raise AddressFault(task.pid, vpn)
        entry.touch(is_write)
        return entry.frame_no
