"""Half-open range union and subtraction without inventing gap duration."""

from collections.abc import Iterable

Range = tuple[int, int]


def union(ranges: Iterable[Range]) -> list[Range]:
    result: list[Range] = []
    for start, end in sorted(ranges):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return result


def subtract(ranges: list[Range], blocked: list[Range]) -> list[Range]:
    result: list[Range] = []
    index = 0
    for start, end in ranges:
        while index < len(blocked) and blocked[index][1] <= start:
            index += 1
        cursor, scan = start, index
        while scan < len(blocked) and blocked[scan][0] < end:
            left, right = blocked[scan]
            if left > cursor:
                result.append((cursor, min(left, end)))
            cursor = max(cursor, right)
            if cursor >= end:
                break
            scan += 1
        if cursor < end:
            result.append((cursor, end))
    return result


def duration(ranges: Iterable[Range]) -> int:
    return sum(end - start for start, end in ranges)
