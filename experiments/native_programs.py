"""GH-316: translate ordinary programs, including loops that nothing proven ends.

native_functions accepts a loop only if it can prove that the loop ends. Everyday
programs also count down a number, or are meant to run for ever. This module takes
them too. A self tail call is a jump, so such a loop needs no stack. It takes storage
for the list it builds and for the temporary tuples of all its steps: none is used
again. If a program never ends, its native code never ends
either, and neither does the size routine of a loop, which repeats every step.
A loop that takes no storage has a result of fixed size, so its caller can compute with
it. Everything else is accepted or refused as in native_functions.
"""
from experiments.native_functions import Refused, image

__all__ = ["Refused", "translate"]


def translate(functions):
    return image(functions, endless=True)
