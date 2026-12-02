# Decision 0020 — Separate Swagger references

**Date:** 30 November 2026
**Status:** Accepted by the owner's request for detailed Swagger UI for both backend services.

Expose each service's Swagger UI at /docs and its specification at /openapi.json. FastAPI remains the canonical owner of domain contracts. The Next.js specification describes only its browser-facing HTTP routes and their actual responses. It reuses canonical schemas where Next.js forwards the same payload.

Each UI sends Try it out requests to its own origin. Display protected operations with their existing authentication requirements. Document browser-managed cookies and provider callbacks as protocol details. Keep examples synthetic, authorization persistence off and external specification validation disabled. Treat the UI as a development API reference and retain the existing application permission checks on all requests.
