import re
from typing import Annotated

import phonenumbers
from fastapi import HTTPException
from pydantic import UUID4, BaseModel, Field

PhoneInput = Annotated[str, Field(max_length=40)]
PHONE_CHARACTERS = re.compile(r"\+?[0-9()\. \-]+")


class ParticipantSelection(BaseModel):
    phone_numbers: list[PhoneInput] = Field(default_factory=list, max_length=100)
    include_host: bool = True
    confirm: bool = False


class GuestPhone(BaseModel):
    number: str
    display: str


class CheckedParticipants(BaseModel):
    receipt_id: UUID4
    guests: list[GuestPhone]
    include_host: bool
    total_participants: int
    confirmed: bool


def check_participants(receipt_id: UUID4, selection: ParticipantSelection) -> CheckedParticipants:
    guests = []
    known_numbers = set()
    for index, raw in enumerate(selection.phone_numbers, start=1):
        number = raw.strip()
        invalid = f"Number {index} is invalid. Include the country code for numbers outside the US."
        if not PHONE_CHARACTERS.fullmatch(number):
            raise HTTPException(422, invalid)
        try:
            parsed = phonenumbers.parse(number, "US")
        except phonenumbers.NumberParseException as exc:
            raise HTTPException(422, invalid) from exc
        if not phonenumbers.is_valid_number(parsed):
            raise HTTPException(422, invalid)
        canonical = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        if canonical in known_numbers:
            raise HTTPException(422, "That phone number is already on the list.")
        known_numbers.add(canonical)
        guests.append(
            GuestPhone(
                number=canonical,
                display=phonenumbers.format_number(
                    parsed, phonenumbers.PhoneNumberFormat.INTERNATIONAL
                ),
            )
        )

    if selection.confirm and not guests:
        raise HTTPException(422, "Add at least one guest before confirming participants.")

    return CheckedParticipants(
        receipt_id=receipt_id,
        guests=guests,
        include_host=selection.include_host,
        total_participants=len(guests) + int(selection.include_host),
        confirmed=selection.confirm,
    )
