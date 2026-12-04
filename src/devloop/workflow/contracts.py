"""Shared validated connection and project contracts."""

import ipaddress
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

CredentialRef = Annotated[str, StringConstraints(pattern=r"^$|^[A-Z][A-Z0-9_]{2,63}$")]
Kind = Literal["github", "codex", "ssh"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*")
    @classmethod
    def reject_control_characters(cls, value):
        if isinstance(value, str) and any(ord(c) < 32 and c not in "\n\r\t" for c in value):
            raise ValueError("Control characters are not allowed")
        return value


class GitHubConfig(Input):
    owner: str = Field(default="", pattern=r"^$|^[A-Za-z0-9][A-Za-z0-9-]{0,38}$")
    credential_ref: CredentialRef = ""


class CodexConfig(Input):
    model: str = Field(default="", pattern=r"^[A-Za-z0-9_.-]{0,80}$")
    reasoning_effort: Literal["low", "medium", "high", "xhigh"] = "medium"
    credential_ref: CredentialRef = ""


class SSHConfig(Input):
    host: str = Field(default="", max_length=253)
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(default="", pattern=r"^$|^[a-zA-Z_][a-zA-Z0-9_-]{0,31}$")
    base_path: str = Field(default="", max_length=500)
    host_fingerprint: str = Field(default="", pattern=r"^$|^SHA256:[A-Za-z0-9+/]{43}=?$")
    credential_ref: CredentialRef = ""

    @field_validator("host")
    @classmethod
    def valid_host(cls, value: str) -> str:
        if not value:
            return value
        try:
            ipaddress.ip_address(value)
        except ValueError:
            labels = value.split(".")
            if not all(
                re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", p) for p in labels
            ):
                raise ValueError(
                    "Enter a hostname or IP address, without a URL or command"
                ) from None
        return value

    @field_validator("base_path")
    @classmethod
    def absolute_path(cls, value: str) -> str:
        if value and (
            not value.startswith("/") or ".." in value.split("/") or any(ord(c) < 32 for c in value)
        ):
            raise ValueError("Use an absolute directory without parent traversal")
        return value


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
