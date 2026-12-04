"""Vercel entrypoint: Vercel's Python runtime serves the Flask object named `app`.

Hosted-demo defaults:
* POST /v1/analyze is public (CLINICAL_NLP_PUBLIC_ANALYZE, default "1"): stateless, nothing is
  stored, and notes are limited to CLINICAL_NLP_PUBLIC_MAX_CHARS characters (default 20000).
* The /v1/notes endpoints need CLINICAL_NLP_API_KEY. If it is not set, a random key is generated
  per instance, which keeps them locked (serverless instances have no durable storage anyway).
"""

import os
import secrets

from clinical_nlp.api import create_app

app = create_app(
    api_key=os.environ.get("CLINICAL_NLP_API_KEY") or secrets.token_urlsafe(32),
    public_analyze=os.environ.get("CLINICAL_NLP_PUBLIC_ANALYZE", "1") == "1",
)
