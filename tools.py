"""The single retrieval tool used by the system (RAG over the Darb policies)."""


def search_policies(query: str, vector_store, k: int = 3) -> str:
    """Return relevant policy excerpts with their policy IDs.

    Each excerpt starts with a header line such as "### [TRAIN-01]".
    Returns an empty string when nothing is found.
    """
    # TODO 1: Retrieve the top k relevant documents from vector_store.
    # Hint: Chroma supports similarity_search(query, k=k).
    documents = vector_store.similarity_search(query, k=k)

    # TODO 2: Format each document's page_content with metadata['policy_id'].
    # Return a single string containing the evidence.
    return "\n\n".join(
        f"### [{doc.metadata['policy_id']}]\n{doc.page_content.strip()}" for doc in documents
    )
