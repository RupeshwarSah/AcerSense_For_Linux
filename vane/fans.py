from dataclasses import dataclass


def mode(pair):
    if pair is None:
        return "Unknown"
    if tuple(pair) == (0, 0):
        return "Automatic"
    if tuple(pair) == (100, 100):
        return "High"
    return "Custom"


@dataclass
class Draft:
    custom: tuple
    current: tuple | None = None
    editing: str = "Unknown"
    dirty: bool = False

    def observe(self, pair, reset=False):
        changed = pair != self.current
        self.current = pair
        if reset or changed or not self.dirty:
            self.editing = mode(pair)
            self.dirty = False
            if self.editing == "Custom":
                self.custom = tuple(pair)

    @property
    def targets(self):
        return {"High": (100, 100), "Automatic": (0, 0)}.get(self.editing, self.custom)

    @property
    def low(self):
        return any(0 < v < 40 for v in self.targets)

    def choose(self, name):
        if name not in ("Automatic", "Custom", "High"):
            raise ValueError("Unknown fan mode")
        self.editing, self.dirty = name, True

    def adjust(self, channel, value):
        if self.editing != "Custom" or type(value) is not int or not 0 <= value <= 100:
            raise ValueError("Select Custom for integer fan targets.")
        values = list(self.custom)
        values[channel] = value
        self.custom = tuple(values)
        self.dirty = True

    def request(self, confirmed=False):
        if self.current is None or (self.low and confirmed is not True):
            raise ValueError("Readback and low-speed consent are required.")
        return dict(op="fan", cpu=self.targets[0], gpu=self.targets[1], confirmed=confirmed)
