"""Start the app: python -m backend.api"""

import uvicorn

# 127.0.0.1 keeps the app, and the personal data in it, on this computer.
uvicorn.run("backend.api.app:app", host="127.0.0.1", port=8000)
