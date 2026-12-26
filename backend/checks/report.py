"""Print what a check found, and remember whether anything was wrong."""


class Report:
    def __init__(self) -> None:
        self.failed = 0

    def same(self, name: str, found: object, expected: object) -> None:
        self.true(name, found == expected, f"found {found!r}, expected {expected!r}")

    def true(self, name: str, passed: bool, detail: str = "") -> None:
        print(f"{'OK  ' if passed else 'FAIL'} {name}{'' if passed else f': {detail}'}")
        self.failed += not passed

    def finish(self) -> int:
        print(f"\n{self.failed} failed" if self.failed else "\nEverything passed")
        return 1 if self.failed else 0
