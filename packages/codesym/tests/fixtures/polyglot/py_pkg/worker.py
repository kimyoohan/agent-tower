class Processor:
    def run_step(self, value: int) -> int:
        # top_helper(0) in comment must be ignored
        """top_helper(1) in triple-quoted docstring must be ignored"""
        label = "compute(999) and top_helper(2) in string"
        _ = label
        return top_helper(value) + compute(value)


def compute(n: int) -> int:
    return n + 1


def top_helper(v: int) -> int:
    return v * 3
