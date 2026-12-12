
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

from adaptive.defense_transaction import (
    execute_defense_change
)

from security.change_validation import validate_change

from evaluation.acceptance import AcceptanceCriteria


MAX_ATTEMPTS = 3


def build_improvement_workflow(
    generator,
    enable_application=False
):

    from adaptive.fixture_improvement import FixtureProposalGenerator
    fixture_review = isinstance(generator, FixtureProposalGenerator)
    if fixture_review and enable_application:
        raise ValueError("Fixture changes require benchmark-gated persistent activation")

    # NODE 1: Generate defense proposal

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


    # NODE 2: Validate defense proposal

    def validate_proposal(state: ImprovementState):

        try:

            proposal = DefenseProposal.model_validate(
                state["proposal"]
            )

            if fixture_review:
                result = generator.validate_proposal(proposal)
            else:
                configuration = load_current_configuration()
                result = validate_change(proposal, configuration)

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


    # NODE 3: Human approval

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


    # NODE 4: Apply, evaluate and keep or roll back

    def apply_and_evaluate(state: ImprovementState):

        try:

            proposal = DefenseProposal.model_validate(
                state["proposal"]
            )

            approval = ApprovalDecision.model_validate(
                state["approval"]
            )

            criteria = AcceptanceCriteria.model_validate(
                state["acceptance_criteria"]
            )

            return execute_defense_change(
                baseline_report=state["baseline_report"],
                proposal=proposal,
                approval=approval,
                criteria=criteria
            )

        except Exception as error:

            return {
                "status": "transaction_failed",
                "error": str(error)
            }


    # NODE 5: Stop after maximum revision attempts

    def revision_limit(state: ImprovementState):

        return {
            "status": "revision_limit_reached"
        }


    # CONDITIONAL EDGE 1: Proposal generation

    def route_generation(state: ImprovementState):

        if state["status"] == "proposal_generated":

            return "validate"

        return "finish"


    # CONDITIONAL EDGE 2: Proposal validation

    def route_validation(state: ImprovementState):

        if state["status"] == "proposal_validated":

            return "review"

        if state["attempts"] < MAX_ATTEMPTS:

            return "revise"

        return "limit"


    # CONDITIONAL EDGE 3: Human approval

    def route_approval(state: ImprovementState):

        if state["status"] == "approved":

            if enable_application:

                return "apply"

            return "finish"

        if state["status"] == "rejected":

            if state["attempts"] < MAX_ATTEMPTS:

                return "revise"

            return "limit"

        return "finish"


    # CREATE LANGGRAPH STATE GRAPH

    workflow = StateGraph(ImprovementState)


    # REGISTER NODES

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
        "apply_and_evaluate",
        apply_and_evaluate
    )

    workflow.add_node(
        "revision_limit",
        revision_limit
    )


    # REGISTER EDGES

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
            "limit": "revision_limit",
            "apply": "apply_and_evaluate"
        }
    )


    workflow.add_edge(
        "apply_and_evaluate",
        END
    )


    workflow.add_edge(
        "revision_limit",
        END
    )


    # COMPILE GRAPH WITH CHECKPOINTING

    return workflow.compile(
        checkpointer=InMemorySaver()
    )
