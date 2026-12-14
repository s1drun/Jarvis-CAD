"""Errors a route answers with a status of its own. A leaf module: it imports nothing from `jarvis.web`.

`str()` of each is the sentence the page shows. Neither is a ValueError (400) or a LookupError (404)."""

from __future__ import annotations

PROJECT_TROUBLE = "Something went wrong with the project, sir; the details are in the log."


class Conflict(Exception):
    """The request can't be carried out now (Jarvis is answering, the name is taken, a file is in use): 409."""


class Trouble(Exception):
    """Something went wrong on the PC that the user can't fix from the page: 500."""


class TooBig(Exception):
    """The request's body is larger than the route reads: 413."""


# Own tools and skills (spec 12.1): what the guard and the service refuse with, answered 403.
PC_ONLY = "That can only be done in Jarvis's own window on the PC, sir, not through the phone link or a browser."
OWNER_ONLY = "That can only be done in Jarvis's own window, or from your phone while phone_access is \"owner\", sir."


class PcOnly(Exception):
    """Only Jarvis's own window on the PC may do this (switch a tool on, test-run one, open a folder): 403."""
