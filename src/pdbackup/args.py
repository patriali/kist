"""A small GNU/POSIX argument parser.

argparse cannot mix global options, subcommands and operands freely (and its
intermixed mode does not support subcommands on Python 3.9).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Optional

from .errors import UsageError


@dataclass(frozen=True)
class Option:
    long: str
    short: str = ""
    metavar: str = ""  # empty for a flag
    help: str = ""
    repeat: bool = False  # values are joined with NUL


@dataclass(frozen=True)
class Command:
    name: str
    summary: str
    options: "tuple[Option, ...]" = ()
    subcommands: "tuple[Command, ...]" = ()
    operands: str = ""  # names of the optional operands, separated by spaces

    def sub(self, name: str) -> "Optional[Command]":
        return next((c for c in self.subcommands if c.name == name), None)


@dataclass
class Invocation:
    command: Optional[Command] = None
    subcommand: Optional[Command] = None
    options: "dict[str, str]" = field(default_factory=dict)  # flags map to ""
    operands: "list[str]" = field(default_factory=list)


def parse(
    argv: Sequence[str], global_options: "tuple[Option, ...]", commands: "tuple[Command, ...]"
) -> Invocation:
    result = Invocation()
    index = 0
    options_ended = False

    def known() -> "list[Option]":
        found = list(global_options)
        for command in (result.command, result.subcommand):
            if command:
                found += command.options
        return found

    def value_for(option: Option, shown: str, attached: Optional[str]) -> str:
        nonlocal index
        if attached is not None:
            return attached
        if index >= len(argv):
            raise UsageError(f"option '{shown}' requires an argument")
        index += 1
        return argv[index - 1]

    def store(option: Option, value: str) -> None:
        if option.repeat and option.long in result.options:
            value = result.options[option.long] + "\0" + value
        result.options[option.long] = value

    def operand(word: str) -> None:
        if result.command is None:
            result.command = next((c for c in commands if c.name == word), None)
            if result.command is None:
                raise UsageError(f"unknown command '{word}'")
        elif result.command.subcommands and result.subcommand is None:
            result.subcommand = result.command.sub(word)
            if result.subcommand is None:
                raise UsageError(f"unknown command '{result.command.name} {word}'")
        else:
            result.operands.append(word)

    while index < len(argv):
        word = argv[index]
        index += 1
        if options_ended or word == "-" or not word.startswith("-"):
            operand(word)
        elif word == "--":
            options_ended = True
        elif word.startswith("--"):
            name, equals, attached = word[2:].partition("=")
            option = next((o for o in known() if o.long == name), None)
            if option is None:
                raise UsageError(f"unrecognized option '--{name}'")
            if option.metavar:
                value = value_for(option, f"--{name}", attached if equals else None)
            elif equals:
                raise UsageError(f"option '--{name}' doesn't allow an argument")
            else:
                value = ""
            store(option, value)
        else:
            position = 1
            while position < len(word):
                letter = word[position]
                position += 1
                option = next((o for o in known() if o.short == letter), None)
                if option is None:
                    raise UsageError(f"invalid option -- '{letter}'")
                if option.metavar:
                    rest = word[position:] or None
                    store(option, value_for(option, f"-{letter}", rest))
                    break
                result.options[option.long] = ""
    return result
