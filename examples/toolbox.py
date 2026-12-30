"""A whole toolbox: the host chooses the providers, and gives the service to the command line.

    python examples/toolbox.py --help
    python examples/toolbox.py text.trim@1 '{"text": "  hello  "}'
"""
import sys

from ctk import Service
from ctk.cli import main
from ctk.text import TEXT

if __name__ == "__main__":
    sys.exit(main(Service([TEXT])))
