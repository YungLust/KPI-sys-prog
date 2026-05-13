# Один фізичний фрейм оперативної пам'яті.
# Зберігає, якому процесу і якій віртуальній сторінці він зараз виділений.
# pid == -1 означає "вільний".

class Frame:
    """Фізичний фрейм пам'яті."""

    def __init__(self, index: int):
        self.index: int = index   # номер фрейму в масиві фізичної пам'яті
        self.owner_pid: int = -1  # PID власника (-1 = вільний)
        self.mapped_vpn: int = -1 # яка вірт. сторінка тут лежить

    def is_free(self) -> bool:
        return self.owner_pid == -1

    def assign(self, pid: int, vpn: int):
        self.owner_pid = pid
        self.mapped_vpn = vpn

    def release(self):
        self.owner_pid = -1
        self.mapped_vpn = -1

    def __repr__(self):
        if self.is_free():
            return f"Frame({self.index}, free)"
        return f"Frame({self.index}, pid={self.owner_pid}, vpn={self.mapped_vpn})"
