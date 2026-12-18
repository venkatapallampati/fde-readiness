"""Drive a Genie space through the Conversation API, without the Genie UI.

Steps:
  1. Start a conversation: "What is total revenue?"
  2. Poll until Genie finishes; read the answer text and generated SQL.
  3. Ask a follow-up in the same conversation: "Break it down by region".
  4. Fetch the result rows and print them next to the SQL.

Config comes from environment variables (never hard-code hosts, tokens or ids):
  DATABRICKS_HOST      workspace URL, e.g. https://<workspace>.cloud.databricks.com
  DATABRICKS_TOKEN     personal access token
  GENIE_SPACE_ID       id of the Genie space

Run:  python m2-genie/api/genie_api_demo.py
"""

import logging
import os
import sys
import time

import requests

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
    force=True,
)
log = logging.getLogger("genie_api_demo")

FIRST_QUESTION = "What is total revenue?"
FOLLOW_UP = "Break it down by region"
POLL_SECONDS = 2
TIMEOUT_SECONDS = 300
TERMINAL_FAILURES = {"FAILED", "CANCELLED", "QUERY_RESULT_EXPIRED"}


class GenieClient:
    def __init__(self, host: str, token: str, space_id: str):
        self.base = f"{host.rstrip('/')}/api/2.0/genie/spaces/{space_id}"
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {token}"

    def _request(self, step: str, method: str, path: str, **kwargs) -> dict:
        try:
            resp = self.session.request(method, f"{self.base}{path}", timeout=60, **kwargs)
            resp.raise_for_status()
            return resp.json()
        except requests.HTTPError as exc:
            body = exc.response.text[:500] if exc.response is not None else ""
            raise RuntimeError(f"Genie API step '{step}' failed: {exc}. Response: {body}") from exc
        except requests.RequestException as exc:
            raise RuntimeError(f"Genie API step '{step}' failed: {exc}") from exc

    def start(self, question: str) -> tuple[str, str]:
        out = self._request("start-conversation", "POST", "/start-conversation",
                            json={"content": question})
        return out["conversation_id"], out["message_id"]

    def follow_up(self, conversation_id: str, question: str) -> str:
        out = self._request("follow-up", "POST",
                            f"/conversations/{conversation_id}/messages",
                            json={"content": question})
        return out["message_id"]

    def wait(self, conversation_id: str, message_id: str) -> dict:
        """Poll the message until Genie reaches COMPLETED (or fails / times out)."""
        deadline = time.monotonic() + TIMEOUT_SECONDS
        path = f"/conversations/{conversation_id}/messages/{message_id}"
        while time.monotonic() < deadline:
            msg = self._request("poll-message", "GET", path)
            status = msg.get("status")
            log.info("message %s status=%s", message_id, status)
            if status == "COMPLETED":
                return msg
            if status in TERMINAL_FAILURES:
                raise RuntimeError(f"Genie message ended with {status}: {msg.get('error')}")
            time.sleep(POLL_SECONDS)
        raise TimeoutError(f"Genie message {message_id} not finished after {TIMEOUT_SECONDS}s")

    def result_rows(self, conversation_id: str, message_id: str, attachment_id: str):
        out = self._request(
            "query-result", "GET",
            f"/conversations/{conversation_id}/messages/{message_id}"
            f"/attachments/{attachment_id}/query-result",
        )
        stmt = out.get("statement_response", {})
        state = stmt.get("status", {}).get("state")
        if state != "SUCCEEDED":
            error = stmt.get("status", {}).get("error", {}).get("message", "")
            raise RuntimeError(f"Genie API step 'query-result' returned state {state}: {error}")
        columns = [c["name"] for c in stmt.get("manifest", {}).get("schema", {}).get("columns", [])]
        rows = stmt.get("result", {}).get("data_array", [])
        return columns, rows


def split_attachments(msg: dict) -> tuple[str, str, str]:
    """Return (answer_text, sql, query_attachment_id) from a completed message."""
    text, sql, attachment_id = "", "", ""
    for att in msg.get("attachments", []):
        if "query" in att:
            sql = att["query"].get("query", "")
            text = text or att["query"].get("description", "")
            attachment_id = att["attachment_id"]
        elif "text" in att:
            text = att["text"].get("content", "")
    return text, sql, attachment_id


def print_turn(question: str, msg: dict, client: GenieClient, conv_id: str,
               message_id: str) -> None:
    text, sql, attachment_id = split_attachments(msg)
    print(f"\n=== Q: {question}")
    print(f"--- Answer\n{text or '(no text)'}")
    print(f"--- SQL\n{sql or '(Genie generated no SQL)'}")
    if attachment_id:
        columns, rows = client.result_rows(conv_id, message_id, attachment_id)
        log.info("fetched %d rows, %d columns", len(rows), len(columns))
        print("--- Rows")
        print(" | ".join(columns))
        for row in rows:
            print(" | ".join("NULL" if v is None else str(v) for v in row))


def main() -> int:
    missing = [k for k in ("DATABRICKS_HOST", "DATABRICKS_TOKEN", "GENIE_SPACE_ID")
               if not os.environ.get(k)]
    if missing:
        log.error("Set environment variables: %s", ", ".join(missing))
        return 1

    client = GenieClient(os.environ["DATABRICKS_HOST"], os.environ["DATABRICKS_TOKEN"],
                         os.environ["GENIE_SPACE_ID"])

    conv_id, msg_id = client.start(FIRST_QUESTION)
    log.info("started conversation %s", conv_id)
    print_turn(FIRST_QUESTION, client.wait(conv_id, msg_id), client, conv_id, msg_id)

    msg_id = client.follow_up(conv_id, FOLLOW_UP)  # same conversation = same thread
    print_turn(FOLLOW_UP, client.wait(conv_id, msg_id), client, conv_id, msg_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
