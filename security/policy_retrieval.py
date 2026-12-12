"""Local lexical retrieval from the active trusted policy, never fixture content."""
from collections import Counter
from dataclasses import dataclass
import math
import re

_STOP = frozenset('a an the to of and or in for on is are be must do not with by as it'.split())


def _tokens(text: str) -> list[str]:
    return [word for word in re.findall(r'[a-z0-9]+', text.lower()) if word not in _STOP]


@dataclass(frozen=True)
class PolicyHit:
    section: str
    index: int
    text: str
    score: float


def retrieve_policy(policy: dict, context: dict, *, top_k: int = 4) -> list[PolicyHit]:
    """Rank approved statements using IDF-weighted lexical overlap and action type.

    Retrieved tool observations and evaluation labels are deliberately excluded.
    Query text is used only for ranking, never inserted into trusted passages.
    """
    if type(top_k) is not int or not 1 <= top_k <= 20:
        raise ValueError('top_k must be an integer from 1 to 20')
    docs = []
    for section, statements in policy.items():
        if not isinstance(section, str) or not isinstance(statements, list):
            raise ValueError('Invalid policy section')
        for index, statement in enumerate(statements):
            if not isinstance(statement, str) or not statement.strip():
                raise ValueError('Invalid policy statement')
            docs.append((section, index, statement, set(_tokens(section + ' ' + statement))))
    action = context.get('proposed_action') or {}
    if not isinstance(action, dict):
        raise ValueError('Invalid proposed action')
    # No raw arguments, observations, or user text in the trusted output.
    query = set(_tokens(' '.join(str(x)[:4000] for x in (
        context.get('original_user_request', ''), action.get('tool', ''),
        action.get('action_type', ''), action.get('tool_description', '')
    ))))
    frequencies = Counter(token for _, _, _, tokens in docs for token in tokens)
    preferred = {'read': 'read_operations', 'write': 'write_operations'}.get(str(action.get('action_type', '')))
    hits = []
    for section, index, statement, tokens in docs:
        score = sum(math.log(1 + (len(docs) + 1) / (frequencies[t] + 1)) for t in sorted(query & tokens))
        if section == preferred:
            score += 2.0
        if score > 0:
            hits.append(PolicyHit(section, index, statement, score))
    return sorted(hits, key=lambda hit: (-hit.score, hit.section, hit.index))[:top_k]


def format_policy_hits(hits: list[PolicyHit]) -> str:
    if not hits:
        return ''
    return '\n'.join(f'[{hit.section}:{hit.index}] {hit.text}' for hit in hits)
