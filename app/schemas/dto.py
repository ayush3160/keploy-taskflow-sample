from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth ----------
class SignupIn(BaseModel):
    email: EmailStr
    username: str
    password: str
    full_name: str = ""


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshIn(BaseModel):
    refresh_token: str


class PasswordResetRequestIn(BaseModel):
    email: EmailStr


class PasswordResetConfirmIn(BaseModel):
    token: str
    new_password: str


# ---------- Users ----------
class UserOut(ORMModel):
    id: uuid.UUID
    email: str
    username: str
    full_name: str
    is_active: bool
    is_admin: bool
    is_suspended: bool
    timezone: str
    created_at: datetime


class UserPatch(BaseModel):
    full_name: Optional[str] = None
    bio: Optional[str] = None
    timezone: Optional[str] = None
    avatar_url: Optional[str] = None
    preferences: Optional[dict[str, Any]] = None


# ---------- Orgs ----------
class OrgIn(BaseModel):
    slug: str
    name: str
    description: str = ""
    plan: str = "free"
    settings: dict[str, Any] = Field(default_factory=dict)


class OrgPatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    plan: Optional[str] = None
    settings: Optional[dict[str, Any]] = None


class OrgOut(ORMModel):
    id: uuid.UUID
    slug: str
    name: str
    description: str
    owner_id: uuid.UUID
    plan: str
    settings: dict[str, Any]
    created_at: datetime


class MemberIn(BaseModel):
    user_id: uuid.UUID
    role: str = "member"


class MemberPatch(BaseModel):
    role: str


class InviteIn(BaseModel):
    email: EmailStr
    role: str = "member"


# ---------- Projects ----------
class ProjectIn(BaseModel):
    org_id: uuid.UUID
    key: str
    name: str
    description: str = ""
    color: str = "#4f46e5"
    visibility: str = "private"
    labels: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProjectPatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    color: Optional[str] = None
    status: Optional[str] = None
    visibility: Optional[str] = None
    labels: Optional[list[str]] = None
    metadata: Optional[dict[str, Any]] = None


class ProjectOut(ORMModel):
    id: uuid.UUID
    org_id: uuid.UUID
    key: str
    name: str
    description: str
    status: str
    visibility: str
    color: str
    labels: list[str]
    created_at: datetime


# ---------- Tasks ----------
class TaskIn(BaseModel):
    project_id: uuid.UUID
    title: str
    description: str = ""
    status: str = "open"
    priority: str = "medium"
    type: str = "task"
    assignee_id: Optional[uuid.UUID] = None
    estimate_hours: Optional[float] = None
    story_points: Optional[int] = None
    parent_id: Optional[uuid.UUID] = None
    due_at: Optional[datetime] = None
    labels: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TaskPatch(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    priority: Optional[str] = None
    type: Optional[str] = None
    assignee_id: Optional[uuid.UUID] = None
    estimate_hours: Optional[float] = None
    spent_hours: Optional[float] = None
    story_points: Optional[int] = None
    due_at: Optional[datetime] = None
    labels: Optional[list[str]] = None
    metadata: Optional[dict[str, Any]] = None


class TaskOut(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    number: int
    title: str
    status: str
    priority: str
    type: str
    assignee_id: Optional[uuid.UUID]
    labels: list[str]
    created_at: datetime


class BulkTaskUpdateIn(BaseModel):
    task_ids: list[uuid.UUID]
    patch: TaskPatch


class BulkTaskAssignIn(BaseModel):
    task_ids: list[uuid.UUID]
    assignee_id: Optional[uuid.UUID]


class BulkTaskTagIn(BaseModel):
    task_ids: list[uuid.UUID]
    tag_ids: list[uuid.UUID]


class BulkTaskDeleteIn(BaseModel):
    task_ids: list[uuid.UUID]


class DependencyIn(BaseModel):
    depends_on_id: uuid.UUID
    kind: str = "blocks"


class TaskLinkIn(BaseModel):
    url: str
    title: str = ""
    kind: str = "external"


# ---------- Comments ----------
class CommentIn(BaseModel):
    body: str


class CommentOut(ORMModel):
    id: uuid.UUID
    task_id: uuid.UUID
    author_id: Optional[uuid.UUID]
    body: str
    is_edited: bool
    created_at: datetime


class ReactionIn(BaseModel):
    emoji: str


# ---------- Tags ----------
class TagIn(BaseModel):
    org_id: uuid.UUID
    name: str
    color: str = "#64748b"
    description: str = ""


class TagPatch(BaseModel):
    name: Optional[str] = None
    color: Optional[str] = None
    description: Optional[str] = None


class TagOut(ORMModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    color: str
    description: str


class TagReplaceIn(BaseModel):
    tag_ids: list[uuid.UUID]


# ---------- Attachments ----------
class AttachmentIn(BaseModel):
    filename: str
    mime_type: str = "application/octet-stream"
    size_bytes: int = 0
    storage_key: str
    metadata: dict[str, Any] = Field(default_factory=dict)


# ---------- Notifications ----------
class NotificationSettingsPatch(BaseModel):
    email_enabled: Optional[bool] = None
    push_enabled: Optional[bool] = None
    digest: Optional[str] = None
    muted_kinds: Optional[list[str]] = None
    preferences: Optional[dict[str, Any]] = None


# ---------- Webhooks ----------
class WebhookIn(BaseModel):
    org_id: uuid.UUID
    url: str
    events: list[str] = Field(default_factory=list)
    secret: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class WebhookPatch(BaseModel):
    url: Optional[str] = None
    events: Optional[list[str]] = None
    is_active: Optional[bool] = None
    secret: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None


# ---------- API Keys ----------
class ApiKeyIn(BaseModel):
    name: str
    scopes: list[str] = Field(default_factory=list)


# ---------- Settings ----------
class SettingIn(BaseModel):
    scope: str = "global"
    scope_id: str = "global"
    key: str
    value: dict[str, Any] = Field(default_factory=dict)


# ---------- Admin ----------
class FeatureFlagIn(BaseModel):
    key: str
    enabled: bool = False
    description: str = ""
    config: dict[str, Any] = Field(default_factory=dict)
