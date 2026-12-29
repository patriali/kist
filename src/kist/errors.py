"""Exit codes and the exceptions that carry them."""

import enum


class Exit(enum.IntEnum):
    OK = 0
    FAILURE = 1
    USAGE = 2
    PARTIAL_BACKUP = 3
    CONFIG = 4
    AUTH = 5
    UPLOAD_INCOMPLETE = 6
    LOCKED = 7
    INTERRUPTED = 130


class AppError(Exception):
    exit_code: Exit = Exit.FAILURE


class UsageError(AppError):
    exit_code = Exit.USAGE


class ConfigError(AppError):
    exit_code = Exit.CONFIG


class AuthError(AppError):
    exit_code = Exit.AUTH


class UploadIncomplete(AppError):
    exit_code = Exit.UPLOAD_INCOMPLETE


class Locked(AppError):
    exit_code = Exit.LOCKED
