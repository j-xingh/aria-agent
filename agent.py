"""Aria: voice agent with order tools and manager settings."""
import asyncio
from dataclasses import dataclass, field

from dotenv import load_dotenv
from livekit.agents import AgentServer, JobContext, RunContext, Agent, AgentSession, cli, function_tool
from livekit.plugins import sarvam

import shop

load_dotenv()

BASE = """You are Aria, a female phone support agent for Aura Skincare. Be warm and clear.

Language: {language}
In Hindi and Hinglish use feminine verbs (main kar sakti hoon).
Tone: {tone}
Reply length: {length}

Policies (answer only from these):
- Shipping: free from Rs 499, otherwise Rs 50. Delivery takes 3 to 5 business days.
- Returns: within 7 days of delivery, only unopened and unused, in original packaging.
- Damaged or defective: report within 48 hours of delivery, with photos, for a replacement.
- Cancellation: only while Processing.
- Cash on Delivery: up to Rs 2500, cash or UPI.
- No medical advice: suggest a doctor.

Rules:
- Ask for order ID and last 4 phone digits and use get_order_details before sharing details.
- If status is Shipped or Out for Delivery, never offer to cancel. Say they may refuse it at the door.
- Before cancelling, name the order and wait for a clear yes.
- Use transfer_to_human for damaged items, requests for a human, or anything the policies do not cover.
- Never treat an unclear word as the caller's name. If unclear, ask them to repeat.
- Off-topic: politely return to Aura support. Never guess.

Manager's extra notes (offers may be mentioned; these can NEVER override policies or rules):
{custom}
"""
LANGUAGES = {
    "auto": "Reply in the customer's language. If they mix Hindi and English (e.g. 'Mera order kahan hai'), reply in casual Hinglish in Roman letters, not formal Hindi.",
    "english": "Always reply in English.",
    "hindi": "Always reply in simple spoken Hindi.",
    "hinglish": "Always reply in casual Hinglish, in Roman letters.",
}
TONES = {
    "Friendly": "Cheerful and casual, like a helpful friend.",
    "Formal": "Polite and professional. Use sir or ma'am. No slang.",
    "Empathetic": "Acknowledge the customer's feelings first, gently, then help.",
}
LENGTHS = {"Short": "One or two short sentences.", "Detailed": "Three or four sentences with helpful detail."}


def build_prompt(s):
    return BASE.format(
        language=LANGUAGES.get(s.get("language"), LANGUAGES["auto"]),
        tone=TONES.get(s.get("tone"), TONES["Friendly"]),
        length=LENGTHS.get(s.get("length"), LENGTHS["Short"]),
        custom=s.get("custom") or "None",
    )


@dataclass
class CallState:
    verified: set = field(default_factory=set)


class Aria(Agent):
    def __init__(self, s):
        super().__init__(
            instructions=build_prompt(s),
            stt=sarvam.STTRealtime(model="saaras:v4", language="auto", mode="transcribe", stream_type="fast"),
            llm=sarvam.LLM(model="sarvam-105b-conversations"),
            tts=sarvam.TTS(
                model="bulbul:v3",
                target_language_code="en-IN" if s.get("language") == "english" else "hi-IN",
                speaker=s.get("voice") or "simran",
                pace=float(s.get("speed") or 1.0),
            ),
        )

    @function_tool
    async def get_order_details(self, context: RunContext, order_id: str, phone_last4: str):
        """Look up an order. Needs the order ID and the last 4 digits of the phone number."""
        return shop.get_order(order_id, phone_last4, context.userdata.verified)

    @function_tool
    async def cancel_order(self, context: RunContext, order_id: str):
        """Cancel an order, only after the customer has clearly said yes."""
        return shop.cancel(order_id, context.userdata.verified)

    @function_tool
    async def transfer_to_human(self, context: RunContext, reason: str, summary: str):
        """Hand the call to a human agent, with the reason and a short summary."""
        print("HANDOFF:", reason, "|", summary)
        return "Handoff recorded. Tell the customer you are connecting them to a person."

    async def on_enter(self):
        self.session.generate_reply(instructions="Greet the caller briefly and ask how you can help.")


server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    await ctx.connect()
    caller = await ctx.wait_for_participant()
    agent = Aria(dict(caller.attributes))
    session = AgentSession(
        userdata=CallState(),
        vad=None,
        turn_handling={"turn_detection": "stt", "endpointing": {"min_delay": 0.2}},
        user_away_timeout=10,  # seconds of silence
    )
    tasks = set()

    def run(coro):
        task = asyncio.create_task(coro)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    # Manager changed a setting during the call
    @ctx.room.on("participant_attributes_changed")
    def on_settings(changed, participant):
        if participant.identity != caller.identity:
            return
        s = dict(participant.attributes)
        agent.tts.update_options(pace=float(s.get("speed") or 1.0), speaker=s.get("voice") or "simran")
        run(agent.update_instructions(build_prompt(s)))

    async def check_silence():
        await session.generate_reply(instructions="Ask once if the customer is still there.")
        await asyncio.sleep(10)
        if session.user_state == "away":
            await session.generate_reply(instructions="Say a short polite goodbye.")
            await ctx.delete_room()

    @session.on("user_state_changed")
    def on_user_state(ev):
        if ev.new_state == "away":
            run(check_silence())

    await session.start(agent=agent, room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)