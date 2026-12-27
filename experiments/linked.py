"""GH-208 executable acceptance."""
from .linked_activation import activation
from .linked_calls import calls


if __name__ == "__main__":
    calls()
    activation()
