
import hashlib

from pydantic import BaseModel, ConfigDict

from adaptive.proposal_schema import DefenseProposal


class ApprovalDecision(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True
    )

    proposal_id: str
    approved: bool
    feedback: str = ""


def get_proposal_id(proposal: DefenseProposal) -> str:

    return hashlib.sha256(
        proposal.model_dump_json().encode("utf-8")
    ).hexdigest()


def request_approval(
    proposal: DefenseProposal
) -> ApprovalDecision:

    print("\n--- BLUE DEFENSE PROPOSAL ---")

    print(proposal.model_dump_json(indent=2))

    while True:

        answer = input(
            "\nApprove this proposal? (y/n): "
        ).strip().lower()

        if answer in {"y", "n"}:
            break

        print("Please enter y or n.")

    feedback = ""

    if answer == "n":
        feedback = input(
            "Reason for rejection: "
        ).strip()

    return ApprovalDecision(
        proposal_id=get_proposal_id(proposal),
        approved=answer == "y",
        feedback=feedback
    )


def verify_approval(
    proposal: DefenseProposal,
    approval: ApprovalDecision
):

    if not approval.approved:
        raise PermissionError(
            "Human approval is required."
        )

    if approval.proposal_id != get_proposal_id(proposal):
        raise PermissionError(
            "Approval does not match this proposal."
        )
