---
name: api-maintenance
description: Maintain the example API and run its checks.
---

# API maintenance

Edit `src/legacy_api.py` for routing changes.
Keep `src/api.py::send` available for callers.
Run `npm run test` before review.
Use `node-dep:request` for requests.
Use `python-dep:legacy-http` for Python integrations.
