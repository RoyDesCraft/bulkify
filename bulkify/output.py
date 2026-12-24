import sys

MINIMAL = "minimal"
NORMAL = "normal"
FULL = "full"
MODES = (MINIMAL, NORMAL, FULL)

mode = NORMAL


def set_mode(value):
    global mode
    mode = value


def show(message):
    if sys.stdout.isatty():
        sys.stdout.write("\r\033[2K")
    print(str(message).lstrip("\n"), flush=True)


def info(message):
    if mode != MINIMAL:
        show(message)


def detail(message):
    if mode == FULL:
        show(message)
