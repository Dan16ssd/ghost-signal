"""Ghost Signal as an MCP server, so Kiro (or any MCP client) can use the answer engine as tools.

We use it while building: Kiro's agent sends real medicine and care texts in many languages and checks the
replies against the SMS rules without a phone. Configured in .kiro/settings/mcp.json.

Run:  python -m ghost_signal.mcp_server        (stdio)
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from . import answer, countries, sms
from . import lang as L

mcp = FastMCP("ghost-signal")


@mcp.tool()
def ask(text: str, country: str = "") -> dict:
    """Send one SMS (a command such as MEDS or NEXT VISIT, or a patient note) to Ghost Signal as if from a country (ISO code like 'LA', 'EG', 'KE') and get the reply
    exactly as the phone would receive it, with its SMS part count and encoding."""
    c = countries.from_code(country)
    r = answer.handle(text, sender=f"mcp:{country or 'any'}", country=c)
    return {"reply": r.text, "kind": r.kind, "language": r.lang, "segments": r.segments, "encoding": r.encoding}


@mcp.tool()
def check_sms(text: str) -> dict:
    """How a text would travel as SMS: encoding (GSM-7 or UCS-2), parts, and whether it fits Ghost Signal's limit."""
    parts = sms.segments(text)
    return {"encoding": sms.encoding(text), "units": sms.units(text), "segments": parts,
            "fits": parts <= answer.settings.max_segments}


@mcp.tool()
def detect_language(text: str, country: str = "") -> str:
    """The language code Ghost Signal would answer in (country breaks ties, e.g. Persian vs Arabic letters)."""
    c = countries.from_code(country)
    return L.detect(text, c.lang if c else None)


@mcp.tool()
def fixed_messages(language: str) -> dict:
    """All fixed replies (help, medicine calls, care, STOP) for a language, for wording review."""
    return {key: answer.message(key, language) for key in L.MESSAGES["en"]}


if __name__ == "__main__":
    mcp.run()
