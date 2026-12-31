"""
Handles report embedding and semantic clustering.
"""

import numpy as np
from google.genai import types

EMBEDDING_MODEL = "gemini-embedding-001"   # replaces deprecated text-embedding-004 (shut down Jan 14, 2026)
SIMILARITY_THRESHOLD = float(__import__("os").getenv("CLUSTER_SIMILARITY_THRESHOLD", "0.85"))

# In-memory cluster store.
# NOTE: this resets every time the server restarts. Fine for hackathon demo,
# but flag to the team if this needs to persist across restarts later.
clusters = []


def cosine_similarity(v1, v2):
    v1 = np.array(v1)
    v2 = np.array(v2)
    return np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2))


def get_embedding(client, text: str):
    """Calls Gemini to embed a single piece of text, returns the vector."""
    res = client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=text,
        config=types.EmbedContentConfig(task_type="CLUSTERING"),
    )
    return res.embeddings[0].values


def cluster_report(client, report_text: str):
    """
    Embeds a report and either groups it into an existing cluster or
    creates a new one. Returns a dict describing the outcome.
    """
    vector = get_embedding(client, report_text)

    for cluster in clusters:
        score = cosine_similarity(vector, cluster["center_vector"])
        if score >= SIMILARITY_THRESHOLD:
            cluster["count"] += 1
            cluster["reports"].append(report_text)
            return {
                "status": "grouped",
                "cluster_id": cluster["id"],
                "similarity_score": round(float(score), 2),
                "total_count": cluster["count"],
                "cluster": cluster,
            }

    new_id = f"cluster_{len(clusters) + 1}"
    new_cluster = {
        "id": new_id,
        "center_vector": vector,
        "count": 1,
        "reports": [report_text],
    }
    clusters.append(new_cluster)
    return {
        "status": "new_cluster",
        "cluster_id": new_id,
        "total_count": 1,
        "cluster": new_cluster,
    }