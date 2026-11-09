"""Strict local policy. No executable commands or provider configuration accepted."""
import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Policy:
    seconds: int = 60
    cycles: int = 2
    ram_mb: int = 256
    storage_mb: int = 16
    input_mb: int = 8
    consecutive_errors: int = 2
    no_improvement: int = 1
    external_spend: int = 0

    def __post_init__(self):
        ceilings = dict(seconds=300, cycles=10, ram_mb=1024, storage_mb=64,
                        input_mb=16, consecutive_errors=5, no_improvement=5)
        for key, ceiling in ceilings.items():
            value = getattr(self, key)
            if type(value) is not int or not 1 <= value <= ceiling:
                raise ValueError(f'{key}: expected integer 1..{ceiling}')
        if type(self.external_spend) is not int or self.external_spend != 0:
            raise ValueError('External calls and spending are disabled in v0.9')

    @classmethod
    def load(cls, path=None):
        if path is None:
            return cls()
        path = Path(path)
        if path.stat().st_size > 4096:
            raise ValueError('Policy exceeds 4096 bytes')
        value = json.loads(path.read_text())
        if not isinstance(value, dict) or set(value) - set(asdict(cls())):
            raise ValueError('Unknown policy fields')
        return cls(**value)
