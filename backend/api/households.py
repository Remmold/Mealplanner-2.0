"""Household + membership + invite endpoints.

These power the onboarding flow: sign in -> create or join a household ->
get on with cooking.

Authorization model:
- GET /me                                       — any authenticated user
- POST /households                              — any authenticated user with no household
- GET /households/join/{token}                  — any authenticated user (preview before joining)
- POST /households/join/{token}                 — any authenticated user; one already in a
                                                  household must pass switch=true and is moved
- POST /households/{id}/invites                 — any member
- DELETE /households/{id}/invites/{token}       — any member (revoke)
- DELETE /households/{id}/members/{user_id}     — self (leave) or owner (kick)

Inserts that span multiple rows under one invariant (create household +
owner-member, consume invite + insert member) use service_tx so the API
owns the atomicity.
"""

from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.auth import CurrentUser, get_current_user, user_is_admin
from api.db import service_tx, user_tx


router = APIRouter(tags=["households"])


# ---- Models -----------------------------------------------------------------

class HouseholdInfo(BaseModel):
    id: str
    name: str
    role: str          # 'owner' | 'member'
    locale: str        # 'en' | 'sv'
    member_count: int


class MeResponse(BaseModel):
    user_id: str
    email: Optional[str]
    household: Optional[HouseholdInfo]
    credit_balance: Optional[float] = None  # null when the user has no household
    is_admin: bool = False                  # gates the frontend Admin tab


class CreateHouseholdRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    locale: str = Field("en", pattern="^(en|sv)$")


class JoinHouseholdRequest(BaseModel):
    locale: str = Field("en", pattern="^(en|sv)$")
    # Required when the caller already has a household: joining moves them out of it.
    switch: bool = False


class InvitePreview(BaseModel):
    household_name: str
    # The caller's current household, when they have one; joining leaves it.
    current_household_name: Optional[str] = None
    already_member: bool = False
    # Saved recipes that come along (only when the caller is the last member).
    recipes_to_move: int = 0
    # Set when the switch is impossible, e.g. owner of a household with other members.
    blocked_reason: Optional[str] = None


class InviteResponse(BaseModel):
    token: str
    expires_at: datetime
    join_url: str


# ---- Helpers ----------------------------------------------------------------

def _new_invite_token() -> str:
    # 32 bytes of URL-safe random => ~43 chars, ~256 bits of entropy.
    return secrets.token_urlsafe(32)


def _public_base_url() -> str:
    return os.environ.get("HEARTH_PUBLIC_URL", "http://localhost:5173").rstrip("/")


def _join_url(token: str) -> str:
    return f"{_public_base_url()}/join/{token}"


async def _current_membership(conn, user_id: str):
    return await conn.fetchrow(
        """
        SELECT hm.household_id, hm.role, h.name,
               (SELECT count(*) FROM public.household_members
                WHERE household_id = hm.household_id)::int AS member_count
        FROM public.household_members hm
        JOIN public.households h ON h.id = hm.household_id
        WHERE hm.user_id = $1::uuid
        """,
        user_id,
    )


def _switch_blocked_reason(current) -> Optional[str]:
    if current["role"] == "owner" and current["member_count"] > 1:
        return (
            f'You own "{current["name"]}", which has other members. '
            "Transfer ownership before joining another household."
        )
    return None


async def _leave_for_switch(conn, current, target_household_id, user_id: str) -> None:
    """Move the caller out of their household ahead of joining another.

    A household left empty is deleted (cascading its data), so its recipes
    are moved to the target first. A shared household keeps its recipes.
    """
    old_id = current["household_id"]
    if current["member_count"] == 1:
        await conn.execute(
            "UPDATE hearth.recipes SET household_id = $1 WHERE household_id = $2",
            target_household_id, old_id,
        )
    await conn.execute(
        "DELETE FROM public.household_members WHERE household_id = $1 AND user_id = $2::uuid",
        old_id, user_id,
    )
    if current["member_count"] == 1:
        await conn.execute("DELETE FROM public.households WHERE id = $1", old_id)


# ---- Endpoints --------------------------------------------------------------

@router.get("/me", response_model=MeResponse)
async def get_me(user: CurrentUser = Depends(get_current_user)) -> MeResponse:
    """Return the current user's identity + household membership (if any)."""
    async with user_tx(user) as conn:
        row = await conn.fetchrow(
            """
            SELECT
                hm.household_id,
                h.name,
                hm.role,
                hm.locale,
                (SELECT count(*)
                 FROM public.household_members
                 WHERE household_id = h.id)::int AS member_count
            FROM public.household_members hm
            JOIN public.households h ON h.id = hm.household_id
            WHERE hm.user_id = $1::uuid
            """,
            user.user_id,
        )
    household = None
    credit_balance: Optional[float] = None
    if row is not None:
        household = HouseholdInfo(
            id=str(row["household_id"]),
            name=row["name"],
            role=row["role"],
            locale=row["locale"],
            member_count=row["member_count"],
        )
        # Surface the current credit balance so the frontend can show "X credits"
        # in the header without a second round trip. This also lazily issues the
        # monthly grant if it hasn't been minted this calendar month yet.
        from api.credits import get_balance_for
        credit_balance = await get_balance_for(household.id)

    return MeResponse(
        user_id=user.user_id,
        email=user.email,
        household=household,
        credit_balance=credit_balance,
        is_admin=user_is_admin(user),
    )


@router.post("/households", response_model=HouseholdInfo, status_code=201)
async def create_household(
    body: CreateHouseholdRequest,
    user: CurrentUser = Depends(get_current_user),
) -> HouseholdInfo:
    """Create a household and insert the caller as its owner-member.

    Atomic via service-role transaction. Refuses if the user is already a
    member of any household (one-household-per-user invariant).
    """
    async with service_tx() as conn:
        already = await conn.fetchval(
            "SELECT household_id FROM public.household_members WHERE user_id = $1::uuid",
            user.user_id,
        )
        if already is not None:
            raise HTTPException(
                status_code=409,
                detail="You are already a member of a household. Leave it before creating a new one.",
            )

        row = await conn.fetchrow(
            "INSERT INTO public.households (name) VALUES ($1) RETURNING id, name",
            body.name,
        )
        household_id = row["id"]
        await conn.execute(
            """
            INSERT INTO public.household_members (household_id, user_id, role, locale)
            VALUES ($1, $2::uuid, 'owner', $3)
            """,
            household_id, user.user_id, body.locale,
        )

    return HouseholdInfo(
        id=str(household_id),
        name=row["name"],
        role="owner",
        locale=body.locale,
        member_count=1,
    )


@router.get("/households/join/{token}", response_model=InvitePreview)
async def preview_invite(
    token: str,
    user: CurrentUser = Depends(get_current_user),
) -> InvitePreview:
    """What joining via this invite would do, for the confirm screen. Changes nothing."""
    async with service_tx() as conn:
        invite = await conn.fetchrow(
            """
            SELECT i.household_id, i.expires_at, i.used_at, h.name
            FROM public.household_invites i
            JOIN public.households h ON h.id = i.household_id
            WHERE i.token = $1
            """,
            token,
        )
        if invite is None:
            raise HTTPException(status_code=404, detail="Invite not found")
        if invite["used_at"] is not None:
            raise HTTPException(status_code=410, detail="Invite already used")
        if invite["expires_at"] < datetime.now(timezone.utc):
            raise HTTPException(status_code=410, detail="Invite expired")

        current = await _current_membership(conn, user.user_id)
        if current is None:
            return InvitePreview(household_name=invite["name"])
        if current["household_id"] == invite["household_id"]:
            return InvitePreview(
                household_name=invite["name"],
                current_household_name=current["name"],
                already_member=True,
            )
        recipes = 0
        if current["member_count"] == 1:
            recipes = await conn.fetchval(
                "SELECT count(*) FROM hearth.recipes WHERE household_id = $1",
                current["household_id"],
            )
    return InvitePreview(
        household_name=invite["name"],
        current_household_name=current["name"],
        recipes_to_move=int(recipes),
        blocked_reason=_switch_blocked_reason(current),
    )


@router.post("/households/join/{token}", response_model=HouseholdInfo)
async def join_household(
    token: str,
    body: JoinHouseholdRequest,
    user: CurrentUser = Depends(get_current_user),
) -> HouseholdInfo:
    """Consume an invite token and join the household it points to.

    Atomic via service-role: validate -> mark used -> insert membership in
    one transaction so partial failures can't leave half-states.
    """
    async with service_tx() as conn:
        invite = await conn.fetchrow(
            """
            SELECT household_id, expires_at, used_at
            FROM public.household_invites
            WHERE token = $1
            FOR UPDATE
            """,
            token,
        )
        if invite is None:
            raise HTTPException(status_code=404, detail="Invite not found")
        if invite["used_at"] is not None:
            raise HTTPException(status_code=410, detail="Invite already used")
        if invite["expires_at"] < datetime.now(timezone.utc):
            raise HTTPException(status_code=410, detail="Invite expired")

        current = await _current_membership(conn, user.user_id)
        if current is not None:
            if current["household_id"] == invite["household_id"]:
                raise HTTPException(status_code=409, detail="You are already in this household.")
            if not body.switch:
                raise HTTPException(
                    status_code=409,
                    detail="You are already a member of a household. Confirm the switch to join this one.",
                )
            blocked = _switch_blocked_reason(current)
            if blocked:
                raise HTTPException(status_code=409, detail=blocked)
            await _leave_for_switch(conn, current, invite["household_id"], user.user_id)

        await conn.execute(
            "UPDATE public.household_invites SET used_at = now(), used_by = $1::uuid WHERE token = $2",
            user.user_id, token,
        )
        await conn.execute(
            """
            INSERT INTO public.household_members (household_id, user_id, role, locale)
            VALUES ($1, $2::uuid, 'member', $3)
            """,
            invite["household_id"], user.user_id, body.locale,
        )

        h = await conn.fetchrow(
            """
            SELECT name,
                   (SELECT count(*) FROM public.household_members
                    WHERE household_id = $1)::int AS member_count
            FROM public.households WHERE id = $1
            """,
            invite["household_id"],
        )

    return HouseholdInfo(
        id=str(invite["household_id"]),
        name=h["name"],
        role="member",
        locale=body.locale,
        member_count=h["member_count"],
    )


@router.post("/households/{household_id}/invites", response_model=InviteResponse, status_code=201)
async def create_invite(
    household_id: str,
    user: CurrentUser = Depends(get_current_user),
) -> InviteResponse:
    """Generate a tokenized invite. Any member can issue invites."""
    token = _new_invite_token()
    expires_at = datetime.now(timezone.utc) + timedelta(days=7)

    async with user_tx(user) as conn:
        try:
            await conn.execute(
                """
                INSERT INTO public.household_invites
                    (token, household_id, created_by, expires_at)
                VALUES ($1, $2::uuid, $3::uuid, $4)
                """,
                token, household_id, user.user_id, expires_at,
            )
        except Exception as e:
            # RLS rejects insert if user is not a member of this household.
            raise HTTPException(
                status_code=403,
                detail="Cannot create invite for this household",
            ) from e

    return InviteResponse(token=token, expires_at=expires_at, join_url=_join_url(token))


@router.delete("/households/{household_id}/invites/{token}", status_code=204)
async def revoke_invite(
    household_id: str,
    token: str,
    user: CurrentUser = Depends(get_current_user),
) -> None:
    """Revoke an unused invite. Any member can revoke."""
    async with user_tx(user) as conn:
        result = await conn.execute(
            """
            DELETE FROM public.household_invites
            WHERE token = $1 AND household_id = $2::uuid AND used_at IS NULL
            """,
            token, household_id,
        )
    # asyncpg returns the command tag, e.g. "DELETE 1"
    if result.endswith(" 0"):
        raise HTTPException(status_code=404, detail="Invite not found or already used")


@router.delete("/households/{household_id}/members/{member_user_id}", status_code=204)
async def remove_member(
    household_id: str,
    member_user_id: str,
    user: CurrentUser = Depends(get_current_user),
) -> None:
    """Remove a member from a household.

    Allowed actions:
      - leave: caller removes themselves (regardless of role)
      - kick:  caller is owner and removes another member

    Special cases:
      - An owner trying to leave while other members remain must transfer
        ownership first (returns 409). The schema's partial unique index on
        owners would otherwise refuse to promote another member silently.
      - When the last member leaves, the household row is deleted too,
        cascading the hearth.* tenant resources.
    """
    async with service_tx() as conn:
        caller = await conn.fetchrow(
            """
            SELECT role FROM public.household_members
            WHERE household_id = $1::uuid AND user_id = $2::uuid
            """,
            household_id, user.user_id,
        )
        if caller is None:
            raise HTTPException(status_code=404, detail="Not a member of that household")

        is_self = (user.user_id == member_user_id)
        is_owner = (caller["role"] == "owner")
        if not is_self and not is_owner:
            raise HTTPException(status_code=403, detail="Only the owner can remove other members")

        if is_self and is_owner:
            other_member_count = await conn.fetchval(
                """
                SELECT count(*) FROM public.household_members
                WHERE household_id = $1::uuid AND user_id != $2::uuid
                """,
                household_id, user.user_id,
            )
            if other_member_count > 0:
                raise HTTPException(
                    status_code=409,
                    detail="Transfer ownership before leaving (other members exist).",
                )

        result = await conn.execute(
            """
            DELETE FROM public.household_members
            WHERE household_id = $1::uuid AND user_id = $2::uuid
            """,
            household_id, member_user_id,
        )
        if result.endswith(" 0"):
            raise HTTPException(status_code=404, detail="Target user is not a member")

        remaining = await conn.fetchval(
            "SELECT count(*) FROM public.household_members WHERE household_id = $1::uuid",
            household_id,
        )
        if remaining == 0:
            await conn.execute("DELETE FROM public.households WHERE id = $1::uuid", household_id)
