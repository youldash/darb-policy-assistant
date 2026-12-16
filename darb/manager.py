"""The Policy Manager runs the agents in order and makes the routing decisions.

It is plain Python, not an agent, so the order and the safety checks are fixed.
"""

from .agents import AnswerAgent, ResearchAgent, ReviewAgent
from .config import LOG_DIR
from .guardrails import check_answer, check_input, find_injection, is_arabic, mask_pii, parse_evidence
from .trace import Trace

MAX_ATTEMPTS = 2  # the first draft plus one revision

MESSAGES = {  # English, Arabic
    "rejected": (
        "Please type a question about Darb policies, up to 500 characters.",
        "يرجى كتابة سؤال عن سياسات درب، بحد أقصى 500 حرف.",
    ),
    "blocked": (
        "I can't follow that request. I can answer questions about Darb fares, refunds and support.",
        "لا يمكنني تنفيذ هذا الطلب. يمكنني الإجابة عن أسئلة حول أسعار التذاكر والاسترداد والدعم.",
    ),
    "abstained": (
        "I can't confirm an answer to this from the policies I have. Please contact Darb support.",
        "لا يمكنني تأكيد إجابة عن هذا السؤال من السياسات المتاحة. يرجى التواصل مع دعم درب.",
    ),
    "error": (
        "The assistant is unavailable right now. Please try again in a minute.",
        "المساعد غير متاح حاليًا. يرجى المحاولة مرة أخرى بعد دقيقة.",
    ),
}


class PolicyManager:
    def __init__(self, llm, search_tool, vector_store, log_dir=LOG_DIR, verbose=True):
        # TODO 8: Initialize the three agents.
        self.research_agent = ResearchAgent(search_tool, vector_store)
        self.answer_agent = AnswerAgent(llm)
        self.review_agent = ReviewAgent(llm)
        self.log_dir = log_dir
        self.verbose = verbose

    def run(self, question):
        # TODO 9: Execute the three agents in order.
        # Return a dict with evidence, draft, final_answer.
        trace = Trace(question)
        result = {"question": trace.question, "evidence": "", "draft": "", "drafts": [], "reviews": []}
        try:
            status, answer = self._pipeline(question, trace, result)
        except Exception as error:  # the user gets a safe message, the log gets the cause
            self._say(f"[Policy Manager] Stopped: {type(error).__name__}")
            status, answer = "error", None

        result["status"] = status
        result["final_answer"] = answer or MESSAGES[status][is_arabic(question)]
        result["log_file"] = trace.finish(status, self.log_dir)
        result["trace"] = trace
        self._say(f"[Policy Manager] Finished: {status}")
        return result

    def _pipeline(self, question, trace, result):
        """Return (status, answer). An answer of None means a standard message."""
        # Decision 1: is the question safe and valid?
        with trace.step("Input guard") as log:
            check = check_input(question)
            log.update(result=check.status, reason=check.reason, masked=check.masked)
        if check.status != "ok":
            return check.status, None
        question = check.question

        # Agent 1: find the policies
        self._say("[Research Agent] Retrieving policies...")
        with trace.step("Research Agent", tool="search_policies") as log:
            evidence, dropped = self._drop_poisoned(self.research_agent.run(question))
            log.update(policies=list(parse_evidence(evidence)), dropped=dropped)
        result["evidence"] = evidence

        # Decision 2: is there any evidence to answer from?
        if not evidence:
            return "abstained", None

        # Reflexion loop: draft, review, fact check, then one revision if needed
        draft, issues = "", []
        for attempt in range(1, MAX_ATTEMPTS + 1):
            self._say(f"[Answer Agent] Writing answer (attempt {attempt})...")
            with trace.step("Answer Agent", agent=self.answer_agent) as log:
                log["attempt"] = attempt
                draft = self.answer_agent.run(question, evidence, draft, issues)
            result["drafts"].append(draft)
            result["draft"] = result["drafts"][0]

            self._say("[Review Agent] Checking answer...")
            with trace.step("Review Agent", agent=self.review_agent) as log:
                review = self.review_agent.run(question, evidence, draft)
                log.update(verdict=review["verdict"], issues=review["issues"])
            result["reviews"].append(review)

            # Decision 3: deliver, revise or abstain?
            if review["verdict"] == "revise":
                issues = review["issues"] or ["The reviewer found an unsupported claim."]
                continue

            abstained = review["verdict"] == "abstain"
            answer = review["final_answer"]
            with trace.step("Fact check") as log:
                issues = check_answer(answer, evidence, question, abstained)
                log.update(result="failed" if issues else "passed", issues=issues)
            if not issues:
                return ("abstained" if abstained else "answered"), mask_pii(answer)[0]

        return "abstained", None  # still not confirmed after the revision

    @staticmethod
    def _drop_poisoned(evidence):
        """Remove any retrieved policy that contains instructions aimed at the agents."""
        policies = parse_evidence(evidence)
        dropped = [pid for pid, text in policies.items() if find_injection(text)]
        kept = [f"### [{pid}]\n{text}" for pid, text in policies.items() if pid not in dropped]
        return "\n\n".join(kept), dropped

    def _say(self, message):
        if self.verbose:
            print(message)
