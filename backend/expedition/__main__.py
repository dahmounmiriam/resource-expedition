"""Run the server: python -m expedition"""

import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run("expedition.api.app:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8200")),
                log_config=None)
