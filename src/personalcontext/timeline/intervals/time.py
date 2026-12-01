"""Bound exact UTC millisecond values to decimal timestamp precision."""

from fractions import Fraction

Time = int | Fraction


def valid_time(value: object) -> bool:
    if type(value) is int:
        return True
    if type(value) is not Fraction or value.denominator.bit_length() > 384 or value.numerator.bit_length() > 448:
        return False
    denominator = value.denominator
    twos = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
    fives = 0
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
    return denominator == 1 and twos <= 107 and fives <= 107
