from __future__ import annotations

import uvicorn


def main() -> None:
    uvicorn.run("daily_automation_server.main:app", host="0.0.0.0", port=8502, reload=False)


if __name__ == "__main__":
    main()

