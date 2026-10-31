"""Domain errors for the context module."""

from __future__ import annotations


class ContextModuleError(Exception):
    """Base class for context module errors."""


class SpecValidationError(ContextModuleError):
    """The specification document is incomplete or malformed."""


class SpecVersionConflict(ContextModuleError):
    """A new specification version is not newer than the active version."""


class SpecNotFound(ContextModuleError):
    """No matching specification exists."""


class ContextIncomplete(ContextModuleError):
    """A required evidence class is missing from the assembled context."""


class TaskStateNotFound(ContextModuleError):
    """No task state exists for the requested task id."""


class AdapterNotConfigured(ContextModuleError):
    """A production adapter is a skeleton and has not been wired yet."""