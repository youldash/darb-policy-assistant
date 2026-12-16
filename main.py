"""Ask Darb a question from the terminal.

    python main.py "How much is a single bus ticket?"
    python main.py "How much is a single bus ticket?" --trace
    python main.py                      (asks questions until you type exit)
"""

import argparse

from darb.config import ROOT, build_llm, build_vector_store
from darb.manager import PolicyManager
from tools import search_policies


def show(result, with_trace):
    print(f"\n{result['final_answer']}\n")
    if with_trace:
        print(result["trace"].table())
        print(f"\nLog: {result['log_file'].relative_to(ROOT)}\n")


def main():
    parser = argparse.ArgumentParser(description="Darb multi-agent policy assistant")
    parser.add_argument("question", nargs="?", help="your question, in quotes")
    parser.add_argument("--trace", action="store_true", help="show what each step did")
    args = parser.parse_args()

    manager = PolicyManager(build_llm(), search_policies, build_vector_store())
    if args.question is not None:
        show(manager.run(args.question), args.trace)
        return

    print("Ask about fares, refunds or support, in English or Arabic. Type exit to stop.")
    while True:
        try:
            question = input("\nYou: ")
        except (EOFError, KeyboardInterrupt):
            break
        if question.strip().lower() in ("exit", "quit"):
            break
        show(manager.run(question), args.trace)


if __name__ == "__main__":
    main()
