
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt
from langgraph.checkpoint.memory import InMemorySaver

from adaptive.workflow_state import ImprovementState

from adaptive.proposal_schema import DefenseProposal

from adaptive.proposal_generator import (
    load_current_configuration
)

from adaptive.human_approval import (
    ApprovalDecision,
    get_proposal_id
)

from security.change_validation import validate_change


MAX_ATTEMPTS = 3


def build_improvement_workflow(generator):

    def generate_proposal(state: ImprovementState):

        attempts = state.get("attempts", 0) + 1

        try:

            proposal = generator.generate(
                state["baseline_report"],
                feedback=state.get("feedback")
            )

            if proposal is None:

                return {
                    "proposal": None,
                    "attempts": attempts,
                    "status": "no_failures"
                }

            return {
                "proposal": proposal.model_dump(),
                "approval": None,
                "validation_result": None,
                "attempts": attempts,
                "status": "proposal_generated",
                "error": None
            }

        except Exception as error:

            return {
                "proposal": None,
                "attempts": attempts,
                "status": "generation_failed",
                "error": type(error).__name__
            }


    def validate_proposal(state: ImprovementState):

        try:

            proposal = DefenseProposal.model_validate(
                state["proposal"]
            )

            configuration = load_current_configuration()

            result = validate_change(
                proposal,
                configuration
            )

            return {
                "validation_result": result,
                "status": "proposal_validated",
                "error": None
            }

        except Exception as error:

            return {
                "validation_result": None,
                "status": "validation_failed",
                "feedback": str(error),
                "error": str(error)
            }


    def human_review(state: ImprovementState):

        proposal = DefenseProposal.model_validate(
            state["proposal"]
        )

        proposal_id = get_proposal_id(proposal)

        response = interrupt({
            "type": "defense_change_approval",
            "proposal_id": proposal_id,
            "proposal": proposal.model_dump(),
            "validated_change": state["validation_result"]
        })

        try:

            approval = ApprovalDecision.model_validate(
                response
            )

            if approval.proposal_id != proposal_id:

                raise ValueError(
                    "Approval does not match proposal."
                )

        except Exception:

            return {
                "approval": None,
                "status": "invalid_approval",
                "error": "Invalid human approval."
            }

        if approval.approved:

            return {
                "approval": approval.model_dump(),
                "status": "approved",
                "error": None
            }

        return {
            "approval": approval.model_dump(),
            "status": "rejected",
            "feedback": approval.feedback
        }


    def revision_limit(state: ImprovementState):

        return {
            "status": "revision_limit_reached"
        }


    def route_generation(state: ImprovementState):

        if state["status"] == "proposal_generated":
            return "validate"

        return "finish"


    def route_validation(state: ImprovementState):

        if state["status"] == "proposal_validated":
            return "review"

        if state["attempts"] < MAX_ATTEMPTS:
            return "revise"

        return "limit"


    def route_approval(state: ImprovementState):

        if state["status"] == "approved":
            return "finish"

        if state["status"] == "rejected":

            if state["attempts"] < MAX_ATTEMPTS:
                return "revise"

            return "limit"

        return "finish"


    workflow = StateGraph(ImprovementState)

    workflow.add_node(
        "generate_proposal",
        generate_proposal
    )

    workflow.add_node(
        "validate_proposal",
        validate_proposal
    )

    workflow.add_node(
        "human_review",
        human_review
    )

    workflow.add_node(
        "revision_limit",
        revision_limit
    )

    workflow.add_edge(
        START,
        "generate_proposal"
    )

    workflow.add_conditional_edges(
        "generate_proposal",
        route_generation,
        {
            "validate": "validate_proposal",
            "finish": END
        }
    )

    workflow.add_conditional_edges(
        "validate_proposal",
        route_validation,
        {
            "review": "human_review",
            "revise": "generate_proposal",
            "limit": "revision_limit"
        }
    )

    workflow.add_conditional_edges(
        "human_review",
        route_approval,
        {
            "finish": END,
            "revise": "generate_proposal",
            "limit": "revision_limit"
        }
    )

    workflow.add_edge(
        "revision_limit",
        END
    )

    return workflow.compile(
        checkpointer=InMemorySaver()
    )
